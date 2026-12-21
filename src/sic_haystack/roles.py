"""Role-based filtering of the ``sic_*`` MCP tools.

Least privilege by construction: an agent is only *offered* the tools its
role needs (``MCPToolset(tool_names=...)``), and the scripted client
refuses out-of-role calls before they reach the server. In particular a
worker can claim/submit/dispute but can never post a task or accept (pay
for) its own work; only a poster can post/assign/accept/finalize/refund/
cancel; only an arbiter gets ``sic_resolve``.
"""

from __future__ import annotations

READONLY_TOOLS: tuple[str, ...] = (
    "sic_config",
    "sic_quote",
    "sic_list_tasks",
    "sic_read_task",
    "sic_preview_resolve",
)

POSTER_TOOLS: tuple[str, ...] = READONLY_TOOLS + (
    "sic_post_task",
    "sic_assign_worker",
    "sic_accept",
    "sic_finalize",
    "sic_refund",
    "sic_cancel",
    "sic_dispute",
)

WORKER_TOOLS: tuple[str, ...] = READONLY_TOOLS + (
    "sic_claim",
    "sic_submit",
    "sic_dispute",
)

ARBITER_TOOLS: tuple[str, ...] = READONLY_TOOLS + (
    "sic_resolve",
    "sic_dispute",
)

ALL_TOOLS: tuple[str, ...] = (
    "sic_config",
    "sic_quote",
    "sic_list_tasks",
    "sic_read_task",
    "sic_preview_resolve",
    "sic_post_task",
    "sic_assign_worker",
    "sic_claim",
    "sic_submit",
    "sic_accept",
    "sic_finalize",
    "sic_dispute",
    "sic_resolve",
    "sic_refund",
    "sic_cancel",
)

ROLES: dict[str, tuple[str, ...]] = {
    "readonly": READONLY_TOOLS,
    "poster": POSTER_TOOLS,
    "worker": WORKER_TOOLS,
    "arbiter": ARBITER_TOOLS,
    "all": ALL_TOOLS,
}

WRITE_TOOLS: frozenset[str] = frozenset(set(ALL_TOOLS) - set(READONLY_TOOLS))


def allowed_tools_for_role(role: str) -> list[str]:
    """Return the ``allowed_tools`` list for ``role`` (a fresh list)."""
    try:
        return list(ROLES[role])
    except KeyError:
        raise ValueError(
            f"role must be one of {sorted(ROLES)}, got {role!r}"
        ) from None


def check_tool_allowed(role: str, tool: str) -> None:
    """Raise SicSafetyError if ``tool`` is outside ``role``."""
    from .config import SicSafetyError

    if tool not in ROLES.get(role, ()):
        raise SicSafetyError(f"tool {tool!r} is not allowed for role {role!r}")
