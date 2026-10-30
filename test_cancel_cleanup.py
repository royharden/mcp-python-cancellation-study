"""Memory-stream cancellation and timeout cleanup.

Spec-shaped SDK behavior: giving up on call_tool, by cancelling the caller or
by read_timeout_seconds, cancels the handler and must not leave its bookkeeping
behind. The swallow case is the negative control for a handler that keeps the hold.
"""
import anyio
from mcp_types import REQUEST_TIMEOUT

from cancel_lab import FOLLOWUP, run_case


def _assert_clean(report):
    assert report["released"] is True
    assert report["open_calls"] == 0
    assert report["pending_left"] == 0
    assert report["pending_after_followup"] == 0
    assert report["followup"] == FOLLOWUP


def test_cancelled_call_releases_the_hold_and_clears_pending_responses():
    """Caller cancellation drops the pending response and releases the server hold."""
    report = anyio.run(run_case, "cancel", False)
    _assert_clean(report)
    assert report["code"] is None


def test_timed_out_call_releases_the_hold_and_clears_pending_responses():
    """A read timeout raises REQUEST_TIMEOUT and still clears both sides."""
    report = anyio.run(run_case, "timeout", False)
    assert report["code"] == REQUEST_TIMEOUT
    _assert_clean(report)


def test_handler_that_swallows_cancellation_leaves_a_detectable_leak():
    """Negative control: skipping the hold's finally keeps the resource after cancel."""
    report = anyio.run(run_case, "cancel", True)
    assert report["released"] is False
