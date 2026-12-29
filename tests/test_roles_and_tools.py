import subprocess
import sys

import pytest

from sic_haystack import (
    ROLES,
    SicConfig,
    SicSafetyError,
    allowed_tools_for_role,
    check_tool_allowed,
    make_agent,
    make_server_info,
    make_toolset,
)

KEY = "0x" + "11" * 32
LOCAL = dict(
    rpc_url="http://127.0.0.1:18545",
    escrow_address="0x" + "22" * 20,
    usdc_address="0x" + "33" * 20,
)
ALL = [
    "sic_config", "sic_quote", "sic_list_tasks", "sic_read_task",
    "sic_preview_resolve", "sic_post_task", "sic_assign_worker", "sic_claim",
    "sic_submit", "sic_accept", "sic_finalize", "sic_dispute", "sic_resolve",
    "sic_refund", "sic_cancel",
]


def test_all_role_covers_every_tool_exactly_once():
    assert sorted(allowed_tools_for_role("all")) == sorted(ALL)
    assert len(allowed_tools_for_role("all")) == 15


def test_readonly_role_has_no_write_tools():
    tools = allowed_tools_for_role("readonly")
    assert tools == [
        "sic_config", "sic_quote", "sic_list_tasks", "sic_read_task",
        "sic_preview_resolve",
    ]


def test_worker_never_gets_accept_or_post():
    tools = allowed_tools_for_role("worker")
    assert "sic_submit" in tools and "sic_claim" in tools
    for forbidden in [
        "sic_post_task", "sic_accept", "sic_assign_worker", "sic_finalize",
        "sic_refund", "sic_cancel", "sic_resolve",
    ]:
        assert forbidden not in tools


def test_poster_gets_post_and_accept_but_not_claim_submit_resolve():
    tools = allowed_tools_for_role("poster")
    assert "sic_post_task" in tools and "sic_accept" in tools
    for forbidden in ["sic_claim", "sic_submit", "sic_resolve"]:
        assert forbidden not in tools


def test_arbiter_only_resolve_write():
    tools = allowed_tools_for_role("arbiter")
    assert "sic_resolve" in tools
    for forbidden in ["sic_post_task", "sic_accept", "sic_submit", "sic_claim"]:
        assert forbidden not in tools


def test_unknown_role_rejected():
    with pytest.raises(ValueError):
        allowed_tools_for_role("admin")
    with pytest.raises(SicSafetyError):
        check_tool_allowed("worker", "sic_accept")
    check_tool_allowed("worker", "sic_submit")  # does not raise


def test_roles_are_fresh_lists():
    tools = allowed_tools_for_role("worker")
    tools.append("sic_accept")
    assert "sic_accept" not in allowed_tools_for_role("worker")
    assert set(ROLES) == {"readonly", "poster", "worker", "arbiter", "all"}


def test_import_does_not_require_haystack():
    # Lazy imports: importing the package (config/roles/client/tools
    # factories) must not import haystack / haystack_integrations.
    code = (
        "import sys; import sic_haystack; "
        "assert 'haystack' not in sys.modules, 'haystack imported eagerly'; "
        "assert 'haystack_integrations' not in sys.modules; "
        "print('lazy-ok')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    assert "lazy-ok" in result.stdout


def test_make_server_info_readonly_hides_key():
    info = make_server_info(SicConfig(private_key=KEY))
    assert info.command == "npx"
    assert info.args == ["-y", "sic-escrow-mcp@0.1.1"]
    assert info.env["SIC_MCP_ALLOW_WRITES"] == "false"
    assert info.env["SIC_MAINNET"] == "false"
    assert "SIC_PRIVATE_KEY" not in info.env


def test_make_server_info_includes_key_only_when_writes_enabled():
    cfg = SicConfig(allow_writes=True, private_key=KEY, role="poster", **LOCAL)
    info = make_server_info(cfg)
    assert info.env["SIC_PRIVATE_KEY"] == KEY
    assert info.env["SIC_MCP_ALLOW_WRITES"] == "true"
    assert info.env["SIC_MAINNET"] == "false"
    # NB: never repr()/print() the server info — plain env values show.


def test_make_server_info_custom_command():
    cfg = SicConfig(command=("node", "server.js"))
    info = make_server_info(cfg)
    assert info.command == "node"
    assert info.args == ["server.js"]


def test_make_toolset_filters_tool_names_by_role():
    fake_info = object()
    toolset = make_toolset(SicConfig(role="worker"), server_info=fake_info)
    assert toolset.server_info is fake_info
    assert toolset.tool_names == allowed_tools_for_role("worker")
    assert toolset.connection_timeout == 60
    assert "sic_submit" in toolset.tool_names
    assert "sic_accept" not in toolset.tool_names
    assert "sic_post_task" not in toolset.tool_names

    poster = make_toolset(
        SicConfig(role="worker"), role="poster", server_info=fake_info
    )
    assert "sic_accept" in poster.tool_names
    assert "sic_submit" not in poster.tool_names


def test_make_toolset_readonly_by_default():
    toolset = make_toolset(SicConfig(), server_info=object())
    assert toolset.tool_names == allowed_tools_for_role("readonly")


def test_make_toolset_builds_server_info_from_config(monkeypatch):
    import sic_haystack.tools as tools_module

    seen = {}

    def fake_make_server_info(config=None):
        seen["config"] = config
        return object()

    monkeypatch.setattr(tools_module, "make_server_info", fake_make_server_info)
    cfg = SicConfig(role="arbiter")
    toolset = make_toolset(cfg)
    assert seen["config"] is cfg
    assert toolset.tool_names == allowed_tools_for_role("arbiter")


class FakeChatGenerator:
    """Offline stand-in: Agent requires run(..., tools=...) support."""

    def run(self, messages, tools=None, **kwargs):
        return {"replies": []}

    async def run_async(self, messages, tools=None, **kwargs):
        return {"replies": []}


def test_make_agent_attaches_filtered_toolset_and_system_prompt():
    toolset = make_toolset(SicConfig(role="poster"), server_info=object())
    agent = make_agent(FakeChatGenerator(), toolset=toolset)
    assert agent.tools is toolset
    assert "sic_post_task" in agent.tools.tool_names
    assert "sic_accept" in agent.tools.tool_names
    assert "sic_submit" not in agent.tools.tool_names
    assert "dry-run" in agent.system_prompt
    assert "private key" in agent.system_prompt


def test_make_agent_builds_toolset_from_config_and_role(monkeypatch):
    import sic_haystack.tools as tools_module

    fake_toolset = object()
    seen = {}

    def fake_make_toolset(config=None, role=None, **kwargs):
        seen["config"] = config
        seen["role"] = role
        return fake_toolset

    class FakeAgent:
        def __init__(self, chat_generator=None, tools=None, system_prompt=None, **kw):
            seen["chat_generator"] = chat_generator
            seen["tools"] = tools
            seen["system_prompt"] = system_prompt
            seen["extra"] = kw

    monkeypatch.setattr(tools_module, "make_toolset", fake_make_toolset)
    monkeypatch.setitem(
        sys.modules, "haystack.components.agents",
        type(sys)("haystack.components.agents"),
    )
    sys.modules["haystack.components.agents"].Agent = FakeAgent

    gen = FakeChatGenerator()
    cfg = SicConfig(role="worker")
    make_agent(gen, cfg, role="worker", max_agent_steps=7)
    assert seen["config"] is cfg and seen["role"] == "worker"
    assert seen["chat_generator"] is gen
    assert seen["tools"] is fake_toolset
    assert "dry-run" in seen["system_prompt"]
    assert seen["extra"] == {"max_agent_steps": 7}
