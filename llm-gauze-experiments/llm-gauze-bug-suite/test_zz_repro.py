"""Reproduction tests for injected bugs the upstream suite does not catch.

Each test passes on the pristine repository and fails once its bug is injected.
Kept outside the reviewed workspace, like the upstream tests.
"""

import asyncio
import copy
import json
import random
import string

from app.proxy import Proxy
from app.recorder import Recorder
from app.remediation.base import Diagnosis, RetryPolicy
from app.remediation.loop import ThinkingLoopDetector
from app.remediation.overflow import MessageOverflowGuard
from app.remediation.stall import StallDetector
from app.remediation.tool_call import ToolCallGuard


def test_repro_B02_backoff_receives_one_based_attempt(tmp_path):
    proxy = Proxy(Recorder(tmp_path / "records.jsonl"))
    seen: list[int] = []

    class SpyBackoff:
        def delay(self, attempt: int) -> float:
            seen.append(attempt)
            return 0.0

    proxy.retry_policy = RetryPolicy(
        max_attempts=3, detector=proxy.retry_policy.detector, backoff=SpyBackoff()
    )
    decision = asyncio.run(
        proxy._retry_decision(Diagnosis(retryable=True, reason="transient"), 1, 3)
    )
    assert decision == "retry"
    assert seen == [1]


def test_repro_B04_tool_call_only_event_resets_gap_timer():
    now = [0.0]
    detector = StallDetector(
        ttft_seconds=10, gap_seconds=5, speed_floor_enabled=False, clock=lambda: now[0]
    )
    detector.note(content="hi")
    now[0] = 4.0
    detector.note(tool_calls=[{"function": {"name": "f", "arguments": '{"a'}}])
    now[0] = 8.0
    assert detector.check() is None


def test_repro_B06_loop_detected_after_first_window():
    rng = random.Random(0)
    detector = ThinkingLoopDetector(
        window_bytes=4096, min_output_fraction=0.25, compression_ratio=0.22
    )
    detector.note(content="".join(rng.choice(string.ascii_letters) for _ in range(4096)))
    detector.note(content="the same line again\n" * 400)
    assert detector.check() is not None


def test_repro_B09_process_does_not_mutate_input():
    guard = MessageOverflowGuard(threshold=10, truncate=True, warning="WARN")
    body = {"messages": [{"role": "user", "content": "q"}, {"role": "tool", "content": "x" * 50}]}
    original = copy.deepcopy(body)
    new_body, changes = guard.process(body)
    assert changes and new_body["messages"][1]["content"].startswith("WARN")
    assert body == original


def test_repro_B10_nested_truncation_is_repaired():
    calls = [{"function": {"name": "f", "arguments": '{"a": [1, 2'}}]
    changes = ToolCallGuard().validate(calls)
    assert changes == [{"kind": "repaired_arguments", "index": 0}]
    assert json.loads(calls[0]["function"]["arguments"]) == {"a": [1, 2]}
