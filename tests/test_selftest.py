"""The self-test must not pass when it checks nothing."""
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
    clean = {"findings": [], "static_findings": [], "invalid": 0, "leak_bound": None}
    monkeypatch.setattr(selftest, "run", lambda *a, **k: clean)
    assert selftest.main(["--out", str(tmp_path)]) == 0
    text = (tmp_path / "selftest.txt").read_text(encoding="utf-8")
    assert "1/1" in text
    assert f"ok   {twin}" in text
