"""pgTAP replay files (spec §2.2). Here: what is written. tests/test_replay_pgtap.py runs them on Supabase."""
from rlsproof import run


def _files(r, out):
    return {n: (out / n).read_text(encoding="utf-8") for n in r["files"]["replay"]}, r["files"]["no_replay"]


def test_rpc_leak_gets_a_replay(tmp_path):
    files, skipped = _files(run.run("F01", 0, False, tmp_path), tmp_path)
    assert files and all(n.startswith("replay/F01/F-") and n.endswith(".sql") for n in files)
    text = next(t for n, t in files.items() if "F-RPC-BYPASS" in n)
    assert "\nbegin;\n" in text and text.endswith("rollback;\n")
    assert "match_sections\"(" in text and "is_empty(" in text and "set local role authenticated;" in text
    assert "request.jwt.claims" in text and "select plan(" in text
    assert any(s.startswith("cross_tenant on context") for s in skipped)   # listed, not dropped (D5)


def test_table_leak_replays_as_anon(tmp_path):
    files, _ = _files(run.run("X04", 0, False, tmp_path), tmp_path)
    assert any("set local role anon;" in t and '"public"."document_sections"' in t for t in files.values())


def test_view_leak_gets_a_replay(tmp_path):
    files, _ = _files(run.run("F02", 0, False, tmp_path), tmp_path)
    assert any("F-VIEW-BYPASS" in n for n in files)


def test_clean_run_writes_no_replay(tmp_path):
    r = run.run("fixed", 0, False, tmp_path)
    assert r["files"]["replay"] == [] and not (tmp_path / "replay" / "fixed").exists()


def test_report_lists_the_files(tmp_path):
    run.run("F01", 0, False, tmp_path)
    text = (tmp_path / "F01.md").read_text(encoding="utf-8")
    assert "## Files" in text and "(F01.sarif)" in text and "replay/F01/" in text
    assert "### No pgTAP replay (needs pooler / app / HTTP)" in text


def test_rerun_clears_stale_replay(tmp_path):
    stale = tmp_path / "replay" / "fixed"
    stale.mkdir(parents=True)
    (stale / "F-OLD-1.sql").write_text("select 1;\n")
    run.run("fixed", 0, False, tmp_path)
    assert not stale.exists()


def test_f01_replay_has_no_dollar_quote(tmp_path):
    files, _ = _files(run.run("F01", 0, False, tmp_path), tmp_path)
    assert files and not any("$replay$" in t for t in files.values())


def test_hostile_name_stays_quoted(tmp_path, monkeypatch):
    from dataclasses import replace

    from rlsproof import replay
    from rlsproof.probes import scenarios
    real, out = replay.emit, {}

    def spy(out_dir, report, truth, paths, conn, finding):
        cell = next(c for c in report["probe_matrix"] if c["leaked"] and paths[c["path"]].kind == "rpc"
                    and c["transport"] == "sql")
        sc = next(s for s in scenarios(truth) if s.key == cell["scenario"])
        bad = "x\nselect 'pwn'; $replay$ ;--"
        p = replace(paths[cell["path"]], name=bad, obj=bad)
        out["text"] = replay.render(conn, truth, sc, p, cell, "F-X\nselect 1;")
        return real(out_dir, report, truth, paths, conn, finding)

    monkeypatch.setattr(replay, "emit", spy)
    run.run("F01", 0, False, tmp_path)
    lines = out["text"].split("\n")
    head = lines[:lines.index("begin;")]
    assert head and all(x.startswith("--") for x in head)
    import re
    body = "\n".join(lines[len(head):])
    assert "$replay$" not in re.sub(r"'(?:[^']|'')*'", "''", body)   # only inside a string literal, if at all
    assert not any(x.startswith("select 'pwn'") for x in lines)


def test_replay_treats_a_refused_read_as_clean(tmp_path):
    # A fixed schema may revoke the grant; pgTAP's is_empty would raise, so the check goes through a catching helper.
    text = next((tmp_path / f).read_text(encoding="utf-8")
                for f in run.run("X04", 0, False, tmp_path)["files"]["replay"])
    assert "insufficient_privilege" in text and "pg_temp.leaked(" in text
    assert "rlsproof: read refused" in text   # a refused read is shown, not silent
