"""The repo layout CLAUDE.md §5 describes. Fails loudly if a rename is half done."""
import importlib.util


def test_new_packages_exist():
    for name in ("app", "app.db", "app.answer", "rlsproof", "rlsproof.run", "rlsproof.probes"):
        assert importlib.util.find_spec(name) is not None, name


def test_old_packages_are_gone():
    for name in ("rag", "harness"):
        assert importlib.util.find_spec(name) is None, f"{name}/ still importable"
