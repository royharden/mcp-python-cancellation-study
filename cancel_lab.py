"""In-memory MCP cancellation and timeout cleanup lab.

Drives the pinned SDK's memory-stream client (`Client(..., mode="legacy")`),
which is the path that uses `create_client_server_memory_streams` and
`JSONRPCDispatcher`. Distinct from the batch-1 stdio lifecycle audit: no
subprocess server, no PID reap, no deadline mapping.

A cancelled task and a `read_timeout_seconds` expiry must release the tool's
hold and leave the client pending map and the server tools/call tracker empty.
`--swallow` is the negative control: the handler keeps the hold, and the
process exits 1.
"""
import json
import sys

import anyio
from mcp import Client
from mcp.server import MCPServer
from mcp.shared.exceptions import MCPError
from mcp_types import REQUEST_TIMEOUT

HOLD = "slot"
FOLLOWUP = "next-ok"
# Covers the 1s read timeout plus the cancel/cleanup handoff on a slow mount.
# The transport's 2s server-shutdown grace runs later, during Client exit.
CASE_BUDGET_SECONDS = 8
# Long enough that the cancel case is the caller, not this read timeout.
CANCEL_READ_TIMEOUT_SECONDS = 30
# Time-based feature under test. The assertion is the SDK error code, not elapsed time.
TIMEOUT_READ_SECONDS = 1.0


class OpenToolCalls:
    """Counts tools/call requests still inside the server middleware chain."""

    def __init__(self):
        self.count = 0

    async def __call__(self, ctx, call_next):
        track = ctx.method == "tools/call"
        if track:
            self.count += 1
        try:
            return await call_next(ctx)
        finally:
            if track:
                self.count -= 1


def _pending_count(client):
    # The public client has no pending-response accessor. The memory-stream
    # dispatcher drops this map in send_raw_request's finally; reading it is
    # how a late response would still be visible.
    dispatcher = client.session._dispatcher
    if type(dispatcher).__name__ != "JSONRPCDispatcher":
        raise RuntimeError(f"expected memory-stream dispatcher, got {type(dispatcher).__name__}")
    return len(dispatcher._pending)


async def run_case(kind, swallow):
    """Return the observed cleanup report for one cancel or timeout case."""
    holds = set()
    started = anyio.Event()
    finished = anyio.Event()
    swallowed = anyio.Event()
    release = anyio.Event()
    tracker = OpenToolCalls()
    server = MCPServer("w86-cancel-lab", middleware=[tracker])

    @server.tool()
    async def hold(title: str) -> str:
        holds.add(title)
        started.set()
        try:
            await release.wait()
        except anyio.get_cancelled_exc_class():
            if swallow:
                swallowed.set()
            raise
        finally:
            if not swallow:
                holds.discard(title)
                finished.set()
        return "held"

    @server.tool()
    async def echo(text: str) -> str:
        return text

    async with Client(server, mode="legacy", raise_exceptions=True) as client:
        with anyio.fail_after(CASE_BUDGET_SECONDS):
            code = None
            if kind == "cancel":
                async with anyio.create_task_group() as group:

                    async def caller():
                        await client.call_tool(
                            "hold", {"title": HOLD}, read_timeout_seconds=CANCEL_READ_TIMEOUT_SECONDS,
                        )

                    group.start_soon(caller)
                    await started.wait()
                    group.cancel_scope.cancel()
            else:
                async with anyio.create_task_group() as group:
                    outcome = {}

                    async def caller():
                        try:
                            await client.call_tool(
                                "hold", {"title": HOLD}, read_timeout_seconds=TIMEOUT_READ_SECONDS,
                            )
                        except MCPError as exc:
                            outcome["code"] = exc.code
                        else:
                            outcome["code"] = None

                    group.start_soon(caller)
                    await started.wait()
                code = outcome.get("code")
                if code is None:
                    raise RuntimeError("timed-out call returned a result")
            if swallow:
                await swallowed.wait()
            else:
                await finished.wait()
            report = {
                "code": code,
                "followup": None,
                "kind": kind,
                "open_calls": tracker.count,
                "pending_after_followup": None,
                "pending_left": _pending_count(client),
                "released": HOLD not in holds,
                "swallow": swallow,
            }
            if not swallow:
                follow = await client.call_tool("echo", {"text": FOLLOWUP})
                report["followup"] = follow.content[0].text
                report["pending_after_followup"] = _pending_count(client)
        return report


def verdict(report):
    leaked = (not report["released"]) or report["open_calls"] != 0 or report["pending_left"] != 0
    if report["swallow"]:
        # The control is broken cleanup. Exit 1 only when that leak is visible.
        return 1 if leaked else 0
    timed_out = report["kind"] == "cancel" or report["code"] == REQUEST_TIMEOUT
    healthy = (
        not leaked
        and timed_out
        and report["followup"] == FOLLOWUP
        and report["pending_after_followup"] == 0
    )
    return 0 if healthy else 1


def main(argv):
    if len(argv) < 2 or argv[1] not in ("cancel", "timeout"):
        print("usage: cancel_lab.py cancel|timeout [--swallow]", file=sys.stderr)
        return 2
    swallow = "--swallow" in argv[2:]
    try:
        report = anyio.run(run_case, argv[1], swallow)
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc)}, sort_keys=True))
        return 1
    print(json.dumps(report, sort_keys=True))
    return verdict(report)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
