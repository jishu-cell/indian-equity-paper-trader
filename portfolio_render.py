#!/usr/bin/env python3
"""
Renders Dark-Mode HTML Portfolio (reports/portfolio.html), pure-SVG Banner,
7-Account Positions Board & Equity Curve, and root README.md
for the 15-Day Indian Share Market Paper Trader (7 x ₹1,00,000 = ₹7,00,000).
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict, List


def fmt_inr(val: float) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}₹{abs(val):,.2f}"


def fmt_signed_inr(val: float) -> str:
    if val > 0:
        return f"+₹{val:,.2f}"
    if val < 0:
        return f"-₹{abs(val):,.2f}"
    return "₹0.00"


def pnl_color(val: float) -> str:
    return "#22c55e" if val >= 0 else "#ef4444"


def build_svg_equity_chart(history: List[Dict[str, Any]], start_cap: float = 700000.0, inline: bool = True) -> str:
    pts = history[-60:] if len(history) >= 2 else (history + history if history else [{"equity": start_cap}])
    w, h, pad_l, pad_r, pad_t, pad_b = 920, 220, 86, 28, 34, 30
    vals = [p["equity"] for p in pts]
    lo = min(min(vals), start_cap) * 0.996
    hi = max(max(vals), start_cap) * 1.004
    if hi - lo < 1000:
        lo -= 500.0
        hi += 500.0

    xy = []
    n = len(vals)
    for idx, v in enumerate(vals):
        x = pad_l + (idx / max(n - 1, 1)) * (w - pad_l - pad_r)
        y = h - pad_b - ((v - lo) / (hi - lo)) * (h - pad_t - pad_b)
        xy.append((x, y))

    poly_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    area_pts = f"{xy[0][0]:.1f},{h-pad_b} {poly_pts} {xy[-1][0]:.1f},{h-pad_b}"
    base_y = h - pad_b - ((start_cap - lo) / (hi - lo)) * (h - pad_t - pad_b)
    last_val = vals[-1]
    line_col = "#22c55e" if last_val >= start_cap else "#ef4444"
    fill_col = "rgba(34,197,94,0.16)" if last_val >= start_cap else "rgba(239,68,68,0.16)"
    bg = "" if inline else f'<rect width="{w}" height="{h}" rx="12" fill="#0b1120" stroke="#1e293b"/>'
    xmlns = "" if inline else 'xmlns="http://www.w3.org/2000/svg" '

    return (
        f'<svg {xmlns}viewBox="0 0 {w} {h}" class="chart-svg">'
        f"{bg}"
        f'<text x="{pad_l}" y="20" fill="#e2e8f0" font-family="Segoe UI, Arial, sans-serif" font-size="13" font-weight="700">'
        f'INDIAN EQUITY 15-DAY CURVE  |  Current: {html.escape(fmt_inr(last_val))}  |  Min: {html.escape(fmt_inr(min(vals)))}  |  Max: {html.escape(fmt_inr(max(vals)))}</text>'
        f'<line x1="{pad_l}" y1="{base_y:.1f}" x2="{w-pad_r}" y2="{base_y:.1f}" stroke="#475569" stroke-dasharray="5 5" stroke-width="1.2"/>'
        f'<text x="8" y="{base_y+4:.1f}" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="10">₹7.00L</text>'
        f'<polygon fill="{fill_col}" points="{area_pts}"/>'
        f'<polyline fill="none" stroke="{line_col}" stroke-width="2.8" points="{poly_pts}"/>'
        f'<circle cx="{xy[-1][0]:.1f}" cy="{xy[-1][1]:.1f}" r="4.5" fill="{line_col}" stroke="#0b1120" stroke-width="1.5"/>'
        f"</svg>"
    )


def render_banner_svg(state: Dict[str, Any], out_path: Path) -> None:
    start = state["starting_capital"]
    eq = state["equity"]
    net = eq - start
    net_pct = (net / start) * 100.0 if start else 0.0
    col = pnl_color(net)
    wins = state.get("wins", 0)
    losses = state.get("losses", 0)
    wr = (wins / (wins + losses) * 100.0) if (wins + losses) else 0.0

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 170">'
        f'<rect width="920" height="170" rx="12" fill="#0b1120" stroke="#1e293b"/>'
        f'<text x="24" y="34" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="18" font-weight="700">'
        f'INDIAN SHARE MARKET 15-DAY PORTFOLIO (7 x ₹1,00,000) — DAY {state.get("day_number", 1)}/{state.get("duration_days", 15)}</text>'
        f'<text x="24" y="56" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="12">'
        f'Updated: {html.escape(state.get("last_updated_ist", ""))}  |  {html.escape(state.get("macro_regime", ""))}</text>'
        f'<rect x="24" y="74" width="205" height="76" rx="8" fill="#111827" stroke="#1f2937"/>'
        f'<text x="36" y="96" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700">TOTAL EQUITY</text>'
        f'<text x="36" y="126" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="700">{html.escape(fmt_inr(eq))}</text>'
        f'<rect x="245" y="74" width="205" height="76" rx="8" fill="#111827" stroke="#1f2937"/>'
        f'<text x="257" y="96" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700">NET P&amp;L</text>'
        f'<text x="257" y="124" fill="{col}" font-family="Segoe UI, Arial, sans-serif" font-size="20" font-weight="700">{html.escape(fmt_signed_inr(net))}</text>'
        f'<text x="257" y="142" fill="{col}" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="700">{net_pct:+.2f}%</text>'
        f'<rect x="466" y="74" width="210" height="76" rx="8" fill="#111827" stroke="#1f2937"/>'
        f'<text x="478" y="96" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700">FREE CASH / MARGIN</text>'
        f'<text x="478" y="122" fill="#e2e8f0" font-family="Segoe UI, Arial, sans-serif" font-size="17" font-weight="700">{html.escape(fmt_inr(state["cash_inr"]))}</text>'
        f'<text x="478" y="142" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">Margin: {html.escape(fmt_inr(state["margin_used_inr"]))}</text>'
        f'<rect x="692" y="74" width="204" height="76" rx="8" fill="#111827" stroke="#1f2937"/>'
        f'<text x="704" y="96" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700">WIN RATE / MAX DD</text>'
        f'<text x="704" y="124" fill="#38bdf8" font-family="Segoe UI, Arial, sans-serif" font-size="20" font-weight="700">{wr:.1f}% ({wins}W/{losses}L)</text>'
        f'<text x="704" y="142" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">Max DD: {state.get("max_drawdown_pct", 0.0):.2f}%</text>'
        f'</svg>'
    )
    out_path.write_text(svg, encoding="utf-8")


def render_positions_svg(state: Dict[str, Any], out_path: Path) -> None:
    opens = state.get("open_trades", [])
    rows_h = max(1, len(opens)) * 34 + 78
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 {rows_h}">',
        f'<rect width="920" height="{rows_h}" rx="12" fill="#0b1120" stroke="#1e293b"/>',
        f'<text x="20" y="28" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="14" font-weight="700">ACTIVE OPEN POSITIONS ({len(opens)})</text>',
        '<text x="20" y="50" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">ACCOUNT / INSTRUMENT</text>',
        '<text x="315" y="50" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">SIDE / QTY</text>',
        '<text x="455" y="50" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">ENTRY</text>',
        '<text x="580" y="50" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">LIVE</text>',
        '<text x="775" y="50" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11">UNREALIZED P&amp;L</text>',
    ]
    if not opens:
        parts.append(
            '<text x="20" y="80" fill="#64748b" font-family="Segoe UI, Arial, sans-serif" font-size="12">'
            'No open positions — bots auto-enter on NSE market open (Mon–Fri 09:15–15:30 IST).</text>'
        )
    else:
        for i, tr in enumerate(opens[:18]):
            y = 78 + i * 34
            upnl = tr.get("unrealized_pnl_inr", 0.0)
            col = pnl_color(upnl)
            parts.append(f'<text x="20" y="{y}" fill="#e2e8f0" font-family="Segoe UI, Arial, sans-serif" font-size="11.5" font-weight="600">{html.escape(tr["account"] + " | " + tr["instrument"])}</text>')
            parts.append(f'<text x="315" y="{y}" fill="#93c5fd" font-family="Segoe UI, Arial, sans-serif" font-size="11.5">{html.escape(tr["side"])} x{tr["remaining_qty"]}</text>')
            parts.append(f'<text x="455" y="{y}" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="11.5">{tr["entry_price"]:.2f}</text>')
            parts.append(f'<text x="580" y="{y}" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="11.5">{tr.get("live_price", tr["entry_price"]):.2f}</text>')
            parts.append(f'<text x="775" y="{y}" fill="{col}" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="700">{html.escape(fmt_signed_inr(upnl))}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def render_html(state: Dict[str, Any], out_path: Path) -> None:
    accts_html = []
    for name, a in state["accounts"].items():
        net = a["equity"] - a["starting_capital"]
        pct = (net / a["starting_capital"]) * 100.0 if a["starting_capital"] else 0.0
        col = "#22c55e" if net >= 0 else "#ef4444"
        accts_html.append(
            f'<div class="card"><h3>{html.escape(name)}</h3>'
            f'<div class="big">{html.escape(fmt_inr(a["equity"]))}</div>'
            f'<div style="color:{col};font-weight:700">{html.escape(fmt_signed_inr(net))} ({pct:+.2f}%)</div>'
            f'<div class="muted">Cash: {html.escape(fmt_inr(a["cash_inr"]))} | Margin: {html.escape(fmt_inr(a["margin_used_inr"]))}</div>'
            f'<div class="muted">W/L: {a["wins"]}/{a["losses"]} | Max DD: {a["max_drawdown_pct"]:.2f}%</div></div>'
        )
    svg_chart = build_svg_equity_chart(state.get("equity_history", []), state["starting_capital"], inline=True)
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><title>Indian Equity 15-Day Paper Portfolio</title>
<style>body{{background:#0b1120;color:#e2e8f0;font-family:Segoe UI,Arial,sans-serif;margin:0;padding:24px;}}
.wrap{{max-width:1280px;margin:0 auto;}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px;margin:16px 0;}}
.card{{background:#111827;border:1px solid #1f2937;border-radius:10px;padding:14px;}}
.big{{font-size:20px;font-weight:700;margin:6px 0;}}.muted{{color:#94a3b8;font-size:12px;margin-top:4px;}}
h1,h2,h3{{margin:0 0 8px;}}svg{{width:100%;height:auto;}}</style></head>
<body><div class="wrap">
<h1>Indian Share Market 15-Day Paper Portfolio (7 x ₹1,00,000 = ₹7,00,000)</h1>
<div class="muted">Updated: {html.escape(state.get("last_updated_ist",""))} | Day {state.get("day_number",1)}/{state.get("duration_days",15)} | {html.escape(state.get("macro_regime",""))}</div>
<div class="grid">{''.join(accts_html)}</div>
<div class="card">{svg_chart}</div>
</div></body></html>"""
    out_path.write_text(doc, encoding="utf-8")


def render_readme(state: Dict[str, Any], readme_path: Path) -> None:
    start = state["starting_capital"]
    eq = state["equity"]
    net = eq - start
    pct = (net / start) * 100.0 if start else 0.0
    emoji = "🟢" if net >= 0 else "🔴"
    sign = "+" if net >= 0 else "-"

    lines = [
        f"# Indian Share Market 15-Day Paper Portfolio (7 × ₹1,00,000 = ₹7,00,000)",
        "",
        f"[![Local Live 2s App](https://img.shields.io/badge/⚡_Local_Live_2s_App-22c55e?style=for-the-badge)](http://127.0.0.1:8768) "
        f"[![Campaign](https://img.shields.io/badge/📅_Day_{state.get('day_number',1)}_of_{state.get('duration_days',15)}-0ea5e9?style=for-the-badge)](#)",
        "",
        "![Live Portfolio Summary](./reports/portfolio_banner.svg)",
        "",
        "![Active Open Positions](./reports/positions_board.svg)",
        "",
        "![Portfolio Equity Curve](./reports/equity_chart.svg)",
        "",
        f"- **Updated:** `{state.get('last_updated_ist','')}` | **Campaign:** `{state.get('start_date_ist')} → {state.get('end_date_ist')}` | **Macro:** `{state.get('macro_regime','')}`",
        f"- **Combined Portfolio:** `{fmt_inr(start)}` → **`{fmt_inr(eq)}`** ({emoji} **Net P&L:** `{fmt_signed_inr(net)}` / `{pct:+.2f}%` | **Fees & MTF Int:** `{fmt_inr(state.get('total_fees_inr', 0.0))}`)",
        "",
        "## Live Green/Red P&L Ticker",
        "```diff",
        f"{sign} TOTAL   | {fmt_inr(eq)} | Net P&L: {fmt_signed_inr(net)} ({pct:+.2f}%) | Cash: {fmt_inr(state['cash_inr'])} | Margin: {fmt_inr(state['margin_used_inr'])}",
        "```",
        "",
        "## 7 Strategy Accounts (₹1,00,000 Each)",
        "| Account / Trading Type | Capital | Equity | Net P&L | Free Cash | Margin Locked | W / L | Max DD |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, a in state["accounts"].items():
        anet = a["equity"] - a["starting_capital"]
        apct = (anet / a["starting_capital"]) * 100.0 if a["starting_capital"] else 0.0
        ae = "🟢" if anet >= 0 else "🔴"
        lines.append(
            f"| **{name}** | {fmt_inr(a['starting_capital'])} | {fmt_inr(a['equity'])} | {ae} **{fmt_signed_inr(anet)}** ({apct:+.2f}%) | "
            f"{fmt_inr(a['cash_inr'])} | {fmt_inr(a['margin_used_inr'])} | {a['wins']}W / {a['losses']}L | {a['max_drawdown_pct']:.2f}% |"
        )

    opens = state.get("open_trades", [])
    lines += [
        "",
        f"## Active Open Positions ({len(opens)})",
        "| Account | Instrument & Side | Qty & Margin | Entry | Live | SL / T1 / T2 | Unrealized P&L |",
        "| :--- | :--- | ---: | ---: | ---: | :--- | ---: |",
    ]
    if not opens:
        lines.append("| *None* | - | - | - | - | - | Waiting for NSE market hours |")
    else:
        for tr in opens:
            upnl = tr.get("unrealized_pnl_inr", 0.0)
            ue = "🟢" if upnl >= 0 else "🔴"
            lines.append(
                f"| **{tr['account']}** | {tr['instrument']} `{tr['side']}` | x{tr['remaining_qty']} ({fmt_inr(tr['margin_locked_inr'])}) | "
                f"{tr['entry_price']:.2f} | {tr.get('live_price', tr['entry_price']):.2f} | "
                f"{tr['sl_price']:.2f} / {tr['t1_price']:.2f} / {tr['t2_price']:.2f} | {ue} {fmt_signed_inr(upnl)} |"
            )

    closed = state.get("closed_trades", [])[-15:][::-1]
    lines += [
        "",
        f"## Recent Closed Trades ({len(state.get('closed_trades', []))})",
        "| Account | Instrument & Side | Entry → Exit | Reason | Fees | Net P&L | Closed At |",
        "| :--- | :--- | ---: | :--- | ---: | ---: | :--- |",
    ]
    if not closed:
        lines.append("| *None yet* | - | - | - | - | - | Waiting for exits |")
    else:
        for c in closed:
            ce = "🟢" if c["net_pnl_inr"] >= 0 else "🔴"
            lines.append(
                f"| **{c['account']}** | {c['instrument']} `{c['side']}` x{c['qty']} | {c['entry_price']:.2f} → {c['exit_price']:.2f} | "
                f"`{c['exit_reason']}` | {fmt_inr(c['fees_inr'])} | {ce} {fmt_signed_inr(c['net_pnl_inr'])} | {c['closed_at_ist']} |"
            )

    lines += ["", "## Risk Manager & Decision Log"]
    for lg in state.get("decision_logs", [])[-12:][::-1]:
        lines.append(f"- **[{lg['time_ist']}]** {lg['message']}")

    readme_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_all(state: Dict[str, Any], reports_dir: Path) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)
    render_banner_svg(state, reports_dir / "portfolio_banner.svg")
    render_positions_svg(state, reports_dir / "positions_board.svg")
    (reports_dir / "equity_chart.svg").write_text(
        build_svg_equity_chart(state.get("equity_history", []), state["starting_capital"], inline=False),
        encoding="utf-8",
    )
    render_html(state, reports_dir / "portfolio.html")
    render_readme(state, reports_dir.parent / "README.md")
