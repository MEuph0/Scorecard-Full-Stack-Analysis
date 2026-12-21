"""One look for every chart: colours, fonts, gridlines.

Colour follows the ENTITY: public is always blue, nonprofit always orange,
for-profit always aqua, whatever is filtered. These three were checked with a
colour-vision validator for every pair, which a scatter plot needs because any
two dots can sit side by side. Orange and aqua are pale against white, so
charts using them also carry labels or a table.
"""
from __future__ import annotations

import plotly.graph_objects as go

CONTROL_COLORS = {
    "Public": "#257de0",
    "Private nonprofit": "#f47230",
    "Private for-profit": "#00b894",
}
# For comparing named schools: colour AND shape, so neither carries it alone.
SCHOOL_STYLES = [("#257de0", "circle"), ("#f47230", "diamond"),
                 ("#00b894", "square"), ("#6a4ce2", "triangle-up")]
# Fields of study use other hues than the kinds of college, so a colour never
# means two things. Checked for every pair like the ones above; grey is "the rest".
FIELD_COLORS = {"Beauty, personal care and cooking": "#ee7fac", "Health": "#6a4ce2",
                "Trades and transport": "#008a17", "Mixed or other": "#b5b5b5"}
TRADES = ["Construction trades", "Repair and mechanics", "Transportation"]
SINGLE = "#257de0"
DIVERGING = [[0, "#ec4647"], [0.5, "#efefef"], [1, "#257de0"]]

INK, MUTED, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

TEMPLATE = go.layout.Template(layout=dict(
    font=dict(family=FONT, size=13, color=MUTED),
    paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
    margin=dict(l=64, r=20, t=40, b=56),
    xaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True,
               title=dict(font=dict(size=13))),
    yaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True,
               title=dict(font=dict(size=13))),
    legend=dict(orientation="h", x=0, y=1.02, xanchor="left", yanchor="bottom", title_text=""),
    hoverlabel=dict(bgcolor=SURFACE, bordercolor=AXIS, font=dict(family=FONT, color=INK, size=13)),
    bargap=0.45, barcornerradius=4, dragmode=False,
))

# Passed to every graph: no logo, no always-on toolbar, resize with the page.
CONFIG = {"displaylogo": False, "displayModeBar": False, "responsive": True}
