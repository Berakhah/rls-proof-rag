"""Charts for the write-up are plain SVG built from results files (week 9 spec §2, D4)."""
import xml.etree.ElementTree as ET

from rlsproof import charts as C
from rlsproof import verify as V

NS = "{http://www.w3.org/2000/svg}"


def _cell(t, s, full, lo, hi):
    return {"tenant": t, "setting": s, "full_rate": full, "full_lo": lo, "full_hi": hi}


def test_recall_chart_is_valid_svg_with_title_desc_source_and_one_bar_per_cell():
    cells = [_cell("tiny", "ef40", 0.0, 0.0, 0.02), _cell("tiny", "iterative", 0.7, 0.63, 0.76)]
    svg = C.recall_chart(cells, "results/x/recall.csv")
    root = ET.fromstring(svg)
    assert root.find(f"{NS}title") is not None and root.find(f"{NS}desc") is not None
    assert "results/x/recall.csv" in svg
    assert len(root.findall(f".//{NS}rect[@class='bar']")) == 2
    assert 'class="gate"' in svg


def test_recall_chart_is_deterministic():
    cells = [_cell("tiny", "iterative", 0.7, 0.63, 0.76)]
    assert C.recall_chart(cells, "s") == C.recall_chart(cells, "s")


def test_coverage_chart_has_one_mark_per_flaw_and_tool():
    rows = [{"flaw": "F01", "form": "F01", "tool": "splinter", "cell": "caught"},
            {"flaw": "F01", "form": "F01", "tool": "rlsgrid", "cell": "inapplicable"}]
    root = ET.fromstring(C.coverage_chart(rows, "results/y/grid.csv"))
    assert len(root.findall(f".//{NS}rect[@class='mark']")) == 2


def test_coverage_legend_names_every_cell_state():
    svg = C.coverage_chart([], "s")
    for state in C.CELL_FILL:
        assert f">{state}<" in svg
    assert len(C.CELL_FILL) == 4


def test_charts_skipped_when_sources_absent(tmp_path):
    assert V.render_charts(tmp_path) == {}


def test_unknown_cell_state_raises():
    import pytest
    with pytest.raises(KeyError):
        C.coverage_chart([{"form": "F01", "tool": "x", "cell": "error"}], "s")


def test_whiskers_have_end_caps_and_use_the_text_ink():
    root = ET.fromstring(C.recall_chart([_cell("tiny", "iterative", 0.7, 0.63, 0.76)], "s"))
    assert root.find(f".//{NS}line[@class='ci']").get("stroke") == C.INK
    caps = root.findall(f".//{NS}line[@class='cap']")
    assert len(caps) == 2 and all(c.get("x1") == c.get("x2") and c.get("y1") != c.get("y2") for c in caps)


def test_out_of_reach_is_hatched_not_another_grey():
    root = ET.fromstring(C.coverage_chart([{"form": "F04", "tool": "x", "cell": "out-of-reach"}], "s"))
    assert root.find(f".//{NS}rect[@class='mark']").get("fill") == "url(#hatch)"
    assert root.find(f".//{NS}pattern[@id='hatch']") is not None
