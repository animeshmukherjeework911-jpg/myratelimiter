"""
Plotly visualizer for rate limiter algorithm comparison.

Run:
    cd myratelimiter
    python visualizer/plot.py

Outputs: visualizer/output/report.html  (opens in browser automatically)

Each chart updates as you implement more algorithms.
Algorithms that raise NotImplementedError show a "not implemented" placeholder.
"""

import os
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from visualizer.traffic import steady, burst_at_boundary, spike
from visualizer.simulate import simulate, bucket_by_second

from algorithms.fixed_window import FixedWindowLimiter
from algorithms.sliding_window_log import SlidingWindowLogLimiter
from algorithms.sliding_window_counter import SlidingWindowCounterLimiter
from algorithms.token_bucket import TokenBucketLimiter
from algorithms.leaky_bucket import LeakyBucketLimiter


LIMIT = 10
WINDOW = 10      # seconds
DURATION = 60    # seconds of simulation

ALGORITHMS = [
    ("Fixed Window",          FixedWindowLimiter),
    ("Sliding Window Log",    SlidingWindowLogLimiter),
    ("Sliding Window Ctr",    SlidingWindowCounterLimiter),
    ("Token Bucket",          TokenBucketLimiter),
    ("Leaky Bucket",          LeakyBucketLimiter),
]

TRAFFIC_PATTERNS = {
    "Steady (1.5x limit)": steady(rate_per_sec=LIMIT / WINDOW * 1.5, duration_sec=DURATION),
    "Boundary Burst":      burst_at_boundary(limit=LIMIT, window=WINDOW),
    "Traffic Spike":       spike(
        normal_rate=LIMIT / WINDOW * 0.5,
        spike_rate=LIMIT / WINDOW * 5,
        spike_start=20,
        spike_end=25,
        duration=DURATION,
    ),
}

COLORS = {
    "allowed": "#2ecc71",
    "denied":  "#e74c3c",
}

NOT_IMPL_COLOR = "#95a5a6"


def _not_impl_trace(name: str, x: list) -> go.Bar:
    return go.Bar(
        x=x,
        y=[0] * len(x),
        name=f"{name} (not implemented)",
        marker_color=NOT_IMPL_COLOR,
        showlegend=False,
    )


def build_comparison_chart() -> go.Figure:
    """
    Grid: rows = traffic patterns, cols = algorithms.
    Each cell shows a stacked bar of allowed (green) vs denied (red) per second.
    """
    n_rows = len(TRAFFIC_PATTERNS)
    n_cols = len(ALGORITHMS)
    seconds = list(range(DURATION))

    subplot_titles = [
        f"{algo_name}<br><sup>{pattern_name}</sup>"
        for pattern_name in TRAFFIC_PATTERNS
        for algo_name, _ in ALGORITHMS
    ]

    fig = make_subplots(
        rows=n_rows,
        cols=n_cols,
        subplot_titles=subplot_titles,
        shared_xaxes=False,
        vertical_spacing=0.12,
        horizontal_spacing=0.04,
    )

    for row_i, (pattern_name, requests) in enumerate(TRAFFIC_PATTERNS.items(), start=1):
        for col_i, (algo_name, algo_cls) in enumerate(ALGORITHMS, start=1):
            outcomes = simulate(
                algo_cls,
                {"limit": LIMIT, "window_seconds": WINDOW},
                requests,
            )

            show_legend = (row_i == 1 and col_i == 1)

            if not outcomes:
                fig.add_trace(
                    go.Bar(
                        x=seconds,
                        y=[0] * DURATION,
                        name="not implemented",
                        marker_color=NOT_IMPL_COLOR,
                        showlegend=show_legend,
                        hovertemplate=f"{algo_name}: not implemented yet<extra></extra>",
                    ),
                    row=row_i, col=col_i,
                )
                continue

            allowed, denied = bucket_by_second(outcomes, DURATION)

            fig.add_trace(
                go.Bar(
                    x=seconds, y=allowed,
                    name="allowed",
                    marker_color=COLORS["allowed"],
                    showlegend=show_legend,
                    hovertemplate="t=%{x}s  allowed=%{y}<extra></extra>",
                ),
                row=row_i, col=col_i,
            )
            fig.add_trace(
                go.Bar(
                    x=seconds, y=denied,
                    name="denied (429)",
                    marker_color=COLORS["denied"],
                    showlegend=show_legend,
                    hovertemplate="t=%{x}s  denied=%{y}<extra></extra>",
                ),
                row=row_i, col=col_i,
            )

    fig.update_layout(
        barmode="stack",
        title_text=(
            f"Rate Limiter Algorithm Comparison  "
            f"(limit={LIMIT} req / {WINDOW}s window)"
        ),
        title_font_size=18,
        height=280 * n_rows + 120,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
        ),
        plot_bgcolor="#1e1e2e",
        paper_bgcolor="#13131a",
        font_color="#cdd6f4",
    )
    fig.update_xaxes(title_text="second", showgrid=False)
    fig.update_yaxes(title_text="requests", showgrid=True, gridcolor="#313244")

    return fig


def build_state_chart() -> go.Figure:
    """
    Shows internal state over time for Token Bucket and Leaky Bucket
    under the steady traffic pattern — lets you see token level / water level evolving.
    """
    from storage.memory_store import MemoryStore
    from unittest.mock import patch
    import json

    requests = steady(rate_per_sec=LIMIT / WINDOW * 1.2, duration_sec=DURATION)
    kwargs = {"limit": LIMIT, "window_seconds": WINDOW}

    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=["Token Bucket — token level", "Leaky Bucket — water level"],
    )

    for col_i, (label, algo_cls, state_key, prefix) in enumerate([
        ("Token Bucket", TokenBucketLimiter, "tokens", "tb"),
        ("Leaky Bucket", LeakyBucketLimiter, "level", "lb"),
    ], start=1):
        try:
            storage = MemoryStore()
            limiter = algo_cls(storage=storage, **kwargs)
        except NotImplementedError:
            fig.add_annotation(
                text=f"{label}: not implemented yet",
                xref="paper", yref="paper",
                x=0.25 if col_i == 1 else 0.75, y=0.5,
                showarrow=False, font_size=14,
            )
            continue

        times, levels, colors = [], [], []
        for req in requests:
            try:
                with patch("time.time", return_value=req.t):
                    result = limiter.is_allowed(req.key)

                raw = storage.get(f"{prefix}:{req.key}")
                if raw:
                    state = json.loads(raw)
                    level = state.get(state_key, 0)
                else:
                    level = 0

                times.append(req.t)
                levels.append(level)
                colors.append(COLORS["allowed"] if result.allowed else COLORS["denied"])
            except NotImplementedError:
                break

        if times:
            fig.add_trace(
                go.Scatter(
                    x=times, y=levels,
                    mode="markers+lines",
                    marker=dict(color=colors, size=5),
                    line=dict(color="#89b4fa", width=1),
                    name=label,
                    hovertemplate=f"t=%{{x:.1f}}s  {state_key}=%{{y:.2f}}<extra></extra>",
                ),
                row=1, col=col_i,
            )
            # capacity line
            fig.add_hline(
                y=LIMIT, line_dash="dash", line_color="#f38ba8",
                annotation_text="capacity", row=1, col=col_i,
            )

    fig.update_layout(
        title_text="Bucket State Over Time (steady traffic, 1.2× limit rate)",
        height=450,
        plot_bgcolor="#1e1e2e",
        paper_bgcolor="#13131a",
        font_color="#cdd6f4",
    )
    fig.update_xaxes(title_text="time (s)", showgrid=False)
    fig.update_yaxes(title_text="level / tokens", showgrid=True, gridcolor="#313244")

    return fig


def build_acceptance_rate_chart() -> go.Figure:
    """
    Single bar chart: for a fixed over-limit traffic pattern,
    compare what % of requests each algorithm accepts.
    Side-by-side makes the tradeoffs obvious at a glance.
    """
    requests = steady(rate_per_sec=LIMIT / WINDOW * 2, duration_sec=DURATION)
    kwargs = {"limit": LIMIT, "window_seconds": WINDOW}

    names, pct_allowed, pct_denied, colors_bar = [], [], [], []

    for algo_name, algo_cls in ALGORITHMS:
        outcomes = simulate(algo_cls, kwargs, requests)
        if not outcomes:
            names.append(algo_name)
            pct_allowed.append(0)
            pct_denied.append(0)
            colors_bar.append(NOT_IMPL_COLOR)
            continue

        total = len(outcomes)
        allowed = sum(1 for o in outcomes if o.allowed)
        names.append(algo_name)
        pct_allowed.append(round(100 * allowed / total, 1))
        pct_denied.append(round(100 * (total - allowed) / total, 1))
        colors_bar.append(COLORS["allowed"])

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Allowed", x=names, y=pct_allowed,
        marker_color=[COLORS["allowed"] if c != NOT_IMPL_COLOR else NOT_IMPL_COLOR for c in colors_bar],
        text=[f"{v}%" for v in pct_allowed], textposition="auto",
    ))
    fig.add_trace(go.Bar(
        name="Denied", x=names, y=pct_denied,
        marker_color=[COLORS["denied"] if c != NOT_IMPL_COLOR else NOT_IMPL_COLOR for c in colors_bar],
        text=[f"{v}%" for v in pct_denied], textposition="auto",
    ))

    expected_pct = round(100 * (LIMIT / WINDOW) / (LIMIT / WINDOW * 2), 1)
    fig.add_hline(
        y=expected_pct, line_dash="dot", line_color="#f9e2af",
        annotation_text=f"theoretical max ({expected_pct}%)",
    )

    fig.update_layout(
        barmode="stack",
        title_text=f"Acceptance Rate Under 2× Overload  (limit={LIMIT}/{WINDOW}s, traffic=2×)",
        height=420,
        plot_bgcolor="#1e1e2e",
        paper_bgcolor="#13131a",
        font_color="#cdd6f4",
        yaxis_title="% of requests",
        xaxis_title="algorithm",
    )
    return fig


def render_html() -> str:
    """Combine all charts into a single HTML report."""
    comparison = build_comparison_chart()
    state      = build_state_chart()
    acceptance = build_acceptance_rate_chart()

    html_parts = [
        "<html><head><meta charset='utf-8'>",
        "<title>myratelimiter — Algorithm Visualizer</title>",
        "<style>body{background:#13131a;color:#cdd6f4;font-family:monospace;margin:0;padding:20px}</style>",
        "</head><body>",
        "<h1 style='color:#cba6f7'>myratelimiter — Algorithm Visualizer</h1>",
        "<p>Grey bars = algorithm not implemented yet. Implement it and re-run to see the chart fill in.</p>",
        comparison.to_html(full_html=False, include_plotlyjs="cdn"),
        "<hr style='border-color:#313244;margin:40px 0'>",
        state.to_html(full_html=False, include_plotlyjs=False),
        "<hr style='border-color:#313244;margin:40px 0'>",
        acceptance.to_html(full_html=False, include_plotlyjs=False),
        "</body></html>",
    ]
    return "\n".join(html_parts)


if __name__ == "__main__":
    out_dir = os.path.join(os.path.dirname(__file__), "output")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "report.html")

    print("Simulating algorithms...")
    html = render_html()

    with open(out_path, "w") as f:
        f.write(html)

    print(f"Report written to: {out_path}")
    webbrowser.open(f"file://{os.path.abspath(out_path)}")
