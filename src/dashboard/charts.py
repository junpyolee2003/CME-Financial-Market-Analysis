from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

COLORS = {
    "Reflation_Recovery": "#38C8A0",
    "Overheating_Late_Expansion": "#E3AC49",
    "High_Inflation_Slowdown": "#EE7186",
    "Disinflationary_Slowdown": "#7897EF",
    "Transition": "#B28DDB",
}
LABELS = {
    "Reflation_Recovery": "리플레이션·회복",
    "Overheating_Late_Expansion": "과열·확장 후반",
    "High_Inflation_Slowdown": "고물가·성장 둔화",
    "Disinflationary_Slowdown": "디스인플레이션·둔화",
    "Mixed_Neutral": "혼조·중립",
    "Risk_On": "위험 선호",
    "Risk_Off": "위험 회피",
}


def label(value):
    value = str(value)
    if value.startswith("Transition:"):
        return "전환 구간 · 두 엔진 불일치"
    return LABELS.get(value, value)


def style(fig: go.Figure, *, height=360, ytitle=None):
    fig.update_layout(template="plotly_dark", height=height, paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=12, r=15, t=25, b=25),
        font=dict(family="Malgun Gothic, Arial, sans-serif", color="#B5C6D9"),
        hovermode="x unified", legend=dict(orientation="h", y=1.12, x=0),
        yaxis_title=ytitle, xaxis_title=None)
    fig.update_xaxes(showgrid=False, rangeslider_visible=False)
    fig.update_yaxes(gridcolor="#233044", zerolinecolor="#47566C")
    return fig


def line_chart(frame: pd.DataFrame, name: str, unit: str, *, comparison=None):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=frame.date, y=frame.value, name=name, mode="lines", line=dict(color="#5FBFFF", width=2), connectgaps=False))
    if comparison is not None:
        for column in comparison:
            fig.add_trace(go.Scatter(x=comparison.index, y=comparison[column], name=column, mode="lines"))
    return style(fig, ytitle=unit)


def add_regime_bands(fig: go.Figure, history: pd.DataFrame, column="Final_Regime"):
    if history.empty or column not in history:
        return
    for i, row in history.iterrows():
        start = row.date
        # Labels are available at observation date; do not paint the preceding month.
        end = history.iloc[i + 1].date if i + 1 < len(history) else start + pd.Timedelta(days=1)
        state = "Transition" if str(row[column]).startswith("Transition") else row[column]
        fig.add_vrect(x0=start, x1=end, fillcolor=COLORS.get(state, "#718096"), opacity=0.09, line_width=0, layer="below")


def regime_chart(history: pd.DataFrame, columns: list[str]):
    history = history.sort_values("date").reset_index(drop=True)
    fig = go.Figure()
    legend_seen = set()
    for lane, column in enumerate(columns):
        if column not in history:
            continue
        for category in history[column].astype(str).unique():
            part = history.loc[history[column].astype(str) == category]
            group = "Transition" if category.startswith("Transition") else category
            color = COLORS.get(group, "#718096")
            xs, ys, hover = [], [], []
            for index, row in part.iterrows():
                start = row.date
                end = history.iloc[index + 1].date if index + 1 < len(history) else start + pd.DateOffset(days=1)
                xs.extend([start, end, None])
                ys.extend([lane, lane, None])
                hover.extend([[str(start.date()), label(category), column]] * 3)
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines",
                line=dict(width=18, color=color), name=label(category),
                customdata=hover,
                hovertemplate="%{customdata[0]}<br>%{customdata[1]}<extra>%{customdata[2]}</extra>",
                legendgroup=group, showlegend=group not in legend_seen))
            legend_seen.add(group)
    style(fig, height=260)
    fig.update_yaxes(tickvals=list(range(len(columns))), ticktext=[{"Final_Regime":"통합", "KMeans_Macro_Regime":"통계 엔진", "Economic_Engine_Regime":"경제 엔진", "regime":"통계 엔진"}.get(c,c) for c in columns], range=[-0.7, len(columns)-0.3], showgrid=False)
    return fig
