"""The local Dash app: overview, free exploration, and school comparison.

    bash scripts/run_app.sh      -> http://127.0.0.1:8050

HOW DASH WORKS, in one paragraph: `layout` describes the page. A `callback`
says "when these Inputs change, rerun this function and put the result in
these Outputs". There is no JavaScript to write, and no state to keep in sync
by hand, because the figures are always recomputed from the current filters.

`server` at the bottom is a standard Flask (WSGI) app, which is what a
production web server such as gunicorn needs when this moves to a website.
"""
from __future__ import annotations

import os

import pandas as pd
from dash import Dash, Input, Output, State, dcc, html

from dashboard import charts
from dashboard.data import CONTROLS, DEGREES, load_schools, median_of, missing_reason, one_vote_each
from dashboard.metrics import METRICS
from dashboard.theme import CONFIG, SCHOOL_STYLES

SCHOOLS = load_schools()
MAX_COMPARE = len(SCHOOL_STYLES)
KPI_KEYS = ["avg_net_price", "completion_rate", "median_debt_completers", "median_earnings_10yr"]
TABLE_ROWS = 100
RELEASE = pd.to_datetime(SCHOOLS["release_date"].max())

app = Dash(__name__, title="College Scorecard explorer", suppress_callback_exceptions=False)
server = app.server


def _school_options() -> list[dict]:
    """Choices for the school picker. City and state separate schools with the same name.

    A list, not a {unitid: name} dict: a dict's keys turn into text on the way
    to the browser, and then the number 104151 no longer matches "104151".
    """
    s = SCHOOLS.sort_values("name")
    return [{"value": int(u), "label": f"{n} ({c}, {st})"}
            for u, n, c, st in zip(s["unitid"], s["name"], s["city"], s["state"])]


def _default_schools() -> list[int]:
    """Open on a real comparison: the three largest public bachelor's colleges."""
    pool = SCHOOLS[(SCHOOLS["predominant_degree"] == "Bachelor's") & (SCHOOLS["control"] == "Public")]
    return [int(u) for u in pool.nlargest(3, "undergrad_enrollment")["unitid"]]


def graph(graph_id: str, height: int) -> dcc.Graph:
    """A graph that fills its box needs a box with a height, or it collapses to zero."""
    return dcc.Graph(id=graph_id, config=CONFIG, style={"height": f"{height}px"})


def card(title: str, subtitle: str, *children) -> html.Section:
    return html.Section([html.H2(title), html.P(subtitle, className="sub"), *children], className="card")


def field(label: str, control, wide: bool = False) -> html.Div:
    return html.Div([html.Label(label, htmlFor=control.id), control],
                    className="field wide" if wide else "field")


metric_options = [{"label": m.label, "value": k} for k, m in METRICS.items()]

filters = html.Div([
    field("Degree level", dcc.Dropdown(DEGREES, ["Bachelor's"], id="f-degree", multi=True,
                                       placeholder="All levels")),
    field("Kind of college", dcc.Dropdown(CONTROLS, [], id="f-control", multi=True, placeholder="All kinds")),
    field("State", dcc.Dropdown(sorted(SCHOOLS["state"].dropna().unique()), [], id="f-state",
                                multi=True, placeholder="All states")),
], className="filters", id="filters")

overview = html.Div([
    card("What each kind of college looks like", "Median school of each kind.",
         html.Div([html.Div([html.H3(METRICS[k].label), graph(f"g-sector-{k}", charts.SECTOR_HEIGHT)])
                   for k in charts.SECTOR_METRICS], className="panels")),
    card("How selective they are", "Schools by the share of applicants they admit.", graph("g-admission", 340)),
    card("How heavy the debt is", "Median debt at completion as a share of one year's earnings.", graph("g-burden", 200)),
    card("Which measures move together", "Rank correlation, from opposite (-1) to together (+1). "
         "Pairs with fewer than 100 schools are blank.", html.Div(html.Div(graph("g-corr", 400), className="wide"), className="scroll")),
], className="grid")

explore = card(
    "Compare any two measures", "One dot per school. Hover for its name.",
    html.Div([field("Across", dcc.Dropdown(metric_options, "completion_rate", id="x-metric", clearable=False)),
              field("Up", dcc.Dropdown(metric_options, "median_earnings_10yr", id="y-metric", clearable=False))],
             className="filters inline"),
    graph("g-scatter", 460), html.P(id="scatter-note", className="sub"),
    html.Button("Download these schools (CSV)", id="download-btn"), dcc.Download(id="download"),
    html.Details([html.Summary("Show as a table"), html.Div(id="scatter-table", className="scroll")]))

compare = card(
    "Put schools side by side", f"Pick up to {MAX_COMPARE}. Start typing a name.",
    field("Schools", dcc.Dropdown(_school_options(), _default_schools(), id="schools", multi=True), wide=True),
    html.P(id="compare-note", className="sub"),
    html.Div(html.Div(graph("g-compare", 520), className="wide"), className="scroll"), html.Div(id="compare-table", className="scroll"))

app.layout = html.Main([
    html.Header([html.H1("College Scorecard explorer"),
                 html.P(f"{len(SCHOOLS):,} operating schools, {RELEASE:%B} {RELEASE.day}, "
                        f"{RELEASE.year} release")]),
    dcc.Tabs(id="tabs", value="overview", children=[
        dcc.Tab(label="Overview", value="overview"),
        dcc.Tab(label="Explore", value="explore"),
        dcc.Tab(label="Compare schools", value="compare")]),
    html.Div([filters, html.Div(id="kpis", className="kpis")], id="slice"),
    # All three panels stay in the page and are shown or hidden, so switching
    # tabs keeps whatever the reader had picked.
    html.Div(overview, id="p-overview"), html.Div(explore, id="p-explore"), html.Div(compare, id="p-compare"),
])


def filtered(degrees, controls, states) -> pd.DataFrame:
    """An empty filter means "no restriction", which is what people expect."""
    df = SCHOOLS
    for column, chosen in (("predominant_degree", degrees), ("control", controls), ("state", states)):
        if chosen:
            df = df[df[column].isin(chosen)]
    return df


FILTERS = [Input("f-degree", "value"), Input("f-control", "value"), Input("f-state", "value")]


@app.callback([Output(f"p-{t}", "hidden") for t in ("overview", "explore", "compare")]
              + [Output("slice", "hidden")], Input("tabs", "value"))
def show_tab(tab):
    return [tab != t for t in ("overview", "explore", "compare")] + [tab == "compare"]


@app.callback(Output("kpis", "children"),
              *[Output(f"g-sector-{k}", "figure") for k in charts.SECTOR_METRICS], Output("g-admission", "figure"),
              Output("g-burden", "figure"), Output("g-burden", "style"),
              Output("g-corr", "figure"), FILTERS)
def update_overview(degrees, controls, states):
    df = filtered(degrees, controls, states)
    tiles = [html.Div([html.Span("Schools"), html.Strong(f"{len(df):,}"), html.Small("match the filters")])]
    for key in KPI_KEYS:
        value, n = median_of(df, key)
        shown = METRICS[key].fmt(value) if n else "No data"
        tiles.append(html.Div([html.Span(METRICS[key].label), html.Strong(shown),
                               html.Small(f"median of {n:,}")]))
    # This chart grows with the number of degree levels, so its box must too.
    burden = charts.debt_burden(df)
    return (tiles, *[charts.sector_bars(df, k) for k in charts.SECTOR_METRICS], charts.admission_histogram(df),
            burden, {"height": f"{burden.layout.height}px"}, charts.correlation_heatmap(df))


@app.callback(Output("g-scatter", "figure"), Output("scatter-note", "children"),
              Output("scatter-table", "children"), FILTERS,
              Input("x-metric", "value"), Input("y-metric", "value"))
def update_scatter(degrees, controls, states, x, y):
    df = filtered(degrees, controls, states)
    fig = charts.metric_scatter(df, x, y)
    if x == y:
        return fig, "", ""
    pts = one_vote_each(df, x, y)
    notes = [f"{METRICS[k].label}: {METRICS[k].note}" for k in (x, y) if METRICS[k].note]
    note = f"{len(pts):,} of {len(df):,} schools have both numbers. " + " ".join(notes)
    top = pts.nlargest(TABLE_ROWS, y)
    table = simple_table(["School", "State", METRICS[x].label, METRICS[y].label],
                         [[r["name"], r["state"], METRICS[x].fmt(r[x]), METRICS[y].fmt(r[y])]
                          for _, r in top.iterrows()])
    more = f"Top {len(top)} by {METRICS[y].label.lower()}. The download has all {len(pts):,}."
    return fig, note, [html.P(more, className="sub"), table]


@app.callback(Output("download", "data"), Input("download-btn", "n_clicks"),
              State("f-degree", "value"), State("f-control", "value"), State("f-state", "value"),
              State("x-metric", "value"), State("y-metric", "value"), prevent_initial_call=True)
def download(_, degrees, controls, states, x, y):
    keys = list(dict.fromkeys([x, y]))
    pts = one_vote_each(filtered(degrees, controls, states), *keys)
    cols = ["unitid", "name", "city", "state", "control", "predominant_degree", *keys]
    return dcc.send_data_frame(pts[cols].to_csv, "scorecard_schools.csv", index=False)


@app.callback(Output("g-compare", "figure"), Output("compare-table", "children"),
              Output("compare-note", "children"), Input("schools", "value"))
def update_compare(unitids):
    chosen = (unitids or [])[:MAX_COMPARE]
    keys = list(METRICS)
    fig = charts.compare_schools(SCHOOLS, chosen, keys)
    if not chosen:
        return fig, "", ""
    rows = [SCHOOLS[SCHOOLS["unitid"] == u].iloc[0] for u in chosen]
    body = [["Kind of college"] + [r["control"] for r in rows],
            ["Main degree"] + [r["predominant_degree"] for r in rows]]
    for key, metric in METRICS.items():
        body.append([metric.label] + [
            missing_reason(r, key) if pd.isna(r[key]) else metric.fmt(r[key]) for r in rows])
    notes = []
    if len(unitids) > MAX_COMPARE:
        notes.append(f"Showing the first {MAX_COMPARE}.")
    if len({r["opeid6"] for r in rows}) < len(rows):
        notes.append("Some of these campuses share one federal aid ID, so they show the same "
                     "earnings and debt.")
    return fig, simple_table(["Measure"] + [r["name"] for r in rows], body), " ".join(notes)


def simple_table(head: list[str], body: list[list[str]]) -> html.Table:
    return html.Table([html.Thead(html.Tr([html.Th(h) for h in head])),
                       html.Tbody([html.Tr([html.Td(c) for c in row]) for row in body])])


if __name__ == "__main__":
    # 127.0.0.1 keeps the app on this computer. Debug adds live reload and an
    # error panel; it can run code, so it must never be on for a public site.
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8050)),
            debug=os.environ.get("DASH_DEBUG") == "1")
