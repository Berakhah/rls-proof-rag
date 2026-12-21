"""SVG charts for docs/writeup.md, built from results files (week 9 spec §2). No plotting dependency."""
from __future__ import annotations

from html import escape
from typing import Any

from rlsproof.recall import GATE_FLOOR

# Values from the dataviz skill's references/palette.md (light surface #ffffff): categorical slot 1,
# secondary ink, status critical, gridline, baseline/axis.
BAR, MUTED, GATE = "#257de0", "#666666", "#dc3c3d"
GRID, AXIS, INK = "#e7e7e7", "#c2c2c2", "#191919"
# One entry per grid.csv cell value. "none" stays unfilled; the others differ in fill and stay readable
# in the legend and per-mark <title>.
CELL_FILL = {"caught": BAR, "none": "#ffffff", "inapplicable": GRID, "out-of-reach": "url(#hatch)"}
HATCH = ('<defs><pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
         f'<rect width="5" height="5" fill="#ffffff"/><rect width="2" height="5" fill="{MUTED}"/></pattern></defs>')


def _svg(w: int, h: int, title: str, desc: str, source: str, body: list[str]) -> str:
    return "\n".join([
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
        f'font-family="system-ui, sans-serif" font-size="12" fill="{INK}">'),
        f"<title>{escape(title)}</title>", f"<desc>{escape(desc)}</desc>",
        f"<!-- source: {escape(source)} -->", f'<rect width="{w}" height="{h}" fill="#ffffff"/>', *body, "</svg>", ""])


def _x(v: float, left: int, width: int) -> float:
    return left + float(v) * width


def recall_chart(cells: list[dict[str, Any]], source: str) -> str:
    """Full-recall rate per tenant and setting, Wilson 95% whiskers, the gate floor as a dashed line."""
    cells = sorted(cells, key=lambda c: (c["tenant"], c["setting"]))
    left, top, bar_h, gap, width = 200, 20, 14, 6, 360
    h = top + len(cells) * (bar_h + gap) + 30
    body: list[str] = []
    for i, c in enumerate(cells):
        y = top + i * (bar_h + gap)
        mid = y + bar_h / 2
        body += [
            f'<text x="{left - 6}" y="{y + bar_h - 3}" text-anchor="end">{escape(c["tenant"])} / {escape(c["setting"])}</text>',
            (f'<rect class="bar" x="{left}" y="{y}" width="{_x(c["full_rate"], left, width) - left:.1f}" '
            f'height="{bar_h}" fill="{BAR}"/>'),
            (f'<line class="ci" x1="{_x(c["full_lo"], left, width):.1f}" x2="{_x(c["full_hi"], left, width):.1f}" '
            f'y1="{mid}" y2="{mid}" stroke="{INK}" stroke-width="2"/>')]
        body += [(f'<line class="cap" x1="{_x(c[end], left, width):.1f}" x2="{_x(c[end], left, width):.1f}" '
                  f'y1="{mid - 4}" y2="{mid + 4}" stroke="{INK}" stroke-width="2"/>') for end in ("full_lo", "full_hi")]
    gx = _x(GATE_FLOOR, left, width)
    body += [f'<line x1="{left}" x2="{left}" y1="{top - 6}" y2="{h - 24}" stroke="{AXIS}"/>',
             (f'<line class="gate" x1="{gx:.1f}" x2="{gx:.1f}" y1="{top - 6}" y2="{h - 24}" stroke="{GATE}" '
             'stroke-dasharray="4 3"/>'),
             f'<text x="{gx:.1f}" y="{h - 10}" text-anchor="middle">gate {GATE_FLOOR:.2f}</text>',
             f'<text x="{left}" y="{h - 10}" fill="{MUTED}">0</text>',
             f'<text x="{left + width}" y="{h - 10}" text-anchor="end" fill="{MUTED}">1</text>']
    return _svg(left + width + 30, h, "Full recall@10 per tenant and setting",
                "Share of queries per cell whose true top 10 were all returned (bars), with Wilson 95% intervals "
                f"(whiskers). The dashed line is the CI gate floor {GATE_FLOOR}.", source, body)


def coverage_chart(rows: list[dict[str, str]], source: str) -> str:
    """One square per (flaw form, tool), filled by cell state, with a legend naming all four states."""
    forms = sorted({r["form"] for r in rows})
    tools = sorted({r["tool"] for r in rows})
    left, top, size, step = 100, 40, 18, 90
    body = [HATCH]
    body += [f'<text x="{left + j * step + size / 2}" y="{top - 10}" text-anchor="middle">{escape(t)}</text>'
            for j, t in enumerate(tools)]
    for r in rows:
        i, j = forms.index(r["form"]), tools.index(r["tool"])
        body.append(f'<rect class="mark" x="{left + j * step}" y="{top + i * (size + 4)}" width="{size}" height="{size}" '
                    f'fill="{CELL_FILL[r["cell"]]}" stroke="{MUTED}"><title>{escape(r["form"])} / '
                    f'{escape(r["tool"])}: {escape(r["cell"])}</title></rect>')
    body += [f'<text x="{left - 8}" y="{top + i * (size + 4) + size - 4}" text-anchor="end">{escape(f)}</text>'
             for i, f in enumerate(forms)]
    ly = top + len(forms) * (size + 4) + 16
    for k, (state, fill) in enumerate(CELL_FILL.items()):
        lx = 10 + k * 130
        body += [f'<rect class="key" x="{lx}" y="{ly}" width="12" height="12" fill="{fill}" stroke="{MUTED}"/>',
                 f'<text x="{lx + 18}" y="{ly + 11}">{escape(state)}</text>']
    w = max(left + len(tools) * step, 10 + len(CELL_FILL) * 130) + 10
    return _svg(w, ly + 30, "Baseline tools per planted flaw",
                "One square per flaw form and tool. Blue: the tool caught it. White with outline: the tool ran "
                "and found nothing. Light grey: the check does not apply to the tool. Hatched: the flaw is "
                "out of the tool's reach.", source, body)
