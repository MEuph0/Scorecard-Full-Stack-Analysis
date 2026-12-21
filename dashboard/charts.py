"""Every chart, as a function that takes a DataFrame and returns a Figure.

WHY PURE FUNCTIONS: the report and the Dash app call the same functions, so a
chart is written once and always looks the same in both. A function with no
hidden state is also easy to test: small table in, figure out.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from dashboard.data import CONTROLS, DEGREES, median_of, one_vote_each
from dashboard.metrics import METRICS
from dashboard.theme import (CONTROL_COLORS, DIVERGING, INK, MUTED, SCHOOL_STYLES,
                             FIELD_COLORS, SINGLE, SURFACE, TEMPLATE, TRADES)

SECTOR_METRICS = ["avg_net_price", "median_debt_completers",
                  "completion_rate", "median_earnings_10yr"]
CORRELATION_METRICS = ["avg_net_price", "admission_rate", "sat_avg", "pell_share",
                       "completion_rate", "median_debt_completers", "median_earnings_10yr"]
SECTOR_HEIGHT = 124
MIN_GROUP = 10     # do not publish a median built on fewer schools than this
MIN_TREND = 100    # below this many schools a trend line is mostly noise


def _finish(fig: go.Figure, height: int, **layout) -> go.Figure:
    fig.update_layout(template=TEMPLATE, height=height, **layout)
    return fig


def _empty(height: int, message: str = "No schools match these filters.") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper",
                       font=dict(size=15, color=MUTED))
    fig.update_xaxes(visible=False).update_yaxes(visible=False)
    return _finish(fig, height)


def _short(text: str) -> str:
    return text.replace("Private ", "").capitalize()


def sector_bars(df: pd.DataFrame, key: str) -> go.Figure:
    """One small panel: the median of one measure for the three kinds of college.

    One figure per measure rather than one chart with two y-axes: dollars and
    percentages do not share a scale, and a dual axis would imply they do.
    Separate figures also let the page put them side by side on a wide screen
    and stack them on a phone, which a single Plotly subplot grid can't do.
    """
    metric = METRICS[key]
    rows = [(c, *median_of(df[df["control"] == c], key)) for c in CONTROLS]
    rows = [(c, v, n) for c, v, n in rows if n >= MIN_GROUP]
    if not rows:
        return _empty(SECTOR_HEIGHT, f"Fewer than {MIN_GROUP} schools")
    fig = go.Figure()
    for control, value, n in rows:
        fig.add_bar(y=[_short(control)], x=[value], orientation="h", width=0.5,
                    marker_color=CONTROL_COLORS[control], showlegend=False,
                    text=[metric.fmt(value)], textposition="outside", cliponaxis=False,
                    textfont=dict(color=INK),
                    hovertemplate=f"<b>{metric.fmt(value)}</b><br>{control}, median of "
                                  f"{n:,} schools<extra></extra>")
    fig.update_xaxes(visible=False, range=[0, max(v for _, v, _ in rows) * 1.45 or 1])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _finish(fig, SECTOR_HEIGHT, margin=dict(l=70, r=10, t=4, b=4))


def field_group(field: str) -> str:
    """Fold 38 fields into the four groups a scatter plot can show clearly."""
    if field in TRADES:
        return "Trades and transport"
    return field if field in FIELD_COLORS else "Mixed or other"


def metric_scatter(df: pd.DataFrame, x: str, y: str, trend: bool = True,
                   group: str = "control", colors: dict[str, str] = CONTROL_COLORS) -> go.Figure:
    """One dot per school, plus a line through the median of each tenth.

    The line is medians by decile, not a fitted straight line. It assumes no
    shape, so if the relationship is flat and then climbs, that is what shows.
    """
    if x == y:
        return _empty(460, "Pick two different measures to compare.")
    mx, my = METRICS[x], METRICS[y]
    pts = one_vote_each(df, x, y)
    if pts.empty:
        return _empty(460)
    fig = go.Figure()
    # SVG dots are crisp; past a few thousand, WebGL keeps the page responsive.
    scatter = go.Scattergl if len(pts) > 2500 else go.Scatter
    for name, color in colors.items():
        part = pts[pts[group] == name]
        if part.empty:
            continue
        fig.add_trace(scatter(
            x=part[x], y=part[y], mode="markers", name=f"{name} ({len(part):,})",
            marker=dict(size=8, color=color, opacity=0.6,
                        line=dict(width=0.5, color=SURFACE)),
            customdata=part[["name", "state"]].to_numpy(),
            hovertemplate="<b>%{customdata[0]}</b>, %{customdata[1]}"
                          f"<br>%{{y:{my.tickformat}}} {my.label.lower()}"
                          f"<br>%{{x:{mx.tickformat}}} {mx.label.lower()}<extra></extra>"))
    if trend and len(pts) >= MIN_TREND:
        tenth = pd.qcut(pts[x], 10, duplicates="drop")
        line = pts.groupby(tenth, observed=True)[[x, y]].median()
        fig.add_trace(go.Scatter(
            x=line[x], y=line[y], mode="lines+markers", name="Median of each tenth of schools",
            line=dict(color=INK, width=2), marker=dict(size=8, line=dict(color=SURFACE, width=2)),
            hovertemplate=f"<b>%{{y:{my.tickformat}}}</b> median {my.label.lower()}<br>"
                          f"at %{{x:{mx.tickformat}}}<extra></extra>"))
    fig.update_xaxes(title=mx.label, tickformat=mx.tickformat)
    fig.update_yaxes(title=my.label, tickformat=my.tickformat)
    return _finish(fig, 460, hovermode="closest", hoverdistance=24)


def admission_histogram(df: pd.DataFrame) -> go.Figure:
    """How selective are colleges? Schools counted in ten-point bands."""
    rates = one_vote_each(df, "admission_rate")["admission_rate"]
    if rates.empty:
        return _empty(340, "None of these schools report an admission rate.")
    # Left-closed bands, with exactly 100% folded into the last one.
    band = (rates * 10).clip(upper=9.999).astype(int)
    counts = band.value_counts().reindex(range(10), fill_value=0)
    labels = [f"{i * 10}–{i * 10 + 10}%" for i in range(10)]
    fig = go.Figure(go.Bar(
        x=labels, y=counts, marker_color=SINGLE, text=[f"{c:,}" for c in counts],
        textposition="outside", textfont=dict(color=INK), cliponaxis=False,
        hovertemplate="<b>%{y:,} schools</b><br>admit %{x} of applicants<extra></extra>"))
    fig.update_xaxes(title="Share of applicants admitted")
    fig.update_yaxes(visible=False, range=[0, counts.max() * 1.15])
    return _finish(fig, 340, bargap=0.25)


def debt_burden_table(df: pd.DataFrame) -> pd.DataFrame:
    """Median of each school's debt divided by its yearly earnings.

    Shared numbers are thinned out within each degree level, not before the
    split. Otherwise a group's largest campus could sit in another level, and
    the bachelor's figure would change depending on which filter was on.
    """
    keys = ("median_debt_completers", "median_earnings_10yr")
    pts = pd.concat([one_vote_each(part, *keys) for _, part in df.groupby("predominant_degree")]
                    or [df.iloc[0:0]])
    pts = pts.assign(burden=pts["median_debt_completers"] / pts["median_earnings_10yr"])
    out = (pts.groupby(["predominant_degree", "control"], as_index=False)
              .agg(burden=("burden", "median"), schools=("burden", "size")))
    return out[out["schools"] >= MIN_GROUP].reset_index(drop=True)


def low_payoff_table(df: pd.DataFrame) -> pd.DataFrame:
    """Share of schools where most former students earn less than a high school graduate."""
    pts = pd.concat([one_vote_each(part, "beats_hs_share")
                     for _, part in df.groupby("predominant_degree")] or [df.iloc[0:0]])
    pts = pts.assign(low=(pts["beats_hs_share"] < 0.5).astype(float))
    out = (pts.groupby(["predominant_degree", "control"], as_index=False)
              .agg(low=("low", "mean"), schools=("low", "size")))
    return out[out["schools"] >= MIN_GROUP].reset_index(drop=True)


def low_payoff(df: pd.DataFrame) -> go.Figure:
    return _level_bars(low_payoff_table(df), "low", "of schools", "share of")


def debt_burden(df: pd.DataFrame) -> go.Figure:
    """Debt as a share of one year's earnings, by degree level and control."""
    return _level_bars(debt_burden_table(df), "burden", "of a year's earnings", "median of")


def _level_bars(table: pd.DataFrame, column: str, unit: str, basis: str) -> go.Figure:
    """A percentage for each kind of college, grouped by degree level."""
    if table.empty:
        return _empty(380, "Too few schools match to show a reliable number.")
    fig = go.Figure()
    levels = [d for d in DEGREES if d in set(table["predominant_degree"])]
    for control in CONTROLS:
        part = table[table["control"] == control].set_index("predominant_degree").reindex(levels)
        if part[column].isna().all():
            continue
        fig.add_bar(y=levels, x=part[column], name=control, orientation="h",
                    marker_color=CONTROL_COLORS[control], customdata=part["schools"],
                    text=["" if pd.isna(v) else f"{v:.0%}" for v in part[column]],
                    textposition="outside", textfont=dict(color=INK), cliponaxis=False,
                    hovertemplate=f"<b>%{{x:.0%}}</b> {unit}<br>{control}, %{{y}}"
                                  f"<br>{basis} %{{customdata:,}} schools<extra></extra>")
    fig.update_xaxes(visible=False, range=[0, table[column].max() * 1.12])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _finish(fig, 110 + 90 * len(levels), bargap=0.3, bargroupgap=0.12)


def field_table(df: pd.DataFrame) -> pd.DataFrame:
    """Median earnings by the field a school mainly teaches, best paid first."""
    pts = one_vote_each(df, "median_earnings_10yr")
    out = (pts.groupby("main_field", as_index=False)
              .agg(earnings=("median_earnings_10yr", "median"), schools=("unitid", "size")))
    out = out[out["schools"] >= MIN_GROUP]
    return out.sort_values("earnings", ascending=False, ignore_index=True)


def field_bars(df: pd.DataFrame) -> go.Figure:
    table = field_table(df)
    if table.empty:
        return _empty(300)
    fig = go.Figure(go.Bar(
        y=table["main_field"], x=table["earnings"], orientation="h", customdata=table["schools"],
        marker_color=[FIELD_COLORS[field_group(f)] for f in table["main_field"]],
        text=[f"${v:,.0f}" for v in table["earnings"]], textposition="outside",
        textfont=dict(color=INK), cliponaxis=False,
        hovertemplate="<b>%{x:$,.0f}</b><br>%{y}<br>median of %{customdata:,} schools<extra></extra>"))
    fig.update_xaxes(visible=False, range=[0, table["earnings"].max() * 1.45])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _finish(fig, 44 * len(table) + 20, margin=dict(t=6, b=6))


def finish_or_transfer_table(df: pd.DataFrame) -> pd.DataFrame:
    """Average share who finished, and who transferred without finishing.

    Averages here, not medians, because averages of two parts add up to the
    average of the whole. Medians do not, so stacked medians would be wrong.
    """
    pts = one_vote_each(df, "completion_rate", "transfer_rate")
    out = (pts.groupby("control").agg(finished=("completion_rate", "mean"),
                                      transferred=("transfer_rate", "mean"),
                                      schools=("unitid", "size"),
                                      no_transfers=("transfer_rate", lambda v: (v == 0).mean())))
    out = out[out["schools"] >= MIN_GROUP]
    return out.reindex([c for c in CONTROLS if c in out.index])


def finish_or_transfer(df: pd.DataFrame) -> go.Figure:
    table = finish_or_transfer_table(df)
    if table.empty:
        return _empty(220)
    fig = go.Figure()
    for column, name, color, ink in (("finished", "Finished", "#1757ac", "#ffffff"),
                                     ("transferred", "Transferred first", "#84b9f3", INK)):
        fig.add_bar(y=[_short(c) for c in table.index], x=table[column], name=name, orientation="h",
                    marker=dict(color=color, line=dict(color=SURFACE, width=2)),
                    text=[f"{v:.0%}" for v in table[column]], textposition="inside",
                    insidetextanchor="middle", textangle=0, textfont=dict(color=ink),
                    hovertemplate=f"<b>%{{x:.0%}}</b> {name.lower()}<br>%{{y}}, average<extra></extra>")
    fig.update_xaxes(visible=False, range=[0, 1])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    # A label too wide for its segment is hidden, not shrunk until it's unreadable.
    return _finish(fig, 210, barmode="stack", margin=dict(b=10), legend=dict(traceorder="normal"),
                   uniformtext=dict(minsize=11, mode="hide"))


def correlation_table(df: pd.DataFrame) -> pd.DataFrame:
    """Spearman correlation for each pair, each pair with its own schools."""
    keys = CORRELATION_METRICS
    out = pd.DataFrame(1.0, index=keys, columns=keys)
    for i, a in enumerate(keys):
        for b in keys[:i]:
            pts = one_vote_each(df, a, b)
            # Pearson on ranks IS Spearman, and avoids needing SciPy.
            rho = pts[a].rank().corr(pts[b].rank()) if len(pts) >= MIN_TREND else float("nan")
            out.loc[a, b] = out.loc[b, a] = rho
    return out


def correlation_heatmap(df: pd.DataFrame) -> go.Figure:
    """Which measures move together. Only the lower triangle: the rest repeats."""
    rho = correlation_table(df)
    short = {"avg_net_price": "Net price", "admission_rate": "Admission rate",
             "sat_avg": "Average SAT", "pell_share": "Pell share",
             "completion_rate": "Completion", "median_debt_completers": "Debt",
             "median_earnings_10yr": "Earnings"}
    keys = list(rho)
    z = [[rho.iloc[r, c] if c < r else None for c in range(len(keys) - 1)]
         for r in range(1, len(keys))]
    text = [["" if v is None or pd.isna(v) else f"{v:+.2f}" for v in row] for row in z]
    fig = go.Figure(go.Heatmap(
        z=z, x=[short[k] for k in keys[:-1]], y=[short[k] for k in keys[1:]],
        text=text, texttemplate="%{text}", textfont=dict(color=INK, size=13), colorscale=DIVERGING,
        zmin=-1, zmax=1, xgap=2, ygap=2, hoverongaps=False,
        showscale=False,   # every cell prints its number, so a colour key adds nothing
        hovertemplate="%{y} and %{x}: <b>%{z:+.2f}</b><extra></extra>"))
    fig.update_xaxes(showgrid=False).update_yaxes(showgrid=False, autorange="reversed")
    return _finish(fig, 400, margin=dict(t=10))


def percentiles(df: pd.DataFrame, unitids: list[int], keys: list[str]) -> pd.DataFrame:
    """Where each school stands among schools of the same degree level (0-100)."""
    rows = []
    for uid in unitids:
        school = df[df["unitid"] == uid].iloc[0]
        peers = df[df["predominant_degree"] == school["predominant_degree"]]
        for key in keys:
            if pd.isna(school[key]):
                continue
            pool = one_vote_each(peers, key)[key]
            # Ties count half, so a school at the median lands on 50.
            pct = ((pool < school[key]).mean() + (pool <= school[key]).mean()) / 2 * 100
            rows.append(dict(unitid=uid, name=school["name"], key=key,
                             value=school[key], percentile=pct))
    return pd.DataFrame(rows, columns=["unitid", "name", "key", "value", "percentile"])


def compare_schools(df: pd.DataFrame, unitids: list[int], keys: list[str]) -> go.Figure:
    """Dots on one 0-100 scale, so dollars and percentages can share a chart."""
    if not unitids:
        return _empty(420, "Pick two or more schools to compare.")
    table = percentiles(df, unitids, keys)
    fig = go.Figure()
    row = {k: i for i, k in enumerate(keys)}
    for i, (uid, (color, symbol)) in enumerate(zip(unitids, SCHOOL_STYLES)):
        # Nudge each school up or down a little, so equal values stay visible.
        nudge = (i - (len(unitids) - 1) / 2) * 0.17
        part = table[table["unitid"] == uid]
        if part.empty:
            continue
        fig.add_trace(go.Scatter(
            x=part["percentile"], y=[row[k] + nudge for k in part["key"]], mode="markers",
            name=part["name"].iloc[0],
            marker=dict(size=12, color=color, symbol=symbol, line=dict(width=2, color=SURFACE)),
            customdata=[(METRICS[k].fmt(v), METRICS[k].label) for k, v in zip(part["key"], part["value"])],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Higher than %{x:.0f}% of schools "
                          "at the same degree level<extra>%{fullData.name}</extra>"))
    fig.add_vline(x=50, line=dict(color=MUTED, width=1.5, dash="6px,4px"))
    fig.update_xaxes(range=[-2, 102], title="Percentile among schools of the same degree level (dashed: the middle school)",
                     tickvals=[0, 25, 50, 75, 100])
    fig.update_yaxes(tickvals=list(row.values()), ticktext=[METRICS[k].label for k in keys],
                     range=[len(keys) - 0.5, -0.5])
    # Fixed top margin: long school names wrap the legend onto extra lines.
    return _finish(fig, 520, margin=dict(t=100), legend=dict(y=1, yanchor="bottom", yref="paper"))
