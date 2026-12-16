import json
from collections.abc import Callable

import pytest

from baselines import grid, run_rlsgrid, run_splinter, run_supashield
from baselines.common import Finding, ToolResult
from leakyrag import manifest as M
from rlsproof.results import ROOT

MAP = {"objects": ["public.documents"], "splinter": ["definer_*"]}


def f(check: str, obj: str = "public.documents") -> Finding:
    return Finding("splinter", check, obj, "WARN", {})


def ok(*findings: Finding) -> ToolResult:
    return ToolResult("splinter", "ok", list(findings))


def test_new_mapped_finding_is_caught() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("definer_x")), ok()) == "caught"


def test_finding_already_on_the_baseline_is_nothing() -> None:
    assert grid.cell("F01", MAP, ok(f("definer_x")), ok(f("definer_x")), ok()) == "none"


def test_finding_that_also_fires_on_the_twin_is_wrong_reason() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("definer_x")), ok(f("definer_x"))) == "wrong-reason"


def test_unmapped_finding_on_a_flaw_object_is_wrong_reason() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("other")), ok()) == "wrong-reason"


def test_finding_elsewhere_is_none() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("definer_x", "public.tenants")), ok()) == "none"


def test_an_error_in_any_run_is_never_none() -> None:
    bad = ToolResult("splinter", "error", error="boom")
    for runs in ((bad, ok(), ok()), (ok(), bad, ok()), (ok(), ok(), bad)):
        assert grid.cell("F01", MAP, *runs) == "error"


def test_inapplicable_is_its_own_value() -> None:
    skipped = ToolResult("splinter", "inapplicable")
    assert grid.cell("F01", MAP, ok(), skipped, ok()) == "inapplicable"


def test_two_form_flaw_needs_both_forms() -> None:
    cells = {("F07", "F07", "splinter"): "caught", ("F07", "F07-tenant", "splinter"): "none",
             ("F01", "F01", "splinter"): "caught", ("F01", "F01", "rlsgrid"): "none"}
    assert grid.missed(cells) == (["F07"], False)


def test_any_error_blocks_the_call() -> None:
    assert grid.missed({("F01", "F01", "splinter"): "caught", ("F01", "F01", "rlsgrid"): "error"}) == ([], True)


def test_inapplicable_in_any_run_is_inapplicable_not_caught() -> None:
    skipped = ToolResult("splinter", "inapplicable")
    hit = ok(f("definer_x"))
    for runs in ((skipped, hit, ok()), (ok(), skipped, ok()), (ok(), hit, skipped)):
        assert grid.cell("F01", MAP, *runs) == "inapplicable"
    # baseline/twin inapplicable must not turn an untested run into a clean comparison
    assert grid.cell("F01", MAP, skipped, ok(f("definer_x")), ok()) == "inapplicable"


def test_error_beats_inapplicable() -> None:
    bad = ToolResult("splinter", "error", error="boom")
    skipped = ToolResult("splinter", "inapplicable")
    assert grid.cell("F01", MAP, skipped, bad, ok()) == "error"
    assert grid.cell("F01", MAP, ok(), skipped, bad) == "error"


def test_splinter_rows_become_findings() -> None:
    rows = [{"name": "security_definer_view", "level": "ERROR",
             "metadata": {"schema": "public", "name": "section_catalog"}}]
    assert run_splinter.normalize(rows)[0].key == ("splinter", "security_definer_view", "public.section_catalog")


def rlsgrid_json(**over: object) -> str:
    return json.dumps({"ok": True, "iterations": 200, "skipped": 0, "no_probes": False, "breaches": []} | over)


def test_rlsgrid_breach_is_a_finding() -> None:
    breach = {"actor_role": "anon", "schema": "public", "table": "documents", "operation": "SELECT"}
    result = run_rlsgrid.parse(1, rlsgrid_json(breaches=[breach]))
    assert result.findings[0].key == ("rlsgrid", "breach:SELECT:anon", "public.documents")


@pytest.mark.parametrize("over", [{"skipped": 200}, {"iterations": 0, "no_probes": True}])
def test_rlsgrid_that_probed_nothing_is_inapplicable(over: dict[str, object]) -> None:
    assert run_rlsgrid.parse(0, rlsgrid_json(**over)).status == "inapplicable"


@pytest.mark.parametrize("code,out", [
    (1, "Traceback"), (4, "Cannot connect"), (2, '{"ok": false}'), (0, ""),
    (1, rlsgrid_json()), (0, rlsgrid_json(ok=False)), (4, rlsgrid_json()), (0, rlsgrid_json(skipped=300)),
    (1, rlsgrid_json(breaches=[{"schema": "public"}])),
    (0, rlsgrid_json(iterations="5")), (0, rlsgrid_json(skipped=None)), (0, rlsgrid_json(skip_reasons=["x"]))])
def test_rlsgrid_failure_is_error(code: int, out: str) -> None:
    assert run_rlsgrid.parse(code, out).status == "error"


AUDIT = """Security Audit Results:
  Found 1 issue(s)

CRITICAL: Tables with RLS DISABLED
  Table: public.documents
  Issue: x
"""


def test_supashield_audit_lint_and_test() -> None:
    assert run_supashield.parse_audit(AUDIT)[0].key == ("supashield", "audit:tables-with-rls-disabled", "public.documents")
    assert run_supashield.parse_audit("Security Audit Results:\n  No security issues found\n") == []
    lint = json.dumps({"issues": [{"check_id": "ALWAYS_TRUE_USING", "policy": "public.documents.p", "severity": "CRITICAL"}]})
    assert run_supashield.parse_lint(lint)[0].key == ("supashield", "lint:ALWAYS_TRUE_USING", "public.documents")
    report = {"summary": {"total": 3, "skipped": 1}, "issues": [
        {"table": "public.documents", "scenario": "revoked", "operation": "SELECT", "expected": "DENY",
         "actual": "ALLOW", "severity": "CRITICAL"}]}
    findings, probed, skipped, _ = run_supashield.parse_test(json.dumps(report))
    assert (findings[0].check_id, probed, skipped) == ("leak:revoked:SELECT", 2, 1)


def test_supashield_errored_probe_means_test_part_not_tested() -> None:
    report = {"summary": {"total": 80, "passed": 16, "skipped": 60, "errors": 4},
              "skipped": [{"table": "public.tenants", "operation": "SELECT", "reason": "SEED_FAILED"}],
              "issues": [{"table": "public.tenants", "scenario": "anon", "operation": "INSERT", "expected": "DENY",
                          "actual": "ERROR", "severity": "HIGH"},
                         {"table": "public.documents", "scenario": "A", "operation": "SELECT", "expected": "DENY",
                          "actual": "ALLOW", "severity": "HIGH"}]}
    findings, probed, skipped, reasons = run_supashield.parse_test(json.dumps(report))
    assert (findings, probed, skipped) == ([], 0, 80)
    assert reasons[0] == {"part": "test", "status": "inapplicable", "reason": "probe errored", "total": 80,
                          "skipped": 60, "errored": 4, "passed": 16}
    assert reasons[1]["reason"] == "SEED_FAILED"


@pytest.mark.parametrize("parser,out", [
    (run_supashield.parse_audit, "boom"), (run_supashield.parse_lint, '{"error": "x"}'),
    (run_supashield.parse_test, '{"error": "x"}')])
def test_supashield_unreadable_output_raises(parser: Callable[[str], object], out: str) -> None:
    with pytest.raises(ValueError):
        parser(out)


def test_mapping_covers_exactly_the_database_flaws() -> None:
    mapping = json.loads((ROOT / "baselines" / "mapping.json").read_text(encoding="utf-8"))
    assert set(mapping) == {f["id"] for f in M.flaws() if f["layer"] == "db"}
    assert len(mapping) == 13 and all(m["objects"] for m in mapping.values())


def test_untested_counts_only_mapped_tools() -> None:
    mapping = {"F01": {"splinter": ["a"]}, "F02": {"rlsgrid": ["b"]}, "F03": {},
               "F07": {"splinter": ["a"], "rlsgrid": ["c"]}}
    cells = {("F01", "F01", "splinter"): "caught",
             ("F02", "F02", "splinter"): "none", ("F02", "F02", "rlsgrid"): "inapplicable",
             ("F03", "F03", "splinter"): "none", ("F03", "F03", "rlsgrid"): "inapplicable",
             ("F07", "F07", "splinter"): "caught", ("F07", "F07", "rlsgrid"): "none",
             ("F07", "F07-b", "splinter"): "none", ("F07", "F07-b", "rlsgrid"): "inapplicable"}
    missed = grid.missed(cells)[0]
    unt = grid.untested(cells, mapping)
    # F03 has no mapped tool, so the inapplicable rlsgrid cell cannot hide a catch
    assert unt == ["F02", "F07"]
    tested = [m for m in missed if m not in unt]
    assert tested == ["F03"] and sorted(tested + unt) == missed


def sup(*findings: Finding, test_ran: bool = True) -> ToolResult:
    part = [] if test_ran else [{"part": "test", "status": "inapplicable", "reason": "probe errored"}]
    return ToolResult("supashield", "ok", list(findings), skip_reasons=part)


def leak() -> Finding:
    return Finding("supashield", "leak:A:SELECT", "public.documents", "ERROR", {})


SMAP = {"objects": ["public.documents"], "supashield": ["leak:*:SELECT"]}


def test_supashield_leak_needs_the_test_part_on_all_three_runs() -> None:
    assert grid.cell("F10", SMAP, sup(), sup(leak()), sup()) == "caught"
    for runs in ((sup(test_ran=False), sup(leak()), sup()), (sup(), sup(leak()), sup(test_ran=False)),
                 (sup(), sup(leak(), test_ran=False), sup())):
        assert grid.cell("F10", SMAP, *runs) != "caught"
