"""The repo layout CLAUDE.md §5 describes. Fails loudly if a rename is half done."""
import importlib.util
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
ROOT = APP.parent


def test_new_packages_exist():
    for name in ("app", "app.db", "app.answer", "app.api", "app.ingest", "app.retrieve",
                 "rlsproof", "rlsproof.run", "rlsproof.probes",
                 "leakyrag", "leakyrag.manifest", "leakyrag.selftest", "leakyrag.demo"):
        assert importlib.util.find_spec(name) is not None, name


def test_old_packages_are_gone():
    for name in ("rag", "harness"):
        # A leftover folder with only __pycache__ is a namespace package (origin None), not the old code.
        spec = importlib.util.find_spec(name)
        assert spec is None or spec.origin is None, f"{name}/ still importable"
    assert importlib.util.find_spec("app.app") is None


def test_app_holds_no_flaw_switch():
    for path in APP.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "claims_scope" not in text and "variant_settings" not in text and "pinned_documents" not in text, path


def test_app_never_imports_the_verifier():
    for path in APP.rglob("*.py"):
        assert "rlsproof" not in path.read_text(encoding="utf-8"), path


def test_variants_folder_is_gone():
    assert not (ROOT / "variants").exists()


def test_the_answer_step_reads_no_documents_itself():
    """The context probe models app/answer.py; this guards the real file."""
    assert ".execute(" not in (APP / "answer.py").read_text(encoding="utf-8")
    for name in ("answer.py", "retrieve.py"):
        assert "service_role" not in (APP / name).read_text(encoding="utf-8").lower(), name


def test_fixed_edge_functions_never_use_the_service_key():
    files = list((ROOT / "supabase" / "functions").rglob("*.ts"))
    assert files, "supabase/functions/search is missing"
    for f in files:
        assert "service_role" not in f.read_text(encoding="utf-8").lower(), f


def test_demo_workflow_fits_in_ten_lines():
    wf = ROOT / "examples" / "demo-repo" / ".github" / "workflows" / "rls-proof.yml"
    lines = [x for x in wf.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(lines) <= 10, lines
    pin = next(x for x in lines if "Berakhah/rls-proof-rag@" in x)
    assert len(pin.split("@", 1)[1].split()[0]) == 40     # a full commit sha, not a tag


def test_demo_migrations_are_ours():
    ours = {f.name: f.read_bytes() for f in (ROOT / "supabase" / "migrations").glob("*.sql")}
    demo = {f.name: f.read_bytes()
            for f in (ROOT / "examples" / "demo-repo" / "supabase" / "migrations").glob("*.sql")}
    assert demo == ours
