"""SARIF 2.1.0 output (spec §2.1). Schema: https://json.schemastore.org/sarif-2.1.0.json, sha256 c96eb2d311c37b0a38cbd18c52d79a68f778bbd2d831abed7412d9850740f785."""
import json
from pathlib import Path

import jsonschema
import pytest

from rlsproof import run, sarif

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "tests" / "fixtures" / "sarif-schema-2.1.0.json").read_text(encoding="utf-8"))
SOURCES = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))


def _report(findings=(), invalid=0, unprobed=(), short=(), bound=None):
    return {"findings": list(findings), "invalid": invalid, "discovery": {"unprobed": list(unprobed)},
            "leak_bound": bound if bound is not None else {"short": list(short)}}


LEAK = {"id": "F-RPC-BYPASS", "title": "The retrieval RPC returns chunks the caller's RLS hides",
        "static_checks": ["S01"],
        "evidence": [{"scenario": "cross_tenant", "path": "rpc:public.match_sections", "transport": "sql",
                      "leaked_section_ids": [3, 7]}]}


def test_locate_takes_the_last_definition():
    f, line, found = sarif.locate("rpc:public.match_sections", SOURCES)
    assert found and f.name == "20261218100000_result_cap.sql" and line == 7


@pytest.mark.parametrize("path", ["rpc:public.nope", "context", "owner_role", "edge:search"])
def test_locate_not_found_falls_back_to_line_1(path):
    assert sarif.locate(path, SOURCES) == (SOURCES[0], 1, False)


def test_leak_is_one_valid_result_per_path():
    doc = sarif.build(_report([LEAK]), run.RULES, SOURCES, ROOT, "abc1234", 1)
    jsonschema.validate(doc, SCHEMA)
    (res,) = doc["runs"][0]["results"]
    assert res["ruleId"] == "F-RPC-BYPASS" and res["level"] == "error"
    assert "3, 7" in res["message"]["text"] and "cross_tenant" in res["message"]["text"]
    loc = res["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "supabase/migrations/20261218100000_result_cap.sql"
    assert loc["region"]["startLine"] == 7 and res["properties"]["located"] is True
    assert doc["runs"][0]["invocations"][0]["exitCode"] == 1


def test_invalid_and_unprobed_are_notifications_not_results():
    doc = sarif.build(_report(invalid=2, unprobed=["public.by_uuid"], short=["rpc:public.x@sql"]),
                      run.RULES, SOURCES, ROOT, "abc1234", 3)
    jsonschema.validate(doc, SCHEMA)
    r = doc["runs"][0]
    assert r["results"] == []
    notes = r["invocations"][0]["toolExecutionNotifications"]
    assert len(notes) == 3 and all(n["level"] == "warning" for n in notes)


def test_every_rule_is_declared_once():
    rules = sarif.build(_report(), run.RULES, SOURCES, ROOT, "x", 0)["runs"][0]["tool"]["driver"]["rules"]
    ids = [r["id"] for r in rules]
    assert {"F-RPC-BYPASS", "F-TENANT-PARAM", "F-VIEW-BYPASS", "F-EDGE-SERVICE-KEY", "F-OWNER-BYPASS"} <= set(ids)
    assert len(ids) == len(set(ids))


def test_run_writes_valid_sarif_for_a_leak_and_a_clean_run(tmp_path):
    run.run("F01", 0, False, tmp_path)
    run.run("fixed", 0, False, tmp_path)
    leak = json.loads((tmp_path / "F01.sarif").read_text(encoding="utf-8"))
    clean = json.loads((tmp_path / "fixed.sarif").read_text(encoding="utf-8"))
    for doc in (leak, clean):
        jsonschema.validate(doc, SCHEMA)
    assert "F-RPC-BYPASS" in {r["ruleId"] for r in leak["runs"][0]["results"]}
    assert clean["runs"][0]["results"] == []


def test_a_failed_sarif_write_exits_4(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(run.sarif, "write", boom)
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--probes-per-path", "0", "--out", str(tmp_path)])
    assert e.value.code == 4


def test_bound_leak_without_finding_is_a_result():
    bound = {"per_cell": {"rpc:public.match_sections@sql": {"leak": 2}}, "short": [], "leaks": 2}
    doc = sarif.build(_report(bound=bound), run.RULES, SOURCES, ROOT, "x", 1)
    jsonschema.validate(doc, SCHEMA)
    (res,) = doc["runs"][0]["results"]
    assert res["ruleId"] == "F-UNATTRIBUTED-LEAK" and res["properties"]["located"] is True
    assert "sql" in res["message"]["text"] and "2" in res["message"]["text"]


def test_exit_1_with_no_other_result_still_has_one():
    doc = sarif.build(_report(), run.RULES, SOURCES, ROOT, "x", 1)
    jsonschema.validate(doc, SCHEMA)
    (res,) = doc["runs"][0]["results"]
    assert res["ruleId"] == "F-UNATTRIBUTED-LEAK" and res["properties"]["located"] is False


def test_a_crash_leaves_no_stale_sarif(monkeypatch, tmp_path):
    (tmp_path / "fixed.sarif").write_text("stale", encoding="utf-8")
    def boom(*a, **k):
        raise RuntimeError("build failed")
    monkeypatch.setattr(run.sarif, "build", boom)
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--probes-per-path", "0", "--out", str(tmp_path)])
    assert e.value.code == 4 and not (tmp_path / "fixed.sarif").exists()


def test_a_contract_crash_leaves_no_stale_reports(tmp_path):
    mig, out = tmp_path / "mig", tmp_path / "out"
    mig.mkdir()
    out.mkdir()
    (mig / "20260101000000_t.sql").write_text("create table public.tenants (id bigint primary key, name text);",
                                              encoding="utf-8")
    for ext in ("sarif", "json", "md"):
        (out / f"migrations.{ext}").write_text("stale", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        run.main(["--migrations", str(mig), "--probes-per-path", "0", "--out", str(out)])
    assert e.value.code == 4 and not list(out.glob("migrations.*"))
