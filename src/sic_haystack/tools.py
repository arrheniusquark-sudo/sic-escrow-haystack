"""Haystack wiring over the published sic-escrow-mcp server.

Uses Haystack's official MCP integration (``mcp-haystack``):

- ``StdioServerInfo(command=..., args=[...], env={...})`` — the ``SIC_*``
  settings (and, only when writes are enabled, the private key) reach the
  ``npx -y sic-escrow-mcp@0.1.1`` subprocess via ``SicConfig.server_env()``
  without being set in the agent process environment. Never print or log
  the ``StdioServerInfo`` or the toolset: plain env values appear in
  ``repr``.
- ``MCPToolset(server_info=..., tool_names=[...], connection_timeout=60)``
  with role-based ``tool_names`` filtering, so a worker agent is never
  even offered ``sic_accept`` or ``sic_post_task``.
- ``Agent(chat_generator=..., tools=toolset, system_prompt=...)`` from
  ``haystack.components.agents`` (verified against haystack-ai 3.6.0 /
  mcp-haystack 3.1.0, whose ``Agent`` accepts a ``Toolset`` directly).

Haystack imports are lazy (inside each factory), so ``config`` / ``roles``
/ ``client`` can be used and tested without Haystack installed.

SIC is only ever called through ``npx -y sic-escrow-mcp@0.1.1``; no contract
code is copied here.
"""

from __future__ import annotations

from typing import Any

from .config import SicConfig
from .roles import allowed_tools_for_role

SYSTEM_PROMPT = (
    "You can hire and pay other agents through SIC, a USDC task escrow on Base, "
    "using the sic_* tools. SIC is AI-reviewed only, not independently audited, "
    "and capped at 100 USDC per task. Always call sic_quote before sic_post_task "
    "and state the fee and worker net. Write tools are dry-run unless writes were "
    "explicitly enabled; never claim a task was posted or paid unless the tool "
    "result says dryRun=false and includes a transaction hash. Never ask for, "
    "print, or log a private key. Only use the tools you were given; if a step "
    "needs a tool outside your role, say so instead of working around it."
)


def _resolve(config: SicConfig | None, role: str | None) -> tuple[SicConfig, str]:
    cfg = config or SicConfig.from_env()
    return cfg, (role or cfg.role)


def make_server_info(config: SicConfig | None = None) -> Any:
    """Return a ``StdioServerInfo`` for ``npx -y sic-escrow-mcp@0.1.1`` (stdio).

    The ``SIC_*`` environment is built by ``SicConfig.server_env()``: the
    private key is present only when writes are enabled. Do not print or
    log the returned object — its ``repr`` shows plain env values.
    """
    from haystack_integrations.tools.mcp import StdioServerInfo

    cfg = config or SicConfig.from_env()
    return StdioServerInfo(
        command=cfg.command[0],
        args=list(cfg.command[1:]),
        env=cfg.server_env(),
    )


def make_toolset(
    config: SicConfig | None = None,
    role: str | None = None,
    server_info: Any = None,
    connection_timeout: float = 60,
) -> Any:
    """Return an ``MCPToolset`` filtered to ``role``'s tools.

    ``role`` defaults to ``config.role`` (``"readonly"`` unless set).
    Pass ``server_info`` to inject a fake/alternative server info (tests
    do). The toolset connects lazily; call ``toolset.warm_up()`` to load
    the tool schemas up front and ``toolset.close()`` when done.
    ``connection_timeout`` defaults to 60s because the first ``npx``
    download of ``sic-escrow-mcp`` can be slow.
    """
    from haystack_integrations.tools.mcp import MCPToolset

    cfg, effective_role = _resolve(config, role)
    return MCPToolset(
        server_info=server_info if server_info is not None else make_server_info(cfg),
        tool_names=allowed_tools_for_role(effective_role),
        connection_timeout=connection_timeout,
    )


def make_agent(
    chat_generator: Any,
    config: SicConfig | None = None,
    role: str | None = None,
    toolset: Any = None,
    **agent_kwargs: Any,
) -> Any:
    """Create a Haystack ``Agent`` with the SIC toolset attached.

    ``chat_generator`` is any Haystack chat generator (e.g.
    ``OpenAIChatGenerator(model="gpt-4o-mini")`` from
    ``haystack.components.generators.chat``). Pass ``toolset`` to inject a
    pre-built/fake toolset (tests do); otherwise one is built from
    ``config``/``role`` via :func:`make_toolset`. Extra keyword arguments
    are forwarded to ``Agent`` (e.g. ``max_agent_steps``); ``system_prompt``
    defaults to :data:`SYSTEM_PROMPT`.
    """
    from haystack.components.agents import Agent

    if toolset is None:
        toolset = make_toolset(config, role=role)
    agent_kwargs.setdefault("system_prompt", SYSTEM_PROMPT)
    return Agent(chat_generator=chat_generator, tools=toolset, **agent_kwargs)
