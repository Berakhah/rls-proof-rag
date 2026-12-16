from baselines import grid
from baselines.common import Finding, ToolResult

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
