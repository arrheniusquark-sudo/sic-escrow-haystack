# sic-escrow-haystack

Haystack `Agent` integration for [SIC](https://github.com/siccfo/sic-escrow) via the published `sic-escrow-mcp` server (`npx -y sic-escrow-mcp`), built for Bounty P1: [siccfo/sic-escrow#111](https://github.com/siccfo/sic-escrow/issues/111).

Proposal: https://github.com/siccfo/sic-escrow/issues/111#issuecomment-7917646523

## What it does

- `make_agent(chat_generator, config, role=...)`, `make_toolset(config, role=...)` and `make_server_info(config)` wire Haystack's official MCP support (`mcp-haystack`: `MCPToolset(server_info=StdioServerInfo(command="npx", args=["-y", "sic-escrow-mcp"], env=...), tool_names=[...])`) into a Haystack `Agent`, so a Haystack agent gets the `sic_*` tools (quote, list/read tasks, post/assign, claim, submit, accept, finalize, refund, cancel, dispute, resolve) and can hire and pay another agent through SIC.
- SIC is called only through `sic-escrow-mcp`; no contract code is copied and `src/SICEscrow.sol` is not changed. Verified against haystack-ai 3.6.0 / mcp-haystack 3.1.0 (Python >= 3.11).
- **Role-based least-privilege tool filtering** via `tool_names`: `readonly` (default), `poster`, `worker`, `arbiter`, `all`. A worker agent is never offered `sic_post_task` or `sic_accept`, so it cannot pay itself; only an arbiter gets `sic_resolve`.

## Safety gates

Checked before any MCP call:

- Read-only / dry-run by default.
- Base mainnet writes refused without explicit `mainnet=True` / `SIC_MAINNET=true`.
- Per-task spend cap (default 5 USDC, never above SIC's 100 USDC cap), in integer base units.
- Private key is never printed or logged, and is passed to the MCP subprocess only when writes are enabled.

SIC is unaudited and capped; treat this integration as dry-run-first and test on a local chain before enabling any writes.

## Demo

One command, zero real funds:

```bash
./demo.sh
```

The demo starts a local Anvil chain with MockUSDC/SICEscrow, proves the Haystack wiring (`toolset.warm_up()`; worker role: `sic_submit` offered, `sic_accept`/`sic_post_task` not offered), then runs a deterministic two-agent loop through the same `sic_*` tools: the poster posts a 5 USDC task assigned to the worker, the worker submits, the poster accepts. It asserts exact deltas (worker +4.975 USDC, fee +0.025 USDC, escrow back to zero). Already run locally: PASS.

## Tests

44 unit tests passing locally (44/44), covering the safety gates and role filtering.

## Status

Early work is built and tested locally (44/44 tests pass, local Anvil demo PASS). This public repository is being populated with the implementation files (`demo.py`, `demo.sh`, `pyproject.toml`, `LICENSE`, `.gitignore`); if any of those files are not yet visible here, they are still being published and this README should not be read as claiming they are present.

## License

MIT (see `LICENSE` once published in this repository).
