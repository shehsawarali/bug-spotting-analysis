"""Reproduction tests for injected bugs the upstream suite does not catch.

Each test passes on the pristine repository and fails once its bug is injected.
Kept outside the reviewed workspace, like the upstream tests.
"""

import json
import random
import string

import httpx
from app.remediation.loop import ThinkingLoopDetector
from app.remediation.runaway import RunawayReasoningDetector
from app.remediation.tool_call import ToolCallGuard
from test_proxy_buffered import _run_forward


def test_repro_B06_loop_detected_after_first_window():
    rng = random.Random(0)
    detector = ThinkingLoopDetector(
        window_bytes=4096, min_output_fraction=0.25, compression_ratio=0.22
    )
    detector.note(
        content="".join(rng.choice(string.ascii_letters) for _ in range(4096))
    )
    detector.note(content="the same line again\n" * 400)
    assert detector.check() is not None


def test_repro_B10_nested_truncation_is_repaired():
    calls = [{"function": {"name": "f", "arguments": '{"a": [1, 2'}}]
    changes = ToolCallGuard().validate(calls)
    assert changes == [{"kind": "repaired_arguments", "index": 0}]
    assert json.loads(calls[0]["function"]["arguments"]) == {"a": [1, 2]}


def test_repro_B17_runaway_budget_counts_tokens_not_characters():
    detector = RunawayReasoningDetector(token_threshold=100)
    # ~37 tokens of reasoning (150 characters at ~4 characters per token): well under budget.
    detector.note(reasoning="x" * 150)
    assert detector.check() is None


class _FailingBody(httpx.AsyncByteStream):
    closed = False

    async def __aiter__(self):
        raise ValueError("body read failed")
        yield b""  # pragma: no cover

    async def aclose(self) -> None:
        _FailingBody.closed = True


def test_repro_B20_buffered_response_closed_when_read_fails(tmp_path):
    _FailingBody.closed = False

    async def handler(request):
        return httpx.Response(
            200, headers={"content-type": "application/json"}, stream=_FailingBody()
        )

    resp = _run_forward(
        tmp_path, handler, header_timeout_enabled=False, total_deadline_enabled=False
    )
    assert resp.status_code == 502, (resp.status_code, resp.body)
    assert _FailingBody.closed, "the streamed upstream response was never closed"
