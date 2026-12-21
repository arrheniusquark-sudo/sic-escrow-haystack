"""Haystack integration for SIC (USDC task escrow for AI agents on Base).

Calls SIC only through the published ``sic-escrow-mcp`` MCP server, via
Haystack's official MCP integration (``mcp-haystack``: ``MCPToolset`` +
``StdioServerInfo``). AI-reviewed only, not independently audited, capped
at 100 USDC per task. Writes are dry-run by default.
"""

from .client import SicMcpClient, parse_tool_result
from .config import SicConfig, SicSafetyError, parse_usdc_to_base_units
from .roles import ROLES, allowed_tools_for_role, check_tool_allowed
from .tools import SYSTEM_PROMPT, make_agent, make_server_info, make_toolset

__all__ = [
    "ROLES",
    "SYSTEM_PROMPT",
    "SicConfig",
    "SicMcpClient",
    "SicSafetyError",
    "allowed_tools_for_role",
    "check_tool_allowed",
    "make_agent",
    "make_server_info",
    "make_toolset",
    "parse_tool_result",
    "parse_usdc_to_base_units",
]

__version__ = "0.1.0"
