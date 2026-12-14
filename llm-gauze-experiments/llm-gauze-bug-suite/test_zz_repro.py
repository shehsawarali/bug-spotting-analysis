"""Reproduction tests for injected bugs the upstream suite does not catch.

Each test passes on the pristine repository and fails once its bug is injected.
Kept outside the reviewed workspace, like the upstream tests.
"""

import asyncio
import json
import random
import string

import httpx
from app.config import settings
from app.proxy import Proxy
from app.recorder import Recorder
from app.remediation.base import Diagnosis, StreamVerdict, Turn, VerdictKind
from app.remediation.loop import ThinkingLoopDetector
from app.remediation.loop_retry import LoopRetryPolicy
from app.remediation.runaway import RunawayReasoningDetector
from app.remediation.tool_call import ToolCallGuard
from starlette.requests import Request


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


def _forward_buffered(tmp_path, handler):
    """Drive Proxy.forward on a non-chat route against a mock httpx transport.

    Self-contained (no upstream test helpers), so a change to upstream's tests
    can't break collection of these repro tests.
    """
    overrides = {
        "loop_detection_enabled": False,
        "retry_max_attempts": 3,
        "retry_backoff_initial": 0.0,
        "retry_backoff_jitter": False,
        "header_timeout_enabled": False,
        "total_deadline_enabled": False,
    }
    saved = {key: getattr(settings, key) for key in overrides}
    try:
        for key, value in overrides.items():
            setattr(settings, key, value)
        proxy = Proxy(Recorder(tmp_path / "repro.jsonl"))
        proxy.client = httpx.AsyncClient(
            base_url="http://upstream.test", transport=httpx.MockTransport(handler)
        )
        body = json.dumps({"prompt": "hi"}).encode()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/completions",
            "raw_path": b"/v1/completions",
            "query_string": b"",
            "headers": [
                (b"content-type", b"application/json"),
                (b"host", b"127.0.0.1"),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8000),
        }

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        return asyncio.run(proxy.forward(Request(scope, receive), "v1/completions"))
    finally:
        for key, value in saved.items():
            setattr(settings, key, value)


class _FailingBody(httpx.AsyncByteStream):
    """A response body whose read fails; records every instance and whether it was closed."""

    opened: list["_FailingBody"] = []

    def __init__(self) -> None:
        self.closed = False
        _FailingBody.opened.append(self)

    async def __aiter__(self):
        raise ValueError("body read failed")
        yield b""  # pragma: no cover

    async def aclose(self) -> None:
        self.closed = True


def test_repro_B20_buffered_response_closed_when_read_fails(tmp_path):
    _FailingBody.opened = []

    async def handler(request):
        return httpx.Response(
            200, headers={"content-type": "application/json"}, stream=_FailingBody()
        )

    resp = _forward_buffered(tmp_path, handler)
    assert resp.status_code == 502, (resp.status_code, resp.body)
    assert _FailingBody.opened, "no upstream response was opened"
    leaked = sum(not body.closed for body in _FailingBody.opened)
    assert leaked == 0, (
        f"{leaked} of {len(_FailingBody.opened)} upstream responses were never closed"
    )


def test_repro_B25_loop_retry_fires_only_on_a_loop_verdict():
    policy = LoopRetryPolicy(
        max_attempts=1,
        increment=0.1,
        temperature=0.8,
        repeat_penalty=1.1,
        presence_penalty=0.0,
        frequency_penalty=0.0,
    )
    looped = Turn(verdict=StreamVerdict(kind=VerdictKind.LOOP))
    runaway = Turn(verdict=StreamVerdict(kind=VerdictKind.RUNAWAY_REASONING))
    assert policy.applies(looped, {}) is True
    assert policy.applies(runaway, {}) is False


def test_repro_B30_disabled_recorder_does_not_create_its_directory(tmp_path):
    target = tmp_path / "not-created" / "records.jsonl"
    Recorder(target, enabled=False)
    assert not target.parent.exists()


def _forward_chat(tmp_path, handler, **overrides):
    """Drive Proxy.forward on the chat-completions (streaming) path against a mock transport.

    Self-contained, like ``_forward_buffered``. The pipeline shares the proxy's client, so
    both are pointed at the mock transport.
    """
    settings_used = {
        "retry_max_attempts": 1,
        "retry_backoff_initial": 0.0,
        "retry_backoff_jitter": False,
        "header_timeout_enabled": False,
        "total_deadline_enabled": False,
        "message_overflow_enabled": False,
        **overrides,
    }
    saved = {key: getattr(settings, key) for key in settings_used}
    try:
        for key, value in settings_used.items():
            setattr(settings, key, value)
        proxy = Proxy(Recorder(tmp_path / "repro.jsonl"))
        proxy.client = httpx.AsyncClient(
            base_url="http://upstream.test", transport=httpx.MockTransport(handler)
        )
        proxy.pipeline.client = proxy.client
        body = json.dumps({"messages": [{"role": "user", "content": "hi"}]}).encode()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/chat/completions",
            "raw_path": b"/v1/chat/completions",
            "query_string": b"",
            "headers": [
                (b"content-type", b"application/json"),
                (b"host", b"127.0.0.1"),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8000),
        }

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        return asyncio.run(proxy.forward(Request(scope, receive), "v1/chat/completions"))
    finally:
        for key, value in saved.items():
            setattr(settings, key, value)


def test_repro_B32_streaming_path_returns_an_upstream_400(tmp_path):
    error = {"error": {"message": "bad request", "type": "invalid_request_error"}}

    async def handler(request):
        return httpx.Response(400, json=error)

    resp = _forward_chat(tmp_path, handler, stall_detection_enabled=True)
    assert resp.status_code == 400, (resp.status_code, resp.body)
    assert json.loads(resp.body) == error


def test_repro_B33_first_retry_waits_the_initial_backoff(tmp_path, monkeypatch):
    overrides = {
        "retry_max_attempts": 3,
        "retry_backoff_initial": 0.25,
        "retry_backoff_base": 2.0,
        "retry_backoff_max": 30.0,
        "retry_backoff_jitter": False,
    }
    saved = {key: getattr(settings, key) for key in overrides}
    slept: list[float] = []

    async def fake_sleep(delay):
        slept.append(delay)

    try:
        for key, value in overrides.items():
            setattr(settings, key, value)
        proxy = Proxy(Recorder(tmp_path / "repro.jsonl"))
        monkeypatch.setattr("app.proxy.asyncio.sleep", fake_sleep)
        failed = Diagnosis(retryable=True, reason="retryable HTTP status 503")
        decision = asyncio.run(proxy._retry_decision(failed, 1, 3))
    finally:
        for key, value in saved.items():
            setattr(settings, key, value)
    assert decision == "retry"
    # "Initial backoff delay, in seconds (before the first retry)" (config.py).
    assert slept == [0.25]
