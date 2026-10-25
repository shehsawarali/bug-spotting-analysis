"""Matching utilities for predicted and ground-truth bug reports."""

from __future__ import annotations

import ast
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from inference.llm_inference import BugReport


def compute_line_distance(
    predicted: BugReport, ground_truth: BugReport
) -> int | None:
    """Return the nearest line distance for reports on the same file.

    The distance is the minimum absolute difference between their reported line
    numbers. ``None`` means the reports refer to different files or either has
    no reported lines, since line distance is not meaningful in those cases.
    """
    if predicted["file_path"] != ground_truth["file_path"]:
        return None

    predicted_lines = predicted["lines"]
    ground_truth_lines = ground_truth["lines"]
    if not predicted_lines or not ground_truth_lines:
        return None

    return min(
        abs(predicted_line - ground_truth_line)
        for predicted_line in predicted_lines
        for ground_truth_line in ground_truth_lines
    )


def compute_line_iou(predicted: BugReport, ground_truth: BugReport) -> float:
    """Return the intersection-over-union score for reported lines.

    Lines are compared as sets and only match when both reports refer to the
    same file. Different files or two empty line sets produce a score of 0.0.
    """
    if predicted["file_path"] != ground_truth["file_path"]:
        return 0.0

    predicted_lines = set(predicted["lines"])
    ground_truth_lines = set(ground_truth["lines"])
    union = predicted_lines | ground_truth_lines
    if not union:
        return 0.0

    return len(predicted_lines & ground_truth_lines) / len(union)


def _build_ast_match_context(
    predicted: BugReport,
    ground_truth: BugReport,
    source_files: Mapping[str, str],
) -> tuple[set[ast.AST], set[ast.AST], dict[ast.AST, ast.AST]] | None:
    file_path = predicted["file_path"]
    if file_path != ground_truth["file_path"]:
        return None

    tree = ast.parse(source_files[file_path], filename=file_path)
    parent_by_node: dict[ast.AST, ast.AST] = {}
    nodes_by_line: dict[int, set[ast.AST]] = {}

    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_by_node[child] = parent

        start_line = getattr(parent, "lineno", None)
        if not isinstance(start_line, int):
            continue
        end_line = getattr(parent, "end_lineno", start_line)
        if not isinstance(end_line, int):
            end_line = start_line
        for line in range(start_line, end_line + 1):
            nodes_by_line.setdefault(line, set()).add(parent)

    def nodes_for_lines(lines: list[int]) -> set[ast.AST]:
        selected: set[ast.AST] = set()
        for line in lines:
            candidates = nodes_by_line.get(line, set())
            for node in candidates:
                has_matching_descendant = False
                for candidate in candidates - {node}:
                    ancestor = candidate
                    while ancestor in parent_by_node:
                        ancestor = parent_by_node[ancestor]
                        if ancestor is node:
                            has_matching_descendant = True
                            break
                    if has_matching_descendant:
                        break
                if not has_matching_descendant:
                    selected.add(node)
        return selected

    predicted_nodes = nodes_for_lines(predicted["lines"])
    ground_truth_nodes = nodes_for_lines(ground_truth["lines"])
    return predicted_nodes, ground_truth_nodes, parent_by_node


def compute_ast_iou(
    predicted: BugReport,
    ground_truth: BugReport,
    source_files: Mapping[str, str],
) -> float:
    """Compute IoU over AST nodes whose source spans overlap the reported lines.

    ``source_files`` maps repository-relative file paths to source text. A
    different-file pair or two empty node sets has an IoU of ``0.0``.
    """
    context = _build_ast_match_context(predicted, ground_truth, source_files)
    if context is None:
        return 0.0

    predicted_nodes, ground_truth_nodes, _ = context
    union = predicted_nodes | ground_truth_nodes
    if not union:
        return 0.0

    return len(predicted_nodes & ground_truth_nodes) / len(union)


def compute_ast_distance(
    predicted: BugReport,
    ground_truth: BugReport,
    source_files: Mapping[str, str],
) -> int | None:
    """Return the shortest AST parent-child edge distance between report nodes.

    Reports are mapped to AST nodes by source-span overlap. ``None`` is returned
    when the reports refer to different files or neither maps to a node.
    """
    context = _build_ast_match_context(predicted, ground_truth, source_files)
    if context is None:
        return None

    predicted_nodes, ground_truth_nodes, parent_by_node = context
    if not predicted_nodes or not ground_truth_nodes:
        return None

    def ancestor_distances(node: ast.AST) -> dict[ast.AST, int]:
        distances = {node: 0}
        current = node
        distance = 0
        while current in parent_by_node:
            current = parent_by_node[current]
            distance += 1
            distances[current] = distance
        return distances

    predicted_ancestors = {
        node: ancestor_distances(node) for node in predicted_nodes
    }
    minimum_distance: int | None = None
    for ground_truth_node in ground_truth_nodes:
        ground_truth_ancestors = ancestor_distances(ground_truth_node)
        for predicted_node_ancestors in predicted_ancestors.values():
            common_ancestors = predicted_node_ancestors.keys() & ground_truth_ancestors.keys()
            if common_ancestors:
                distance = min(
                    predicted_node_ancestors[ancestor]
                    + ground_truth_ancestors[ancestor]
                    for ancestor in common_ancestors
                )
                if minimum_distance is None or distance < minimum_distance:
                    minimum_distance = distance

    return minimum_distance