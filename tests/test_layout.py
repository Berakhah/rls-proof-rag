"""The repo layout CLAUDE.md §5 describes. Fails loudly if a rename is half done."""
import importlib.util


def test_new_packages_exist():
    for name in ("app", "app.db", "app.answer", "rlsproof", "rlsproof.run", "rlsproof.probes"):
        assert importlib.util.find_spec(name) is not None, name


def test_old_packages_are_gone():
    for name in ("rag", "harness"):
        # A leftover folder with only __pycache__ is a namespace package (origin None), not the old code.
        spec = importlib.util.find_spec(name)
        assert spec is None or spec.origin is None, f"{name}/ still importable"
