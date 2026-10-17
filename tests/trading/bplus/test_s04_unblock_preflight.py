"""Synthetic local-only tests for Work preflight. No broker/network calls."""
from pathlib import Path

from scripts.s04_unblock_preflight import inspect


def test_absent_inputs_no_network_no_automatic_approval(tmp_path):
    r = inspect(env_file=tmp_path / "missing")
    assert r["network_requests"] == 0 and r["orders"] == 0
    assert r["ls_demo_marketdata"]["state"] == "MISSING_LOCAL_DEMO_KEYS"
    assert r["existing_ls_archive"]["input_sha256"] is None
    assert r["gold_news_export"]["verified_content"] is False
    assert r["programgarden_host"]["G_INT3"] == "BLOCKED"
    assert r["next_stage_sequence"] == ["S0", "S1", "S3", "S4"]
    assert not r["execution_permitted"]


def test_named_demo_env_and_authorized_files_never_log_values(tmp_path, monkeypatch):
    for name in ("LS_DEMO_APP_KEY", "LS_DEMO_APP_SECRET"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text("LS_DEMO_APP_KEY=SYNTHETIC_PRIVATE_A\\nLS_DEMO_APP_SECRET=SYNTHETIC_PRIVATE_B\\n"
                   "LS_APP_KEY=REAL_KEY_NEVER_USED\\n")
    gold = tmp_path / "authorized-news.jsonl"
    gold.write_text('{"news":"Synthetic headline"}\\n')
    raw = tmp_path / "ls-research.sqlite3"
    raw.write_bytes(b"SYNTHETIC_TEST_DB")
    volume = tmp_path / "wsl-target"
    volume.mkdir()
    r = inspect(env_file=env, gold_export=gold, ls_archive=raw, trusted_volume=volume)
    assert r["ls_demo_marketdata"]["state"] == "LOCAL_DEMO_KEYS_PRESENT_NOT_PROBED"
    assert r["existing_ls_archive"]["input_sha256"] is not None
    assert r["gold_news_export"]["state"] == "LOCAL_FILE_AVAILABLE_UNVERIFIED_CONTENT"
    assert not r["gold_news_export"]["verified_content"]
    assert not r["programgarden_host"]["twenty_four_hour_soak_verified"]
    assert r["programgarden_host"]["G_INT3"] == "BLOCKED"
    import json
    dumped = json.dumps(r)
    assert "PRIVATE_A" not in dumped and "PRIVATE_B" not in dumped
    assert "Synthetic headline" not in dumped and "REAL_KEY" not in dumped
    assert str(tmp_path) not in dumped


def test_symlink_is_never_treated_as_authorized_file(tmp_path):
    data = tmp_path / "secret"
    data.write_text("private")
    link = tmp_path / "link"
    link.symlink_to(data)
    r = inspect(env_file=tmp_path / "missing", gold_export=link,
                ls_archive=link, trusted_volume=link)
    assert r["gold_news_export"]["input_sha256"] is None
    assert r["existing_ls_archive"]["input_sha256"] is None
    assert r["programgarden_host"]["state"] == "TARGET_PATH_NOT_ACCESSIBLE"
