import pytest

from sic_haystack import SicConfig, SicSafetyError, parse_usdc_to_base_units

KEY = "0x" + "11" * 32
LOCAL = dict(
    rpc_url="http://127.0.0.1:18545",
    escrow_address="0x" + "22" * 20,
    usdc_address="0x" + "33" * 20,
)


def test_amount_parsing_integer_base_units():
    assert parse_usdc_to_base_units("5") == 5_000_000
    assert parse_usdc_to_base_units("0.5") == 500_000
    assert parse_usdc_to_base_units("24.875") == 24_875_000
    assert parse_usdc_to_base_units("0.000001") == 1


@pytest.mark.parametrize("bad", ["0", "-1", "1.0000001", "abc", "", "NaN", "inf"])
def test_amount_parsing_rejects_bad_values(bad):
    with pytest.raises(SicSafetyError):
        parse_usdc_to_base_units(bad)


def test_amount_parsing_rejects_floats():
    with pytest.raises(SicSafetyError):
        parse_usdc_to_base_units(5.0)  # type: ignore[arg-type]


def test_readonly_by_default_and_key_not_in_env_or_repr():
    cfg = SicConfig(private_key=KEY)
    assert cfg.allow_writes is False
    assert cfg.mainnet is False
    assert cfg.role == "readonly"
    env = cfg.server_env()
    assert env["SIC_MCP_ALLOW_WRITES"] == "false"
    assert env["SIC_MAINNET"] == "false"
    assert "SIC_PRIVATE_KEY" not in env
    assert KEY not in repr(cfg)


def test_writes_require_key_and_then_key_only_in_server_env():
    with pytest.raises(SicSafetyError):
        SicConfig(allow_writes=True, **LOCAL)
    cfg = SicConfig(allow_writes=True, private_key=KEY, **LOCAL)
    assert cfg.server_env()["SIC_PRIVATE_KEY"] == KEY
    assert KEY not in repr(cfg)
    assert KEY not in str(cfg)


def test_mainnet_writes_refused_without_explicit_flag():
    # Default config points at Base mainnet escrow/RPC.
    with pytest.raises(SicSafetyError):
        SicConfig(allow_writes=True, private_key=KEY)
    cfg = SicConfig(allow_writes=True, mainnet=True, private_key=KEY)
    assert cfg.server_env()["SIC_MAINNET"] == "true"


def test_local_writes_do_not_need_mainnet_flag():
    cfg = SicConfig(allow_writes=True, private_key=KEY, **LOCAL)
    assert cfg.mainnet is False
    cfg.check_write()


def test_spend_cap_enforced_before_any_call():
    cfg = SicConfig(max_task_usdc="5")
    assert cfg.check_amount("5") == 5_000_000
    with pytest.raises(SicSafetyError):
        cfg.check_amount("5.000001")


def test_spend_cap_cannot_exceed_sic_100_usdc_cap():
    SicConfig(max_task_usdc="100")
    with pytest.raises(SicSafetyError):
        SicConfig(max_task_usdc="100.000001")


def test_write_gate_and_dry_run():
    cfg = SicConfig()
    with pytest.raises(SicSafetyError):
        cfg.check_write()
    cfg.check_write(dry_run=True)  # preview is allowed read-only


def test_bad_addresses_refused():
    with pytest.raises(SicSafetyError):
        SicConfig(escrow_address="not-an-address")
    with pytest.raises(SicSafetyError):
        SicConfig(usdc_address="0x1234")


def test_bad_role_refused():
    with pytest.raises(SicSafetyError):
        SicConfig(role="admin")


def test_base_mainnet_readonly_preset():
    cfg = SicConfig.base_mainnet_readonly()
    assert cfg.mainnet is True
    assert cfg.allow_writes is False
    assert cfg.role == "readonly"
    assert "SIC_PRIVATE_KEY" not in cfg.server_env()


def test_server_env_exact_keys_readonly(monkeypatch):
    for name in ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                 "http_proxy", "https_proxy", "all_proxy", "no_proxy",
                 "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE"]:
        monkeypatch.delenv(name, raising=False)
    env = SicConfig().server_env()
    assert set(env) == {
        "SIC_RPC_URL",
        "SIC_ESCROW_ADDRESS",
        "SIC_USDC_ADDRESS",
        "SIC_MAINNET",
        "SIC_MCP_ALLOW_WRITES",
        "SIC_MCP_MAX_TASK_USDC",
    }
    assert env["SIC_MCP_MAX_TASK_USDC"] == "5"


def test_from_env(monkeypatch):
    monkeypatch.setenv("SIC_RPC_URL", "http://127.0.0.1:18545")
    monkeypatch.setenv("SIC_ESCROW_ADDRESS", LOCAL["escrow_address"])
    monkeypatch.setenv("SIC_USDC_ADDRESS", LOCAL["usdc_address"])
    monkeypatch.setenv("SIC_MCP_ALLOW_WRITES", "true")
    monkeypatch.setenv("SIC_PRIVATE_KEY", KEY)
    monkeypatch.setenv("SIC_MCP_MAX_TASK_USDC", "2")
    monkeypatch.setenv("SIC_ROLE", "worker")
    cfg = SicConfig.from_env()
    assert cfg.rpc_url == "http://127.0.0.1:18545"
    assert cfg.allow_writes is True
    assert cfg.max_task_base_units == 2_000_000
    assert cfg.mainnet is False
    assert cfg.role == "worker"
    assert KEY not in repr(cfg)


def test_server_env_passes_through_proxy_and_ca_only(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "/tmp/ca.pem")
    monkeypatch.setenv("SOME_OTHER_SECRET", "nope")
    env = SicConfig().server_env()
    assert env["HTTPS_PROXY"] == "http://proxy.example:8080"
    assert env["NODE_EXTRA_CA_CERTS"] == "/tmp/ca.pem"
    assert "SOME_OTHER_SECRET" not in env
