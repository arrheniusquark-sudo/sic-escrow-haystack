"""Two-agent SIC demo through the Haystack integration's MCP client.

Poster agent posts a 5 USDC task assigned to the worker agent, the worker
submits a result, the poster accepts, and the worker is paid 4.975 USDC
(5 minus the 0.50% protocol fee). Every step goes through the published
``sic-escrow-mcp`` server (``npx -y sic-escrow-mcp@0.1.1``) — the same sic_* tools
a Haystack agent receives from ``make_toolset()`` / ``make_agent()``.

Run it with ./demo.sh, which starts local Anvil, deploys MockUSDC +
SICEscrow with sic-escrow's DeployLocal flow, and sets the environment.
Keys are the public Anvil development keys, used only against local Anvil
(chain 31337); they are never printed. No real funds move.
"""

from __future__ import annotations

import asyncio
import json
import os
import urllib.request

from sic_haystack import SicConfig, SicMcpClient, make_toolset

AMOUNT_USDC = "5"
EXPECTED_WORKER_NET = 4_975_000  # base units
EXPECTED_FEE = 25_000


def balance_of(rpc_url: str, token: str, address: str) -> int:
    data = "0x70a08231" + address[2:].lower().rjust(64, "0")
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "eth_call",
         "params": [{"to": token, "data": data}, "latest"]}
    ).encode()
    req = urllib.request.Request(rpc_url, data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return int(json.load(resp)["result"], 16)


def chain_id(rpc_url: str) -> int:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_chainId",
                          "params": []}).encode()
    req = urllib.request.Request(rpc_url, data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return int(json.load(resp)["result"], 16)


async def main() -> None:
    rpc_url = os.environ["SIC_RPC_URL"]
    escrow = os.environ["SIC_ESCROW_ADDRESS"]
    usdc = os.environ["SIC_USDC_ADDRESS"]
    worker_address = os.environ["SIC_WORKER_ADDRESS"]
    treasury = os.environ.get("SIC_TREASURY_ADDRESS",
                              "0x70997970C51812dc3A010C7d01b50e0d17dc79C8")

    cid = chain_id(rpc_url)
    if cid not in (31337, 1337):
        raise SystemExit(f"demo refuses non-local chain id {cid}; local Anvil only")

    poster_cfg = SicConfig(
        rpc_url=rpc_url, escrow_address=escrow, usdc_address=usdc,
        allow_writes=True, role="poster",
        private_key=os.environ["SIC_POSTER_PRIVATE_KEY"],
    )
    worker_cfg = SicConfig(
        rpc_url=rpc_url, escrow_address=escrow, usdc_address=usdc,
        allow_writes=True, role="worker",
        private_key=os.environ["SIC_WORKER_PRIVATE_KEY"],
    )

    # Prove the Haystack wiring itself (StdioServerInfo + MCPToolset with
    # role-filtered tool_names) live against the same local server: warm_up
    # connects to sic-escrow-mcp and loads the tools; the worker agent must
    # be offered sic_submit but never sic_accept / sic_post_task.
    toolset = make_toolset(worker_cfg)
    try:
        toolset.warm_up()
        worker_tools = [t.name for t in toolset.tools]
    finally:
        toolset.close()
    print(f"Haystack worker tools: {', '.join(sorted(worker_tools))}")
    assert "sic_submit" in worker_tools
    assert "sic_accept" not in worker_tools and "sic_post_task" not in worker_tools

    before = {name: balance_of(rpc_url, usdc, addr) for name, addr in
              [("worker", worker_address), ("treasury", treasury), ("escrow", escrow)]}

    async with SicMcpClient(poster_cfg) as poster, SicMcpClient(worker_cfg) as worker:
        tools = await poster.list_tool_names()
        assert "sic_post_task" in tools and "sic_accept" in tools, tools
        print(f"MCP tools from sic-escrow-mcp: {', '.join(sorted(tools))}")

        quote = await poster.quote(AMOUNT_USDC)
        print(f"quote: amount={quote['amountUsdc']} fee={quote['feeUsdc']} "
              f"workerNet={quote['workerNetUsdc']} USDC")
        assert int(quote["workerNet"]) == EXPECTED_WORKER_NET
        assert int(quote["fee"]) == EXPECTED_FEE

        posted = await poster.post_task(
            AMOUNT_USDC,
            "Haystack demo task: return the word 'settled'.",
            worker=worker_address,
        )
        assert posted["dryRun"] is False, posted
        task_id = posted["taskId"]
        print(f"poster postAndAssign -> task {task_id}, tx {posted['tx']}")

        task = await worker.read_task(task_id)
        print(f"task {task_id} status: {task['statusName']}")
        assert task["statusName"] == "Assigned"

        submitted = await worker.submit(task_id, "settled")
        assert submitted["dryRun"] is False, submitted
        print(f"worker submit -> tx {submitted['tx']}, status {submitted['status']}")

        accepted = await poster.accept(task_id)
        assert accepted["dryRun"] is False, accepted
        print(f"poster accept -> tx {accepted['tx']}, status {accepted['status']}")
        assert accepted["status"] == "Accepted"

    after = {name: balance_of(rpc_url, usdc, addr) for name, addr in
             [("worker", worker_address), ("treasury", treasury), ("escrow", escrow)]}
    deltas = {name: after[name] - before[name] for name in before}
    print(f"balance deltas (base units): {deltas}")
    assert deltas["worker"] == EXPECTED_WORKER_NET, deltas
    assert deltas["treasury"] == EXPECTED_FEE, deltas
    assert deltas["escrow"] == 0, deltas
    print("PASS: worker paid 4.975 USDC, fee 0.025 USDC, escrow empty. Demo complete.")


if __name__ == "__main__":
    asyncio.run(main())
