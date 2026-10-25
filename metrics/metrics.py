"""Aggregate precision and recall for bug-report predictions."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Literal

from metrics.matching import (
    compute_ast_distance,
    compute_ast_iou,
    compute_line_distance,
    compute_line_iou,
)

if TYPE_CHECKING:
    from inference.llm_inference import BugReport


MatchingStrategy = Literal[
    "line_distance",
    "line_iou",
    "ast_distance",
    "ast_iou",
]


def compute_precision_recall(
    predictions: list[BugReport],
    ground_truths: list[BugReport],
    matching_strategy: MatchingStrategy,
    delta: float,
    source_files: Mapping[str, str] | None = None,
) -> dict[str, float]:
    """Compute precision and recall using one-to-one finding matches.

    Distance strategies count a pair as a match when its distance is at most
    ``delta``. IoU strategies count a pair as a match when its IoU is at least
    ``delta``. AST strategies require ``source_files``, mapping paths to source
    text. If either input list is empty, the corresponding metric is ``0.0``.
    """
    if matching_strategy not in (
        "line_distance",
        "line_iou",
        "ast_distance",
        "ast_iou",
    ):
        raise ValueError(f"Unsupported matching strategy: {matching_strategy!r}")
    if isinstance(delta, bool) or not isinstance(delta, (int, float)):
        raise ValueError("delta must be a number.")
    if matching_strategy.endswith("distance"):
        if delta < 0:
            raise ValueError("Distance delta must be non-negative.")
    elif not 0 <= delta <= 1:
        raise ValueError("IoU delta must be between 0 and 1.")

    if matching_strategy.startswith("ast_") and source_files is None:
        raise ValueError("source_files is required for AST matching strategies.")

    def pair_matches(predicted: BugReport, ground_truth: BugReport) -> bool:
        if matching_strategy == "line_distance":
            score = compute_line_distance(predicted, ground_truth)
            return score is not None and score <= delta
        if matching_strategy == "line_iou":
            return compute_line_iou(predicted, ground_truth) >= delta
        if matching_strategy == "ast_distance":
            assert source_files is not None
            score = compute_ast_distance(predicted, ground_truth, source_files)
            return score is not None and score <= delta

        assert source_files is not None
        return compute_ast_iou(predicted, ground_truth, source_files) >= delta

    adjacency = [
        [
            truth_index
            for truth_index, truth in enumerate(ground_truths)
            if pair_matches(predicted, truth)
        ]
        for predicted in predictions
    ]
    matched_prediction_by_truth: dict[int, int] = {}

    def assign(prediction_index: int, visited_truths: set[int]) -> bool:
        for truth_index in adjacency[prediction_index]:
            if truth_index in visited_truths:
                continue
            visited_truths.add(truth_index)
            previous_prediction = matched_prediction_by_truth.get(truth_index)
            if previous_prediction is None or assign(previous_prediction, visited_truths):
                matched_prediction_by_truth[truth_index] = prediction_index
                return True
        return False

    true_positives = sum(
        assign(prediction_index, set())
        for prediction_index in range(len(predictions))
    )
    precision = true_positives / len(predictions) if predictions else 0.0
    recall = true_positives / len(ground_truths) if ground_truths else 0.0
    return {"precision": precision, "recall": recall}