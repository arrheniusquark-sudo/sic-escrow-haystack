import json
from types import SimpleNamespace

import pytest

from sic_haystack import SicConfig, SicMcpClient, SicSafetyError, parse_tool_result

WORKER = "0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65"
KEY = "0x" + "11" * 32
LOCAL = dict(
    rpc_url="http://127.0.0.1:18545",
    escrow_address="0x" + "22" * 20,
    usdc_address="0x" + "33" * 20,
)


def fake_result(payload, is_error=False):
    return SimpleNamespace(
        isError=is_error,
        content=[SimpleNamespace(text=json.dumps(payload))],
    )


class FakeSession:
    def __init__(self):
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return fake_result({"tool": name, "arguments": arguments})


def client_with_session(cfg):
    client = SicMcpClient(cfg)
    client._session = FakeSession()
    return client


def test_parse_tool_result():
    assert parse_tool_result(fake_result({"dryRun": True})) == {"dryRun": True}
    with pytest.raises(RuntimeError):
        parse_tool_result(fake_result({"error": "nope"}, is_error=True))


async def test_client_gates_writes_and_cap_before_calling():
    client = client_with_session(SicConfig(role="poster"))

    quote = await client.quote("5")
    assert quote["arguments"] == {"amountUsdc": "5"}

    with pytest.raises(SicSafetyError):
        await client.quote("6")  # above the 5 USDC cap
    with pytest.raises(SicSafetyError):
        await client.post_task("1", "do a thing", worker=WORKER)  # writes disabled

    preview = await client.post_task("1", "do a thing", worker=WORKER, dry_run=True)
    assert preview["arguments"]["worker"] == WORKER
    assert [name for name, _ in client._session.calls] == ["sic_quote", "sic_post_task"]


async def test_worker_client_cannot_accept_or_post_even_with_writes():
    cfg = SicConfig(allow_writes=True, private_key=KEY, role="worker", **LOCAL)
    client = client_with_session(cfg)
    with pytest.raises(SicSafetyError):
        await client.accept(1)
    with pytest.raises(SicSafetyError):
        await client.post_task("1", "spec", worker=WORKER)
    submitted = await client.submit(1, "settled")
    assert submitted["tool"] == "sic_submit"
    assert [name for name, _ in client._session.calls] == ["sic_submit"]


async def test_readonly_client_cannot_submit():
    client = client_with_session(SicConfig())
    with pytest.raises(SicSafetyError):
        await client.submit(1, "x", dry_run=True)
    assert client._session.calls == []


async def test_arbiter_resolve_argument_shape():
    cfg = SicConfig(allow_writes=True, private_key=KEY, role="arbiter", **LOCAL)
    client = client_with_session(cfg)
    preview = await client.preview_resolve(1, 5000)
    assert preview["arguments"] == {"taskId": "1", "workerBps": "5000"}
    resolved = await client.resolve(1, 5000)
    assert resolved["arguments"] == {"taskId": "1", "workerShareBps": 5000}
    with pytest.raises(ValueError):
        await client.resolve(1, 10_001)


async def test_client_rejects_bad_worker_address():
    client = client_with_session(SicConfig(role="poster"))
    with pytest.raises(SicSafetyError):
        await client.post_task("1", "spec", worker="0x123", dry_run=True)
    assert client._session.calls == []
