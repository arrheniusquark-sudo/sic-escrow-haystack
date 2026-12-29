"""Configuration and safety gates for the SIC Haystack integration.

SIC is AI-reviewed only, not independently audited, and capped at 100 USDC
per task and 1,000 USDC in total. Writes are dry-run by default here and in
the underlying ``sic-escrow-mcp`` server.

Safety defaults enforced in this layer, before any MCP call is made:

- read-only unless ``allow_writes=True`` is set explicitly;
- Base mainnet writes refused unless ``mainnet=True`` is set explicitly
  (the MCP server enforces the same rule via ``SIC_MAINNET``);
- a per-task spend cap (default 5 USDC, never above SIC's 100 USDC cap)
  checked with integer base units, never floats;
- the private key is passed to the MCP subprocess only when writes are
  enabled, is hidden from ``repr``, and is never printed or logged;
- a role (readonly/poster/worker/arbiter/all) that filters which ``sic_*``
  tools an agent is even offered — a worker never gets ``sic_accept`` or
  ``sic_post_task`` (see ``roles.py``).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

BASE_MAINNET_ESCROW = "0x6a156bb17046cb941b79ac7691b242163f98a472"
BASE_MAINNET_USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
BASE_MAINNET_RPC = "https://mainnet.base.org"
SIC_MAX_TASK_USDC = "100"

_PASSTHROUGH_ENV = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE",
)

_ADDRESS_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
_USDC_DECIMALS = 6


class SicSafetyError(ValueError):
    """Raised when a safety gate refuses a configuration or a call."""


def parse_usdc_to_base_units(amount: str) -> int:
    """Parse a decimal USDC string into integer base units (no floats)."""
    if not isinstance(amount, str):
        raise SicSafetyError(f"amount must be a decimal USDC string, got {amount!r}")
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError) as exc:
        raise SicSafetyError(f"amount must be a decimal USDC string, got {amount!r}") from exc
    if not value.is_finite() or value <= 0:
        raise SicSafetyError("amount must be positive")
    scaled = value * (10**_USDC_DECIMALS)
    if scaled != scaled.to_integral_value():
        raise SicSafetyError("amount has more than 6 decimal places (USDC base units)")
    return int(scaled)


def _check_address(name: str, value: str) -> str:
    if not _ADDRESS_RE.match(value or ""):
        raise SicSafetyError(f"{name} must be a 0x-prefixed 20-byte address")
    return value


@dataclass(frozen=True)
class SicConfig:
    """How to reach SIC through the published ``sic-escrow-mcp`` server."""

    rpc_url: str = BASE_MAINNET_RPC
    escrow_address: str = BASE_MAINNET_ESCROW
    usdc_address: str = BASE_MAINNET_USDC
    allow_writes: bool = False
    mainnet: bool = False
    max_task_usdc: str = "5"
    role: str = "readonly"
    private_key: str | None = field(default=None, repr=False)
    command: tuple[str, ...] = ("npx", "-y", "sic-escrow-mcp@0.1.1")

    def __post_init__(self) -> None:
        from .roles import ROLES  # local import: roles imports nothing from config

        _check_address("escrow_address", self.escrow_address)
        _check_address("usdc_address", self.usdc_address)
        if parse_usdc_to_base_units(self.max_task_usdc) > parse_usdc_to_base_units(
            SIC_MAX_TASK_USDC
        ):
            raise SicSafetyError(
                f"max_task_usdc exceeds SIC's {SIC_MAX_TASK_USDC} USDC per-task cap"
            )
        if self.role not in ROLES:
            raise SicSafetyError(f"role must be one of {sorted(ROLES)}, got {self.role!r}")
        if not self.command:
            raise SicSafetyError("command must not be empty")
        if self.allow_writes and not self.private_key:
            raise SicSafetyError(
                "allow_writes=True requires private_key from your own secret store; "
                "without it the integration stays read-only"
            )
        if self.allow_writes and self._looks_like_mainnet() and not self.mainnet:
            raise SicSafetyError(
                "Base mainnet writes are refused unless mainnet=True "
                "(SIC_MAINNET=true) is set explicitly"
            )

    def _looks_like_mainnet(self) -> bool:
        return (
            self.escrow_address.lower() == BASE_MAINNET_ESCROW.lower()
            or "mainnet.base.org" in self.rpc_url
        )

    @classmethod
    def base_mainnet_readonly(cls) -> "SicConfig":
        """Read-only Base mainnet config. Mainnet writes stay refused until
        ``mainnet=True`` and ``allow_writes=True`` are both explicit."""
        return cls(mainnet=True, allow_writes=False, role="readonly")

    @classmethod
    def from_env(cls) -> "SicConfig":
        """Build from SIC_* environment variables. Keys come from the
        environment / secret store only, never from a committed file."""
        return cls(
            rpc_url=os.environ.get("SIC_RPC_URL", BASE_MAINNET_RPC),
            escrow_address=os.environ.get("SIC_ESCROW_ADDRESS", BASE_MAINNET_ESCROW),
            usdc_address=os.environ.get("SIC_USDC_ADDRESS", BASE_MAINNET_USDC),
            allow_writes=os.environ.get("SIC_MCP_ALLOW_WRITES") == "true",
            mainnet=os.environ.get("SIC_MAINNET") == "true",
            max_task_usdc=os.environ.get("SIC_MCP_MAX_TASK_USDC", "5"),
            role=os.environ.get("SIC_ROLE", "readonly"),
            private_key=os.environ.get("SIC_PRIVATE_KEY") or None,
        )

    @property
    def max_task_base_units(self) -> int:
        return parse_usdc_to_base_units(self.max_task_usdc)

    def check_amount(self, amount_usdc: str) -> int:
        """Return base units, refusing amounts above the spend cap."""
        base_units = parse_usdc_to_base_units(amount_usdc)
        if base_units > self.max_task_base_units:
            raise SicSafetyError(
                f"amount {amount_usdc} USDC exceeds the per-task spend cap "
                f"of {self.max_task_usdc} USDC"
            )
        return base_units

    def check_write(self, *, dry_run: bool = False) -> None:
        if dry_run:
            return
        if not self.allow_writes:
            raise SicSafetyError(
                "writes are disabled: set allow_writes=True (and SIC_MCP_ALLOW_WRITES=true) "
                "explicitly, or pass dry_run=True to preview the call"
            )
        if self._looks_like_mainnet() and not self.mainnet:
            raise SicSafetyError(
                "Base mainnet writes are refused unless mainnet=True is set explicitly"
            )

    def server_env(self) -> dict[str, str]:
        """Environment for the ``sic-escrow-mcp`` subprocess.

        Passed to ``StdioServerInfo(..., env=...)`` (mcp-haystack forwards
        it to the MCP stdio transport, which merges it over a small safe
        inherited set such as PATH). Never print or log the resulting
        ``StdioServerInfo``/toolset: its ``repr`` shows plain env values.
        The
        private key is included only when writes are enabled, so a
        read-only agent process never holds signing material.
        """
        env = {
            "SIC_RPC_URL": self.rpc_url,
            "SIC_ESCROW_ADDRESS": self.escrow_address,
            "SIC_USDC_ADDRESS": self.usdc_address,
            "SIC_MAINNET": "true" if self.mainnet else "false",
            "SIC_MCP_ALLOW_WRITES": "true" if self.allow_writes else "false",
            "SIC_MCP_MAX_TASK_USDC": self.max_task_usdc,
        }
        if self.allow_writes and self.private_key:
            env["SIC_PRIVATE_KEY"] = self.private_key
        # npx needs the user's proxy / CA settings to fetch sic-escrow-mcp
        # on proxied networks (without them it can hang before the server
        # starts). Only this fixed allowlist is inherited, and only when
        # already present in the agent process environment.
        for name in _PASSTHROUGH_ENV:
            if name in os.environ and name not in env:
                env[name] = os.environ[name]
        return env
