"""Tests for Task 1: config defaults, bridge token persistence, contacts CRUD, and CLI."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from twixi import __main__ as cli
from twixi import config as twixi_config
from twixi.memory.store import MemoryStore


def test_default_config_email_and_bridge_keys() -> None:
    cfg = twixi_config.DEFAULT_CONFIG
    assert cfg["email_require_approval"] is False
    assert cfg["email_default_provider"] == "smtp"
    assert cfg["bridge_enabled"] is True
    assert cfg["bridge_port"] == 17499
    assert cfg["bridge_stale_s"] == 60
    assert cfg["memoryos_stm_size"] == 7
    assert cfg["memoryos_mtm_max_segments"] == 200
    assert cfg["memoryos_lpm_capacity"] == 100
    assert cfg["memoryos_heat_threshold"] == 5.0
    assert cfg["memoryos_theta"] == 0.6
    assert cfg["memoryos_mu"] == 1e7


def test_ensure_bridge_token_persists_secret(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = dict(twixi_config.DEFAULT_CONFIG)
    cfg["bridge_token"] = ""
    token1 = twixi_config.ensure_bridge_token(cfg, path=cfg_path)
    assert isinstance(token1, str) and len(token1) >= 24
    if os.name != "nt":
        mode = stat.S_IMODE(cfg_path.stat().st_mode)
        assert mode == 0o600

    loaded = twixi_config.load_config(path=cfg_path)
    token2 = twixi_config.ensure_bridge_token(loaded, path=cfg_path)
    assert token2 == token1


def test_contacts_crud_and_alias_lookup(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        cid = store.upsert_contact(
            "Aditya Sharma",
            email="aditya@example.com",
            phone="+91-9999999999",
            aliases=["Adi"],
            notes="College friend",
        )
        assert cid > 0

        by_name = store.find_contacts("aditya")
        assert len(by_name) == 1
        assert by_name[0]["email"] == "aditya@example.com"
        assert "Adi" in by_name[0]["aliases"]

        by_alias = store.find_contacts("Adi")
        assert len(by_alias) == 1
        assert by_alias[0]["name"] == "Aditya Sharma"

        # Upsert updates existing contact case-insensitively
        cid2 = store.upsert_contact("aditya sharma", email="aditya.new@example.com")
        assert cid2 == cid
        assert store.find_contacts("aditya")[0]["email"] == "aditya.new@example.com"

        all_rows = store.list_contacts()
        assert len(all_rows) == 1

        assert store.delete_contact("Aditya Sharma") is True
        assert store.delete_contact("Aditya Sharma") is False
        assert store.list_contacts() == []
    finally:
        store.close()


def test_find_contacts_returns_all_ambiguous_matches(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        store.upsert_contact("Aditya Sharma", email="aditya.sharma@example.com")
        store.upsert_contact("Aditya Rao", email="aditya.rao@example.com")
        matches = store.find_contacts("Aditya")
        assert len(matches) == 2
        assert {m["email"] for m in matches} == {
            "aditya.sharma@example.com",
            "aditya.rao@example.com",
        }
    finally:
        store.close()


def test_cli_bridge_token_and_contact_add_list(tmp_path: Path, monkeypatch, capsys) -> None:
    cfg_path = tmp_path / "config.json"
    db_path = tmp_path / "memory.db"
    twixi_config.save_config(
        {**twixi_config.DEFAULT_CONFIG, "memory_db_path": str(db_path)},
        path=cfg_path,
    )
    monkeypatch.setattr(cli, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(twixi_config, "CONFIG_PATH", cfg_path)

    rc = cli.main(["bridge-token"])
    assert rc == 0
    token_out = capsys.readouterr().out.strip()
    assert len(token_out) >= 24

    rc = cli.main(["contact", "add", "Aditya", "--email", "aditya@gmail.com", "--alias", "Adi"])
    assert rc == 0

    rc = cli.main(["contact", "list"])
    assert rc == 0
    listed = capsys.readouterr().out
    assert "Aditya" in listed
    assert "aditya@gmail.com" in listed
