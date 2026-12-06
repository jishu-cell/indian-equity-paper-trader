#!/usr/bin/env python3
"""
Real-Time Indian Share Market 15-Day Live Dashboard Web Server (http://127.0.0.1:8768).
- Polls /api/state every 2 seconds without page reload
- Displays Combined ₹7,00,000 KPI + 7 Separate ₹1,00,000 Strategy Accounts
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import equity_paper_trader as ep  # noqa: E402
import market_data as md  # noqa: E402
import portfolio_render as pr  # noqa: E402

REFRESH_LOCK = threading.Lock()


def safe_read_state() -> Dict[str, Any]:
    for _ in range(5):
        try:
            return json.loads(ep.STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            time.sleep(0.08)
    return ep.load_state(reset=False)


LIVE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Indian Share Market 15-Day Live Paper Portfolio</title>
<style>
  :root { --bg:#0b1120; --card:#111827; --border:#1f2937; --text:#e2e8f0; --muted:#94a3b8; --green:#22c55e; --red:#ef4444; --blue:#38bdf8; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); }
  .wrap { max-width:1320px; margin:0 auto; padding:20px; }
  .topbar { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; border-bottom:1px solid #1e293b; padding-bottom:14px; margin-bottom:18px; }
  .title { font-size:21px; font-weight:700; color:#f8fafc; display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  .live-dot { width:10px; height:10px; border-radius:50%; background:var(--green); box-shadow:0 0 8px var(--green); animation:pulse 1.5s infinite; display:inline-block; }
  @keyframes pulse { 0%,100%{opacity:1;transform:scale(1)} 50%{opacity:.45;transform:scale(1.25)} }
  .sub { font-size:12.5px; color:var(--muted); margin-top:4px; }
  .controls { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  .pill { background:#1e293b; color:var(--blue); padding:6px 12px; border-radius:999px; font-size:12px; font-weight:600; }
  .btn { background:#0ea5e9; color:#0b1120; border:none; padding:8px 15px; border-radius:8px; font-size:13px; font-weight:700; cursor:pointer; }
  .btn:hover { background:#38bdf8; }
  .grid4 { display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px; margin-bottom:16px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; }
  .acct-card { border-top:3px solid #38bdf8; }
  .kpi-label { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:0.05em; font-weight:700; }
  .big-num { font-size:21px; font-weight:700; margin:5px 0 3px; color:#f8fafc; }
  .pos { color:var(--green); }
  .neg { color:var(--red); }
  .side { padding:2px 7px; border-radius:4px; font-size:10.5px; font-weight:700; background:#1e3a8a; color:#93c5fd; }
  .section-hdr { display:flex; justify-content:space-between; align-items:center; margin:18px 0 10px; }
  h2 { font-size:15.5px; margin:0; color:#f1f5f9; }
  table { width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--border); border-radius:10px; overflow:hidden; font-size:13px; }
  th, td { padding:10px 12px; text-align:left; border-bottom:1px solid #1e293b; }
  th { background:#0f172a; color:var(--muted); font-size:11px; text-transform:uppercase; }
  .pnl-box { display:inline-block; padding:5px 10px; border-radius:7px; font-weight:700; text-align:right; min-width:105px; }
  .pnl-pos { background:#052e16; border:1px solid #166534; color:var(--green); }
  .pnl-neg { background:#450a0a; border:1px solid #991b1b; color:var(--red); }
  ul.logs { margin:0; padding-left:18px; font-size:12.5px; color:#cbd5e1; line-height:1.6; max-height:240px; overflow-y:auto; }
  svg { width:100%; height:auto; display:block; }
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div>
      <div class="title"><span class="live-dot"></span> Indian Share Market 15-Day Paper Portfolio (7 × ₹1,00,000) <span class="pill" id="dayBadge">DAY 1/15</span></div>
      <div class="sub" id="metaLine">Connecting to live feed...</div>
    </div>
    <div class="controls">
      <span class="pill" id="regimeBadge">REGIME</span>
      <button class="btn" id="refreshBtn" onclick="forceRefresh()">🔄 Refresh Live Now</button>
    </div>
  </div>
  <div class="grid4" id="kpiRow"></div>
  <div class="section-hdr"><h2>7 Strategy Accounts (₹1,00,000 Each = ₹7,00,000)</h2></div>
  <div class="grid4" id="acctRow"></div>
  <div class="card" style="margin-bottom:18px;" id="chartBox"></div>
  <div class="section-hdr"><h2 id="openHdr">Active Open Positions</h2></div>
  <table>
    <thead><tr><th>Account &amp; Instrument</th><th>Qty &amp; Margin</th><th>Entry</th><th>Live</th><th>SL / T1 / T2</th><th>Unrealized P&amp;L</th></tr></thead>
    <tbody id="openBody"></tbody>
  </table>
  <div class="section-hdr"><h2 id="closedHdr">Closed Trades History</h2></div>
  <table>
    <thead><tr><th>Account</th><th>Instrument &amp; Side</th><th>Entry → Exit</th><th>Reason</th><th>Fees</th><th>Net P&amp;L</th><th>Closed At</th></tr></thead>
    <tbody id="closedBody"></tbody>
  </table>
  <div class="section-hdr"><h2>Risk Manager &amp; Decision Log</h2></div>
  <div class="card"><ul class="logs" id="logList"></ul></div>
</div>
<script>
function fmtInr(v){ const s = v < 0 ? '-' : ''; return s + '₹' + Math.abs(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}); }
function fmtSigned(v){ if(v>0) return '+₹'+v.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}); if(v<0) return '-₹'+Math.abs(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}); return '₹0.00'; }
function render(d){
  const st = d.state;
  const net = st.equity - st.starting_capital;
  const pct = (net / st.starting_capital) * 100;
  const wr = (st.wins + st.losses) ? (st.wins / (st.wins + st.losses) * 100) : 0;
  document.getElementById('dayBadge').textContent = `DAY ${st.day_number}/${st.duration_days}`;
  document.getElementById('regimeBadge').textContent = st.shock_mode ? 'SHOCK MODE' : 'NORMAL REGIME';
  document.getElementById('metaLine').textContent = `Updated: ${st.last_updated_ist} | Campaign: ${st.start_date_ist} → ${st.end_date_ist} | ${st.macro_regime}`;
  document.getElementById('kpiRow').innerHTML = `
    <div class="card"><div class="kpi-label">Combined Equity</div><div class="big-num">${fmtInr(st.equity)}</div><div class="sub">Start: ${fmtInr(st.starting_capital)}</div></div>
    <div class="card"><div class="kpi-label">Total Net P&amp;L</div><div class="big-num ${net>=0?'pos':'neg'}">${fmtSigned(net)}</div><div class="sub ${net>=0?'pos':'neg'}">${pct>=0?'+':''}${pct.toFixed(2)}%</div></div>
    <div class="card"><div class="kpi-label">Free Cash / Margin</div><div class="big-num">${fmtInr(st.cash_inr)}</div><div class="sub">Margin: ${fmtInr(st.margin_used_inr)} | Fees: ${fmtInr(st.total_fees_inr)}</div></div>
    <div class="card"><div class="kpi-label">Win Rate / Max DD</div><div class="big-num" style="color:#38bdf8">${wr.toFixed(1)}% (${st.wins}W/${st.losses}L)</div><div class="sub">Max Drawdown: ${st.max_drawdown_pct.toFixed(2)}%</div></div>`;
  document.getElementById('acctRow').innerHTML = Object.entries(st.accounts).map(([k,a])=>{
    const an = a.equity - a.starting_capital, ap = (an / a.starting_capital) * 100;
    return `<div class="card acct-card"><div class="kpi-label">${k}</div><div class="big-num">${fmtInr(a.equity)}</div><div class="${an>=0?'pos':'neg'}" style="font-weight:700;font-size:13px;">${fmtSigned(an)} (${ap>=0?'+':''}${ap.toFixed(2)}%)</div><div class="sub">Cash: ${fmtInr(a.cash_inr)} | W/L: ${a.wins}/${a.losses}</div></div>`;
  }).join('');
  document.getElementById('chartBox').innerHTML = d.chart_svg;
  const opens = st.open_trades || [];
  document.getElementById('openHdr').textContent = `Active Open Positions (${opens.length})`;
  document.getElementById('openBody').innerHTML = opens.length ? opens.map(t=>`<tr><td><b>${t.account}</b><br><span class="sub">${t.instrument}</span> <span class="side">${t.side}</span></td><td>x${t.remaining_qty}<br><span class="sub">${fmtInr(t.margin_locked_inr)}</span></td><td>${t.entry_price.toFixed(2)}</td><td><b>${(t.live_price||t.entry_price).toFixed(2)}</b></td><td>${t.sl_price.toFixed(2)} / ${t.t1_price.toFixed(2)} / ${t.t2_price.toFixed(2)}</td><td><div class="pnl-box ${t.unrealized_pnl_inr>=0?'pnl-pos':'pnl-neg'}">${fmtSigned(t.unrealized_pnl_inr)}</div></td></tr>`).join('') : '<tr><td colspan="6" class="sub">No open positions — auto-trades open immediately on NSE market hours (Mon–Fri 09:15–15:30 IST).</td></tr>';
  const closed = (st.closed_trades || []).slice(-15).reverse();
  document.getElementById('closedHdr').textContent = `Closed Trades History (${(st.closed_trades||[]).length})`;
  document.getElementById('closedBody').innerHTML = closed.length ? closed.map(c=>`<tr><td><b>${c.account}</b></td><td>${c.instrument} <span class="side">${c.side}</span></td><td>${c.entry_price.toFixed(2)} → ${c.exit_price.toFixed(2)}</td><td><code>${c.exit_reason}</code></td><td>${fmtInr(c.fees_inr)}</td><td class="${c.net_pnl_inr>=0?'pos':'neg'}"><b>${fmtSigned(c.net_pnl_inr)}</b></td><td class="sub">${c.closed_at_ist}</td></tr>`).join('') : '<tr><td colspan="7" class="sub">No closed trades yet.</td></tr>';
  document.getElementById('logList').innerHTML = (st.decision_logs || []).slice().reverse().map(l=>`<li><b>[${l.time_ist}]</b> ${l.message}</li>`).join('');
}
async function poll(){ try{ const r = await fetch('/api/state',{cache:'no-store'}); if(r.ok) render(await r.json()); }catch(e){} }
async function forceRefresh(){ const b = document.getElementById('refreshBtn'); b.disabled=true; b.textContent='Refreshing...'; try{ const r = await fetch('/api/refresh',{method:'POST'}); if(r.ok) render(await r.json()); }finally{ b.disabled=false; b.textContent='🔄 Refresh Live Now'; } }
poll(); setInterval(poll, 2000);
</script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, code: int, ctype: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/api/state"):
            st = safe_read_state()
            svg = pr.build_svg_equity_chart(st.get("equity_history", []), st["starting_capital"], inline=True)
            self._send(200, "application/json; charset=utf-8", json.dumps({"state": st, "chart_svg": svg}).encode("utf-8"))
        else:
            self._send(200, "text/html; charset=utf-8", LIVE_HTML.encode("utf-8"))

    def do_POST(self) -> None:
        if self.path.startswith("/api/refresh"):
            with REFRESH_LOCK:
                st = ep.load_state(reset=False)
                st = ep.evaluate_and_trade(st, allow_new_entries=md.is_nse_equity_open(md.now_ist()))
                svg = pr.build_svg_equity_chart(st.get("equity_history", []), st["starting_capital"], inline=True)
                self._send(200, "application/json; charset=utf-8", json.dumps({"state": st, "chart_svg": svg}).encode("utf-8"))
        else:
            self._send(404, "text/plain", b"Not Found")


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8768), Handler)
    print("Indian Share Market 15-Day Live Dashboard running on http://127.0.0.1:8768", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
