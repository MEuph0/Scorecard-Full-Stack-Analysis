"""The parts every written report shares: page shell, figures and tables."""
from __future__ import annotations

from html import escape

import plotly.graph_objects as go
import plotly.io as pio

from dashboard import charts
from dashboard.metrics import METRICS
from dashboard.theme import CONFIG

CSS = """
:root{color-scheme:light}*{box-sizing:border-box;min-width:0}
body{margin:0;background:#fff;color:#191919;font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:920px;margin:auto;padding:clamp(28px,5vw,64px) max(16px,4vw)}
h1{font-size:clamp(32px,5.4vw,50px);line-height:1.08;letter-spacing:-.02em;margin:0 0 18px;text-wrap:balance}
h2{font-size:clamp(23px,3.2vw,30px);line-height:1.2;letter-spacing:-.01em;margin:64px 0 10px;text-wrap:balance}
p,li{max-width:68ch}p{margin:0 0 14px}.lead{font-size:20px;line-height:1.5}
.meta,figcaption,.note{color:#666;font-size:14px}a{color:#1b64be}
figure{margin:22px 0 0}figcaption{margin-top:4px;max-width:80ch}
.panels{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:22px 32px}
h3{font-size:15px;margin:0 0 2px}.wide{min-width:540px}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:15px;width:100%}
th,td{text-align:right;padding:7px 10px;border-bottom:1px solid #e7e7e7;font-variant-numeric:tabular-nums;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{color:#666;font-weight:600}
details{margin-top:8px}summary{cursor:pointer;color:#1b64be;font-size:14px;padding:6px 0}
@media(max-width:600px){th,td{padding:7px 6px;font-size:13px}}
"""


def table(head: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def chart(fig, chart_id: str) -> str:
    return pio.to_html(fig, include_plotlyjs=False, full_html=False, config=CONFIG,
                       div_id=chart_id, default_height=f"{fig.layout.height}px")


def caption(text: str, numbers: str = "") -> str:
    twin = f"<details><summary>Show the numbers</summary>{numbers}</details>" if numbers else ""
    return f"<figcaption>{text}</figcaption>{twin}"


def figure(fig, chart_id: str, label: str, note: str, numbers: str = "", scroll: bool = False) -> str:
    html = chart(fig, chart_id)
    if scroll:   # a grid of numbers can't shrink to a phone, so it scrolls instead
        html = f'<div class="scroll"><div class="wide">{html}</div></div>'
    return f'<figure role="group" aria-label="{escape(label)}">{html}{caption(note, numbers)}</figure>'


def fifths_table(first: str, last: str, values: list[float]) -> str:
    names = [first, "Second fifth", "Middle fifth", "Fourth fifth", last]
    return table(["Colleges, sorted", "Median earnings"],
                 [[n, f"${v:,.0f}"] for n, v in zip(names, values)])


def sector_panels(df, label: str, note: str, numbers: str) -> str:
    """Four small charts that sit side by side, or stack on a phone."""
    panels = "".join(f"<div><h3>{escape(METRICS[k].label)}</h3>"
                     f"{chart(charts.sector_bars(df, k), 'sector-' + k)}</div>"
                     for k in charts.SECTOR_METRICS)
    return (f'<figure role="group" aria-label="{escape(label)}"><div class="panels">{panels}</div>'
            f"{caption(note, numbers)}</figure>")


def document(title: str, description: str, parts: list[str]) -> str:
    """Join the parts into one page. The first part shows before Plotly loads."""
    # The one script the charts need, pinned to the version Plotly was built with.
    probe = pio.to_html(go.Figure(), include_plotlyjs="cdn", full_html=False)
    plotly_js = probe[probe.index("<script charset"):].split("</script>", 1)[0] + "</script>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>
<meta name="claude:search" content="{escape(description)}">
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head>
<body><main>{parts[0]}{plotly_js}{"".join(parts[1:])}</main></body></html>
"""
