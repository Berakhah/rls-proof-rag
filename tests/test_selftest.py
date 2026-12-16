"""The self-test must not pass when it checks nothing."""
from dataclasses import replace

import pytest

from leakyrag import selftest


def test_unknown_form_id_is_a_usage_error():
    with pytest.raises(SystemExit) as e:
        selftest.main(["--only", "F99"])
    assert e.value.code == 2


def test_selftest_writes_its_record(tmp_path, monkeypatch):
    all_forms = selftest.M.forms()
    twin = next(k for k, f in all_forms.items() if f.twin)
    monkeypatch.setattr(selftest.M, "forms", lambda: {twin: all_forms[twin]})
    clean = _report(all_forms[twin].path, clean=1)
    monkeypatch.setattr(selftest, "run", lambda *a, **k: clean)
    assert selftest.main(["--out", str(tmp_path)]) == 0
    text = (tmp_path / "selftest.txt").read_text(encoding="utf-8")
    assert "1/1" in text
    assert f"ok   {twin}" in text


def _report(path, **outcomes):
    cell = {"scenario": "x", "path": path, "leaked": [], "skipped": False,
            "outcomes": {"clean": 0, "leak": 0, "denied": 0, "invalid": 0, "gone": 0, **outcomes}}
    return {"findings": [], "static_findings": [], "invalid": 0, "leak_bound": None, "probe_matrix": [cell]}


def _form(twin):
    return replace(selftest.M.forms()["F01-twin" if twin else "F01"], path="rpc")


def test_a_twin_with_no_valid_probe_on_its_path_fails():
    assert selftest.own_path_errors(_form(True), _report("rpc", denied=3))
    assert selftest.own_path_errors(_form(True), _report("table", clean=3))
    assert selftest.own_path_errors(_form(True), _report("rpc", clean=1)) == []


def test_a_flaw_must_leak_on_its_own_path():
    assert selftest.own_path_errors(_form(False), _report("rpc", clean=3))
    assert selftest.own_path_errors(_form(False), _report("rpc", leak=1)) == []


def _cell(path, transport, clean=0, leak=0):
    return {"path": path, "transport": transport, "skipped": False,
            "outcomes": {"clean": clean, "leak": leak, "denied": 0, "invalid": 0, "gone": 0}}


def test_own_path_checked_on_each_covered_transport():
    form = selftest.M.forms()["F01"]
    shim_only = {"probe_matrix": [_cell(form.path, "sql", leak=1)]}
    assert selftest.own_path_errors(form, shim_only) == []   # stack transports not covered by a shim run
    stack = {"probe_matrix": [_cell(form.path, "postgrest", clean=3)]}
    assert selftest.own_path_errors(form, stack) == [f"no leak on its own path {form.path} on postgrest"]


def test_a_twin_with_no_cells_at_all_is_not_clean():
    twin = selftest.M.forms()["F01-twin"]
    assert selftest.own_path_errors(twin, {"probe_matrix": []}) == [
        f"no cell on any of its transports {list(twin.transports)} for its own path {twin.path}"]


def test_a_report_covering_only_unlisted_transports_is_an_error():
    form = replace(selftest.M.forms()["F01"], transports=("sql",))
    report = {"probe_matrix": [_cell(form.path, "postgrest", leak=1)]}
    assert selftest.own_path_errors(form, report) == [
        f"no cell on any of its transports ['sql'] for its own path {form.path}"]


def test_transport_covered_by_other_paths_only_is_no_valid_probe():
    form = selftest.M.forms()["F01"]
    report = {"probe_matrix": [_cell("view:public.other", "sql", leak=1)]}
    assert selftest.own_path_errors(form, report) == [f"no valid probe on its own path {form.path} on sql"]
