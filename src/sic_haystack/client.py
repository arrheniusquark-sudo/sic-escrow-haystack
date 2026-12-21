"""Direct async MCP client for sic-escrow-mcp, for demos and tests.

This is the same transport the Haystack toolset uses, exposed directly so
a scripted two-agent demo can drive the exact ``sic_*`` tools an LLM agent
would call, without needing a model. Safety gates from SicConfig are
checked before every write call.
"""

from __future__ import annotations

import json
from typing import Any

from .config import SicConfig, _check_address
from .roles import check_tool_allowed


def parse_tool_result(result: Any) -> Any:
    """Extract the JSON payload from an MCP CallToolResult."""
    if getattr(result, "isError", False):
        texts = [c.text for c in result.content if getattr(c, "text", None)]
        raise RuntimeError("sic-escrow-mcp tool error: " + (" ".join(texts) or "unknown"))
    for content in result.content:
        text = getattr(content, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
    return None


class SicMcpClient:
    """Async context manager wrapping one sic-escrow-mcp subprocess."""

    def __init__(self, config: SicConfig | None = None) -> None:
        self.config = config or SicConfig.from_env()
        self._stack: Any = None
        self._session: Any = None

    async def __aenter__(self) -> "SicMcpClient":
        from contextlib import AsyncExitStack

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        cfg = self.config
        params = StdioServerParameters(
            command=cfg.command[0],
            args=list(cfg.command[1:]),
            env=cfg.server_env(),
        )
        self._stack = AsyncExitStack()
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._session = None

    async def call(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        # Role gate first: an out-of-role tool never reaches the server.
        check_tool_allowed(self.config.role, tool)
        if self._session is None:
            raise RuntimeError("SicMcpClient must be used as an async context manager")
        return parse_tool_result(await self._session.call_tool(tool, arguments or {}))

    async def list_tool_names(self) -> list[str]:
        if self._session is None:
            raise RuntimeError("SicMcpClient must be used as an async context manager")
        tools = await self._session.list_tools()
        return [tool.name for tool in tools.tools]

    # Read-only tools -----------------------------------------------------
    async def config(self) -> Any:
        return await self.call("sic_config")

    async def quote(self, amount_usdc: str) -> Any:
        self.config.check_amount(amount_usdc)
        return await self.call("sic_quote", {"amountUsdc": amount_usdc})

    async def list_tasks(self) -> Any:
        return await self.call("sic_list_tasks")

    async def read_task(self, task_id: int | str) -> Any:
        return await self.call("sic_read_task", {"taskId": str(task_id)})

    # Write tools (dry-run unless writes were explicitly enabled) ---------
    async def post_task(
        self,
        amount_usdc: str,
        spec: str,
        worker: str | None = None,
        in_seconds: int = 7 * 24 * 3600,
        *,
        dry_run: bool = False,
    ) -> Any:
        self.config.check_amount(amount_usdc)
        self.config.check_write(dry_run=dry_run)
        args: dict[str, Any] = {
            "amountUsdc": amount_usdc,
            "spec": spec,
            "inSeconds": str(in_seconds),
        }
        if worker is not None:
            args["worker"] = _check_address("worker", worker)
        return await self.call("sic_post_task", args)

    async def _task_write(self, tool: str, task_id: int | str, extra: dict[str, Any], dry_run: bool) -> Any:
        self.config.check_write(dry_run=dry_run)
        return await self.call(tool, {"taskId": str(task_id), **extra})

    async def assign_worker(self, task_id: int | str, worker: str, *, dry_run: bool = False) -> Any:
        return await self._task_write(
            "sic_assign_worker", task_id, {"worker": _check_address("worker", worker)}, dry_run
        )

    async def claim(self, task_id: int | str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_claim", task_id, {}, dry_run)

    async def submit(self, task_id: int | str, result: str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_submit", task_id, {"result": result}, dry_run)

    async def accept(self, task_id: int | str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_accept", task_id, {}, dry_run)

    async def finalize(self, task_id: int | str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_finalize", task_id, {}, dry_run)

    async def refund(self, task_id: int | str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_refund", task_id, {}, dry_run)

    async def cancel(self, task_id: int | str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_cancel", task_id, {}, dry_run)

    async def preview_resolve(self, task_id: int | str, worker_bps: int) -> Any:
        if not 0 <= worker_bps <= 10_000:
            raise ValueError("worker_bps must be between 0 and 10000")
        return await self.call(
            "sic_preview_resolve", {"taskId": str(task_id), "workerBps": str(worker_bps)}
        )

    async def resolve(self, task_id: int | str, worker_share_bps: int, *, dry_run: bool = False) -> Any:
        if not 0 <= worker_share_bps <= 10_000:
            raise ValueError("worker_share_bps must be between 0 and 10000")
        return await self._task_write(
            "sic_resolve", task_id, {"workerShareBps": worker_share_bps}, dry_run
        )

    async def dispute(self, task_id: int | str, reason: str, *, dry_run: bool = False) -> Any:
        return await self._task_write("sic_dispute", task_id, {"reason": reason}, dry_run)
