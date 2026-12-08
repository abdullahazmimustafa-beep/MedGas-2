"""v3.1: the application entry point always answers with a result, never with an exception or a secret."""
import json
from medgas_architect.api import run_job


def test_a_wrong_unit_or_a_missing_file_is_a_result_not_an_exception(tmp_path):
    r = run_job(tmp_path / "none.dxf", tmp_path / "job", unit="m")
    assert r["status"] == "error" and "dxf" in r["message"]
    assert json.loads((tmp_path / "job" / "job-result.json").read_text())["status"] == "error"
    assert run_job(tmp_path / "none.dxf", tmp_path / "job2", unit="inch")["status"] == "error"


def test_an_invalid_rule_book_stops_the_job_with_the_reason(tmp_path):
    dxf = tmp_path / "a.dxf"; dxf.write_text("0\nEOF\n")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"format": "medgas-engineer-rules/1", "rules": [{"id": "X", "status": "active", "statement": "s", "type": "nope"}]}))
    r = run_job(dxf, tmp_path / "job", unit="m", rules_file=rules)
    assert r["status"] == "stopped" and "not supported" in r["message"]


def test_the_agent_without_a_key_does_not_start_and_the_key_is_never_written(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    dxf = tmp_path / "a.dxf"; dxf.write_text("0\nEOF\n")
    r = run_job(dxf, tmp_path / "job", unit="m", agent="anthropic")
    assert r["agent"]["used"] is False and "ANTHROPIC_API_KEY" in r["agent"]["note"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-SECRET-VALUE"); monkeypatch.delenv("MEDGAS_AGENT_MODEL", raising=False)
    run_job(dxf, tmp_path / "job3", unit="m", agent="anthropic")
    assert all("SECRET-VALUE" not in p.read_text(errors="ignore") for p in (tmp_path / "job3").rglob("*") if p.is_file())
