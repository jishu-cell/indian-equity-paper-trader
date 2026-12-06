#!/usr/bin/env python3
"""
Indian Share Market 15-Day Multi-Account Paper Trading Engine (7 x ₹1,00,000 = ₹7,00,000).
Accounts:
  1. INTRADAY_ORB   (₹1,00,000) - 09:15-09:45 IST ORB + VWAP (MIS 5x, square-off 15:15 IST)
  2. SCALP_15M      (₹1,00,000) - Fast 09:20-14:45 IST 15m Momentum Scalp (MIS 5x, square-off 15:15 IST)
  3. BTST           (₹1,00,000) - 14:45-15:25 IST Closing Momentum Entry, Next-Day Exit (CNC 1x)
  4. SWING_1H_1D    (₹1,00,000) - Multi-Day 1H+1D EMA20/50 Trend Swing with 3-Stage Alpha Trail (CNC 1x)
  5. POSITIONAL_MTF (₹1,00,000) - Positional Leaders with 2.5x MTF Leverage & 15% p.a. Interest Tracking
  6. FNO_OPTIONS    (₹1,00,000) - Defined-Risk NIFTY/BANKNIFTY/SENSEX Option Spreads (BS + Live VIX)
  7. ARBITRAGE_PAIR (₹1,00,000) - Market-Neutral NSE Pair Divergence / Basis Spread Capture

Includes Offline 15m Gap Catch-Up so SL/BE/Trail/TP/Square-Offs stay accurate even when PC is off.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent
STATE_FILE = ROOT_DIR / "state" / "portfolio_state.json"
REPORTS_DIR = ROOT_DIR / "reports"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import market_data as md  # noqa: E402
import portfolio_render as pr  # noqa: E402

ACCOUNT_NAMES = [
    "INTRADAY_ORB",
    "SCALP_15M",
    "BTST",
    "SWING_1H_1D",
    "POSITIONAL_MTF",
    "FNO_OPTIONS",
    "ARBITRAGE_PAIR",
]
STARTING_PER_ACCOUNT = 100_000.0
CAMPAIGN_DAYS = 15
MAX_MARGIN_UTIL = 0.70
BASE_RISK_PCT = 1.2
MAX_CONCURRENT_PER_ACCT = 2


def _new_account() -> Dict[str, Any]:
    return {
        "starting_capital": STARTING_PER_ACCOUNT,
        "equity": STARTING_PER_ACCOUNT,
        "cash_inr": STARTING_PER_ACCOUNT,
        "margin_used_inr": 0.0,
        "realized_pnl_inr": 0.0,
        "unrealized_pnl_inr": 0.0,
        "total_fees_inr": 0.0,
        "peak_equity": STARTING_PER_ACCOUNT,
        "max_drawdown_pct": 0.0,
        "wins": 0,
        "losses": 0,
    }


def new_initial_state() -> Dict[str, Any]:
    t = md.now_ist()
    t_str = md.fmt_ist(t)
    end_dt = t + dt.timedelta(days=CAMPAIGN_DAYS - 1)
    total_cap = STARTING_PER_ACCOUNT * len(ACCOUNT_NAMES)
    return {
        "started_at_ist": t_str,
        "start_date_ist": t.strftime("%Y-%m-%d"),
        "end_date_ist": end_dt.strftime("%Y-%m-%d"),
        "duration_days": CAMPAIGN_DAYS,
        "day_number": 1,
        "campaign_completed": False,
        "last_updated_ist": t_str,
        "last_updated_ts": int(t.timestamp()),
        "starting_capital": total_cap,
        "equity": total_cap,
        "cash_inr": total_cap,
        "margin_used_inr": 0.0,
        "realized_pnl_inr": 0.0,
        "unrealized_pnl_inr": 0.0,
        "total_fees_inr": 0.0,
        "peak_equity": total_cap,
        "max_drawdown_pct": 0.0,
        "wins": 0,
        "losses": 0,
        "macro_regime": "INITIALIZING",
        "shock_mode": False,
        "india_vix": 15.0,
        "accounts": {name: _new_account() for name in ACCOUNT_NAMES},
        "open_trades": [],
        "closed_trades": [],
        "equity_history": [{"time_ist": t_str, "equity": total_cap}],
        "decision_logs": [
            {
                "time_ist": t_str,
                "message": (
                    f"Initialized 15-Day Indian Share Market Paper Portfolio (7 x ₹1,00,000 = ₹7,00,000) "
                    f"from {t.strftime('%Y-%m-%d')} to {end_dt.strftime('%Y-%m-%d')}."
                ),
            }
        ],
    }


def load_state(reset: bool = False) -> Dict[str, Any]:
    if not reset and STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    st = new_initial_state()
    save_state(st)
    return st


def save_state(state: Dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE_FILE)


def add_log(state: Dict[str, Any], msg: str, t_str: str) -> None:
    logs = state.setdefault("decision_logs", [])
    if logs and logs[-1].get("message") == msg:
        logs[-1]["time_ist"] = t_str
        return
    logs.append({"time_ist": t_str, "message": msg})
    state["decision_logs"] = logs[-120:]


def _recalc_totals(state: Dict[str, Any], t_dt: dt.datetime) -> None:
    start_d = dt.date.fromisoformat(state["start_date_ist"])
    end_d = dt.date.fromisoformat(state["end_date_ist"])
    cur_d = t_dt.date()
    state["day_number"] = min(CAMPAIGN_DAYS, max(1, (cur_d - start_d).days + 1))
    state["campaign_completed"] = cur_d > end_d

    accts = state["accounts"]
    for name, a in accts.items():
        open_for_acct = [tr for tr in state["open_trades"] if tr["account"] == name]
        a["margin_used_inr"] = round(sum(tr["margin_locked_inr"] for tr in open_for_acct), 2)
        a["unrealized_pnl_inr"] = round(sum(tr["unrealized_pnl_inr"] for tr in open_for_acct), 2)
        a["equity"] = round(a["cash_inr"] + a["margin_used_inr"] + a["unrealized_pnl_inr"], 2)
        a["peak_equity"] = max(a["peak_equity"], a["equity"])
        if a["peak_equity"] > 0:
            dd = ((a["peak_equity"] - a["equity"]) / a["peak_equity"]) * 100.0
            a["max_drawdown_pct"] = round(max(a["max_drawdown_pct"], dd), 2)

    state["cash_inr"] = round(sum(a["cash_inr"] for a in accts.values()), 2)
    state["margin_used_inr"] = round(sum(a["margin_used_inr"] for a in accts.values()), 2)
    state["realized_pnl_inr"] = round(sum(a["realized_pnl_inr"] for a in accts.values()), 2)
    state["unrealized_pnl_inr"] = round(sum(a["unrealized_pnl_inr"] for a in accts.values()), 2)
    state["total_fees_inr"] = round(sum(a["total_fees_inr"] for a in accts.values()), 2)
    state["equity"] = round(sum(a["equity"] for a in accts.values()), 2)
    state["wins"] = sum(a["wins"] for a in accts.values())
    state["losses"] = sum(a["losses"] for a in accts.values())
    state["peak_equity"] = max(state["peak_equity"], state["equity"])
    if state["peak_equity"] > 0:
        dd_tot = ((state["peak_equity"] - state["equity"]) / state["peak_equity"]) * 100.0
        state["max_drawdown_pct"] = round(max(state["max_drawdown_pct"], dd_tot), 2)

    t_str = md.fmt_ist(t_dt)
    state["last_updated_ist"] = t_str
    state["last_updated_ts"] = int(t_dt.timestamp())
    hist = state.setdefault("equity_history", [])
    if not hist or hist[-1]["time_ist"] != t_str:
        hist.append({"time_ist": t_str, "equity": state["equity"]})
        state["equity_history"] = hist[-300:]


def _calc_trade_pnl(
    trade: Dict[str, Any],
    live_prices: Dict[str, float],
    eval_dt: dt.datetime,
    india_vix: float,
    qty_to_eval: int,
) -> tuple[float, float]:
    acct = trade["account"]
    if acct == "FNO_OPTIONS":
        spot = live_prices.get(trade["symbol"], trade["entry_spot"])
        curr_val = md.price_option_spread(trade["legs"], spot, eval_dt, india_vix)
        pnl = (curr_val - trade["entry_price"]) * trade["lot_size"] * qty_to_eval
        return round(pnl, 2), curr_val
    if acct == "ARBITRAGE_PAIR":
        pa = live_prices.get(trade["symbol"], trade["entry_price"])
        pb = live_prices.get(trade["pair_b"], trade["entry_b"])
        ratio = qty_to_eval / max(trade["remaining_qty"], 1)
        qa = trade["qty_a"] * ratio
        qb = trade["qty_b"] * ratio
        if trade["side"] == "LONG_SPREAD":
            pnl = qa * (pa - trade["entry_price"]) - qb * (pb - trade["entry_b"])
        else:
            pnl = qa * (trade["entry_price"] - pa) - qb * (trade["entry_b"] - pb)
        spread_mark = round((pa / max(pb, 0.01)) * 100.0, 2)
        return round(pnl, 2), spread_mark

    spot = live_prices.get(trade["symbol"], trade["entry_price"])
    diff = (spot - trade["entry_price"]) if trade["side"] == "LONG" else (trade["entry_price"] - spot)
    return round(diff * qty_to_eval, 2), spot


def _estimate_exit_fee(trade: Dict[str, Any], qty_to_close: int, exit_mark: float) -> float:
    acct = trade["account"]
    if acct == "FNO_OPTIONS":
        return round(25.0 + qty_to_close * 10.0, 2)
    if acct == "ARBITRAGE_PAIR":
        notional = trade["margin_locked_inr"] * (qty_to_close / max(trade["remaining_qty"], 1))
        return round(40.0 + notional * 0.0005, 2)
    notional = exit_mark * qty_to_close
    if acct in ("INTRADAY_ORB", "SCALP_15M"):
        return round(min(20.0, notional * 0.0003) + notional * 0.0003, 2)
    # Delivery (CNC / BTST / MTF) Sell STT 0.1% + DP ₹18
    return round(notional * 0.001 + 18.0, 2)


def _close_trade_qty(
    state: Dict[str, Any],
    trade: Dict[str, Any],
    live_prices: Dict[str, float],
    qty_to_close: int,
    reason: str,
    eval_dt: dt.datetime,
    india_vix: float,
    override_price: Optional[float] = None,
) -> None:
    acct = state["accounts"][trade["account"]]
    rem = trade["remaining_qty"]
    qty_to_close = min(rem, max(1, qty_to_close))

    if override_price is not None and trade["account"] not in ("FNO_OPTIONS", "ARBITRAGE_PAIR"):
        tmp_prices = dict(live_prices)
        tmp_prices[trade["symbol"]] = override_price
        gross_pnl, exit_mark = _calc_trade_pnl(trade, tmp_prices, eval_dt, india_vix, qty_to_close)
    else:
        gross_pnl, exit_mark = _calc_trade_pnl(trade, live_prices, eval_dt, india_vix, qty_to_close)

    exit_fee = _estimate_exit_fee(trade, qty_to_close, exit_mark)
    rel_margin = round(trade["margin_locked_inr"] * (qty_to_close / rem), 2)
    trade["margin_locked_inr"] = round(trade["margin_locked_inr"] - rel_margin, 2)
    if trade["account"] == "ARBITRAGE_PAIR":
        ratio = qty_to_close / rem
        trade["qty_a"] = round(trade["qty_a"] * (1.0 - ratio), 4)
        trade["qty_b"] = round(trade["qty_b"] * (1.0 - ratio), 4)
    trade["remaining_qty"] = rem - qty_to_close

    acct["cash_inr"] = round(acct["cash_inr"] + rel_margin + gross_pnl - exit_fee, 2)
    acct["realized_pnl_inr"] = round(acct["realized_pnl_inr"] + gross_pnl, 2)
    acct["total_fees_inr"] = round(acct["total_fees_inr"] + exit_fee, 2)

    net_pnl = round(gross_pnl - exit_fee, 2)
    if net_pnl > 0:
        acct["wins"] += 1
    elif net_pnl < 0:
        acct["losses"] += 1

    t_str = md.fmt_ist(eval_dt)
    state.setdefault("closed_trades", []).append(
        {
            "id": trade["id"],
            "account": trade["account"],
            "symbol": trade["symbol"],
            "instrument": trade["instrument"],
            "side": trade["side"],
            "qty": qty_to_close,
            "entry_price": trade["entry_price"],
            "exit_price": exit_mark,
            "exit_reason": reason,
            "fees_inr": exit_fee,
            "gross_pnl_inr": gross_pnl,
            "net_pnl_inr": net_pnl,
            "opened_at_ist": trade["opened_at_ist"],
            "closed_at_ist": t_str,
        }
    )
    state["closed_trades"] = state["closed_trades"][-150:]
    add_log(
        state,
        f"[{trade['account']}] CLOSED {trade['instrument']} {trade['side']} x{qty_to_close} ({reason}) | "
        f"{trade['entry_price']:.2f} -> {exit_mark:.2f} | Net: ₹{net_pnl:+,.2f}",
        t_str,
    )


def _accrue_mtf_interest(state: Dict[str, Any], eval_dt: dt.datetime) -> None:
    today_s = eval_dt.strftime("%Y-%m-%d")
    acct = state["accounts"]["POSITIONAL_MTF"]
    for tr in state.get("open_trades", []):
        if tr["account"] != "POSITIONAL_MTF":
            continue
        last_d = tr.get("last_interest_date", tr["opened_date_ist"])
        if today_s > last_d:
            days_elapsed = max(1, (dt.date.fromisoformat(today_s) - dt.date.fromisoformat(last_d)).days)
            borrowed = float(tr.get("borrowed_inr", 0.0)) * (tr["remaining_qty"] / max(tr["initial_qty"], 1))
            interest = round(borrowed * (0.15 / 365.0) * days_elapsed, 2)
            if interest > 0:
                acct["cash_inr"] = round(acct["cash_inr"] - interest, 2)
                acct["total_fees_inr"] = round(acct["total_fees_inr"] + interest, 2)
                tr["last_interest_date"] = today_s


def manage_open_trades(
    state: Dict[str, Any],
    live_prices: Dict[str, float],
    eval_dt: dt.datetime,
    india_vix: float,
    high_prices: Optional[Dict[str, float]] = None,
    low_prices: Optional[Dict[str, float]] = None,
) -> None:
    if not state.get("open_trades"):
        return

    _accrue_mtf_interest(state, eval_dt)
    t_str = md.fmt_ist(eval_dt)
    hm_ist = eval_dt.hour * 60 + eval_dt.minute
    is_trading_day = (eval_dt.weekday() < 5) and not md.is_nse_holiday(eval_dt)
    is_eod_cutoff = is_trading_day and (hm_ist >= 15 * 60 + 15)
    today_s = eval_dt.strftime("%Y-%m-%d")
    shock_mode = state.get("shock_mode", False)

    still_open: List[Dict[str, Any]] = []
    for tr in state["open_trades"]:
        sym = tr["symbol"]
        spot = live_prices.get(sym)
        if not spot:
            still_open.append(tr)
            continue

        hi = (high_prices or {}).get(sym, spot)
        lo = (low_prices or {}).get(sym, spot)

        # Intraday auto square-off at 15:15 IST
        if tr["account"] in ("INTRADAY_ORB", "SCALP_15M") and is_eod_cutoff and today_s >= tr["opened_date_ist"]:
            _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "EOD_SQUARE_OFF_1515", eval_dt, india_vix)
            continue

        # BTST next-day forced square-off by 15:15 IST
        if tr["account"] == "BTST" and is_eod_cutoff and today_s > tr["opened_date_ist"]:
            _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "BTST_NEXT_DAY_EXIT", eval_dt, india_vix)
            continue

        if tr["account"] == "FNO_OPTIONS":
            curr_val = md.price_option_spread(tr["legs"], spot, eval_dt, india_vix)
            tr["live_price"] = curr_val
            tr["live_spot"] = spot
            tr["unrealized_pnl_inr"] = round((curr_val - tr["entry_price"]) * tr["lot_size"] * tr["remaining_qty"], 2)
            if eval_dt.timestamp() >= tr["expiry_ts"]:
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "OPTION_EXPIRY", eval_dt, india_vix)
                continue
            if curr_val <= tr["sl_price"]:
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "STOP_LOSS", eval_dt, india_vix)
                continue
            if not tr.get("t1_hit") and curr_val >= tr["t1_price"] and tr["remaining_qty"] >= 2:
                half = tr["remaining_qty"] // 2
                _close_trade_qty(state, tr, live_prices, half, "TARGET_1_PARTIAL", eval_dt, india_vix)
                tr["t1_hit"] = True
                tr["sl_price"] = max(tr["sl_price"], tr["entry_price"])
                tr["breakeven_armed"] = True
            if tr["remaining_qty"] > 0 and curr_val >= tr["t2_price"]:
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "TARGET_2", eval_dt, india_vix)
                continue
            if tr["remaining_qty"] > 0:
                still_open.append(tr)
            continue

        if tr["account"] == "ARBITRAGE_PAIR":
            pb = live_prices.get(tr["pair_b"])
            if not pb:
                still_open.append(tr)
                continue
            upnl, spread_mark = _calc_trade_pnl(tr, live_prices, eval_dt, india_vix, tr["remaining_qty"])
            tr["live_price"] = spread_mark
            tr["unrealized_pnl_inr"] = upnl
            if tr["side"] == "LONG_SPREAD":
                if spread_mark <= tr["sl_price"]:
                    _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "PAIR_SL", eval_dt, india_vix)
                    continue
                if spread_mark >= tr["t2_price"]:
                    _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "PAIR_TARGET", eval_dt, india_vix)
                    continue
            else:
                if spread_mark >= tr["sl_price"]:
                    _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "PAIR_SL", eval_dt, india_vix)
                    continue
                if spread_mark <= tr["t2_price"]:
                    _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "PAIR_TARGET", eval_dt, india_vix)
                    continue
            still_open.append(tr)
            continue

        # Linear Equity Trades (INTRADAY_ORB, SCALP_15M, BTST, SWING_1H_1D, POSITIONAL_MTF)
        tr["live_price"] = spot
        sl_dist = abs(tr["entry_price"] - tr["initial_sl"])
        side = tr["side"]

        if side == "LONG":
            if lo <= tr["sl_price"]:
                reason = "BREAKEVEN_STOP" if tr.get("breakeven_armed") and not tr.get("t1_hit") else ("TRAIL_STOP" if tr.get("t1_hit") else "STOP_LOSS")
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], reason, eval_dt, india_vix, override_price=tr["sl_price"])
                continue
            be_trigger = tr["entry_price"] + sl_dist * (0.85 if shock_mode else 1.0)
            if not tr.get("breakeven_armed") and hi >= be_trigger:
                tr["sl_price"] = max(tr["sl_price"], tr["entry_price"])
                tr["breakeven_armed"] = True
                add_log(state, f"[{tr['account']}] {sym} LONG armed Breakeven SL @ {tr['sl_price']:.2f}", t_str)
            if not tr.get("t1_hit") and hi >= tr["t1_price"]:
                tr["t1_hit"] = True
                tr["sl_price"] = max(tr["sl_price"], tr["entry_price"])
                tr["breakeven_armed"] = True
                if tr["remaining_qty"] >= 2:
                    half = tr["remaining_qty"] // 2
                    _close_trade_qty(state, tr, live_prices, half, "TARGET_1_PARTIAL", eval_dt, india_vix, override_price=tr["t1_price"])
            if tr.get("t1_hit") and tr["remaining_qty"] > 0:
                trail = md.tick_round(spot - tr["atr_trail_dist"], 0.05)
                tr["sl_price"] = max(tr["sl_price"], trail)
            if tr["remaining_qty"] > 0 and hi >= tr["t2_price"]:
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "TARGET_2", eval_dt, india_vix, override_price=tr["t2_price"])
                continue
        else:
            if hi >= tr["sl_price"]:
                reason = "BREAKEVEN_STOP" if tr.get("breakeven_armed") and not tr.get("t1_hit") else ("TRAIL_STOP" if tr.get("t1_hit") else "STOP_LOSS")
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], reason, eval_dt, india_vix, override_price=tr["sl_price"])
                continue
            be_trigger = tr["entry_price"] - sl_dist * (0.85 if shock_mode else 1.0)
            if not tr.get("breakeven_armed") and lo <= be_trigger:
                tr["sl_price"] = min(tr["sl_price"], tr["entry_price"])
                tr["breakeven_armed"] = True
                add_log(state, f"[{tr['account']}] {sym} SHORT armed Breakeven SL @ {tr['sl_price']:.2f}", t_str)
            if not tr.get("t1_hit") and lo <= tr["t1_price"]:
                tr["t1_hit"] = True
                tr["sl_price"] = min(tr["sl_price"], tr["entry_price"])
                tr["breakeven_armed"] = True
                if tr["remaining_qty"] >= 2:
                    half = tr["remaining_qty"] // 2
                    _close_trade_qty(state, tr, live_prices, half, "TARGET_1_PARTIAL", eval_dt, india_vix, override_price=tr["t1_price"])
            if tr.get("t1_hit") and tr["remaining_qty"] > 0:
                trail = md.tick_round(spot + tr["atr_trail_dist"], 0.05)
                tr["sl_price"] = min(tr["sl_price"], trail)
            if tr["remaining_qty"] > 0 and lo <= tr["t2_price"]:
                _close_trade_qty(state, tr, live_prices, tr["remaining_qty"], "TARGET_2", eval_dt, india_vix, override_price=tr["t2_price"])
                continue

        if tr["remaining_qty"] > 0:
            upnl, _ = _calc_trade_pnl(tr, live_prices, eval_dt, india_vix, tr["remaining_qty"])
            tr["unrealized_pnl_inr"] = upnl
            still_open.append(tr)

    state["open_trades"] = still_open


def catch_up_missed_candles(state: Dict[str, Any], india_vix: float) -> None:
    """Replays missed 15m candles if the PC was off or between cloud runs."""
    if not state.get("open_trades"):
        return
    last_ts = int(state.get("last_updated_ts") or 0)
    now_ts = int(md.now_ist().timestamp())
    if now_ts - last_ts < 900:
        return

    syms_needed = set()
    for tr in state["open_trades"]:
        syms_needed.add(tr["symbol"])
        if tr.get("pair_b"):
            syms_needed.add(tr["pair_b"])

    candles_by_sym: Dict[str, List[Dict[str, Any]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, len(syms_needed))) as pool:
        futs = {}
        for s in syms_needed:
            yh = md.INDEX_SPECS[s]["yahoo"] if s in md.INDEX_SPECS else md.EQUITY_UNIVERSE[s]["yahoo"]
            futs[s] = pool.submit(md.fetch_yahoo_chart, yh, "15m", "1mo")
        for s, f in futs.items():
            d = f.result()
            candles_by_sym[s] = [c for c in d.get("candles", []) if last_ts < c["ts"] <= now_ts]

    all_ts = sorted({c["ts"] for clist in candles_by_sym.values() for c in clist})
    if not all_ts:
        return

    lookup = {s: {c["ts"]: c for c in clist} for s, clist in candles_by_sym.items()}
    replayed = 0
    for ts in all_ts:
        if not state.get("open_trades"):
            break
        eval_dt = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).astimezone(md.IST)
        spots, highs, lows = {}, {}, {}
        for s in syms_needed:
            bar = lookup[s].get(ts)
            if bar:
                spots[s] = md.tick_round(bar["close"], 0.05)
                highs[s] = md.tick_round(bar["high"], 0.05)
                lows[s] = md.tick_round(bar["low"], 0.05)
        if spots:
            manage_open_trades(state, spots, eval_dt, india_vix, highs, lows)
            replayed += 1
    if replayed:
        add_log(state, f"OFFLINE CATCH-UP: Replayed {replayed} missed 15m bars cleanly.", md.fmt_ist(md.now_ist()))


def _next_trade_id(state: Dict[str, Any], prefix: str) -> str:
    n = len(state.get("open_trades", [])) + len(state.get("closed_trades", [])) + 1
    return f"{prefix}-{n:04d}"


def _open_equity_trade(
    state: Dict[str, Any],
    account_name: str,
    symbol: str,
    side: str,
    entry: float,
    sl_dist: float,
    atr_trail_dist: float,
    rr2: float,
    leverage: float,
    reason: str,
    t_dt: dt.datetime,
) -> bool:
    acct = state["accounts"][account_name]
    open_for_acct = [tr for tr in state["open_trades"] if tr["account"] == account_name]
    if len(open_for_acct) >= MAX_CONCURRENT_PER_ACCT or any(tr["symbol"] == symbol for tr in open_for_acct):
        return False

    risk_pct = BASE_RISK_PCT * (0.6 if state.get("shock_mode") else 1.0)
    max_risk_inr = acct["equity"] * (risk_pct / 100.0)
    usable_margin = max(0.0, (acct["equity"] * MAX_MARGIN_UTIL) - acct["margin_used_inr"])
    max_cash = min(usable_margin, acct["cash_inr"] * 0.90)

    qty_by_risk = math.floor(max_risk_inr / max(sl_dist, 0.5))
    margin_per_share = entry / leverage
    qty_by_margin = math.floor(max_cash / max(margin_per_share, 1.0))
    qty = min(qty_by_risk, qty_by_margin)
    if qty < 2:
        return False

    margin_locked = round(qty * margin_per_share, 2)
    notional = qty * entry
    entry_fee = round(min(20.0, notional * 0.0003) + notional * (0.00004 if leverage > 2.6 else 0.00115), 2)
    if acct["cash_inr"] < margin_locked + entry_fee:
        return False

    sl = md.tick_round(entry - sl_dist if side == "LONG" else entry + sl_dist, 0.05)
    t1 = md.tick_round(entry + 1.5 * sl_dist if side == "LONG" else entry - 1.5 * sl_dist, 0.05)
    t2 = md.tick_round(entry + rr2 * sl_dist if side == "LONG" else entry - rr2 * sl_dist, 0.05)

    acct["cash_inr"] = round(acct["cash_inr"] - margin_locked - entry_fee, 2)
    acct["total_fees_inr"] = round(acct["total_fees_inr"] + entry_fee, 2)
    borrowed = round(max(0.0, notional - margin_locked), 2) if account_name == "POSITIONAL_MTF" else 0.0

    t_str = md.fmt_ist(t_dt)
    tr = {
        "id": _next_trade_id(state, account_name[:3]),
        "account": account_name,
        "symbol": symbol,
        "instrument": f"{symbol} ({'MIS 5x' if leverage >= 4 else ('MTF 2.5x' if leverage > 1 else 'CNC')})",
        "side": side,
        "initial_qty": qty,
        "remaining_qty": qty,
        "entry_price": entry,
        "live_price": entry,
        "initial_sl": sl,
        "sl_price": sl,
        "t1_price": t1,
        "t2_price": t2,
        "atr_trail_dist": atr_trail_dist,
        "margin_locked_inr": margin_locked,
        "borrowed_inr": borrowed,
        "last_interest_date": t_dt.strftime("%Y-%m-%d"),
        "unrealized_pnl_inr": 0.0,
        "t1_hit": False,
        "breakeven_armed": False,
        "reason": reason,
        "opened_at_ist": t_str,
        "opened_date_ist": t_dt.strftime("%Y-%m-%d"),
    }
    state["open_trades"].append(tr)
    add_log(
        state,
        f"[{account_name}] OPENED {symbol} {side} x{qty} @ {entry:.2f} | SL {sl:.2f} | T1 {t1:.2f} | T2 {t2:.2f} ({reason})",
        t_str,
    )
    return True


def _open_option_spread(
    state: Dict[str, Any],
    symbol: str,
    bias: str,
    spot: float,
    india_vix: float,
    t_dt: dt.datetime,
) -> bool:
    acct = state["accounts"]["FNO_OPTIONS"]
    open_for_acct = [tr for tr in state["open_trades"] if tr["account"] == "FNO_OPTIONS"]
    if len(open_for_acct) >= MAX_CONCURRENT_PER_ACCT or any(tr["symbol"] == symbol for tr in open_for_acct):
        return False

    spec = md.INDEX_SPECS[symbol]
    step = spec["step"]
    lot_size = spec["lot_size"]
    dte = 5.0
    exp_ts = int((t_dt + dt.timedelta(days=dte)).timestamp())
    atm = md.round_strike(spot, step)
    wing = max(step * 2, md.round_strike(spot * (india_vix / 100.0) * math.sqrt(dte / 365.0), step))

    if bias == "LONG":
        k1, k2 = atm, atm + wing
        legs = [
            {"side": "BUY", "type": "CE", "strike": k1, "expiry_ts": exp_ts},
            {"side": "SELL", "type": "CE", "strike": k2, "expiry_ts": exp_ts},
        ]
        strat = f"{symbol} Bull Call {int(k1)}/{int(k2)} CE"
    elif bias == "SHORT":
        k1, k2 = atm, atm - wing
        legs = [
            {"side": "BUY", "type": "PE", "strike": k1, "expiry_ts": exp_ts},
            {"side": "SELL", "type": "PE", "strike": k2, "expiry_ts": exp_ts},
        ]
        strat = f"{symbol} Bear Put {int(k1)}/{int(k2)} PE"
    else:
        return False

    net_debit = md.price_option_spread(legs, spot, t_dt, india_vix)
    if net_debit <= 5.0:
        return False

    # Position size by strict 2% capital risk budget
    max_risk = acct["equity"] * 0.025
    cost_per_lot = net_debit * lot_size
    lots = min(2, max(1, int(max_risk // max(cost_per_lot * 0.45, 1.0))))
    margin_locked = round(cost_per_lot * lots, 2)
    entry_fee = round(25.0 + lots * 10.0, 2)
    if acct["cash_inr"] < margin_locked + entry_fee or margin_locked > acct["equity"] * 0.45:
        return False

    sl_val = round(net_debit * 0.55, 2)
    t1_val = round(net_debit * 1.45, 2)
    t2_val = round(net_debit * 1.95, 2)

    acct["cash_inr"] = round(acct["cash_inr"] - margin_locked - entry_fee, 2)
    acct["total_fees_inr"] = round(acct["total_fees_inr"] + entry_fee, 2)
    t_str = md.fmt_ist(t_dt)
    tr = {
        "id": _next_trade_id(state, "OPT"),
        "account": "FNO_OPTIONS",
        "symbol": symbol,
        "instrument": strat,
        "side": "DEBIT_SPREAD",
        "lot_size": lot_size,
        "legs": legs,
        "expiry_ts": exp_ts,
        "initial_qty": lots,
        "remaining_qty": lots,
        "entry_price": net_debit,
        "entry_spot": spot,
        "live_price": net_debit,
        "live_spot": spot,
        "sl_price": sl_val,
        "t1_price": t1_val,
        "t2_price": t2_val,
        "margin_locked_inr": margin_locked,
        "unrealized_pnl_inr": 0.0,
        "t1_hit": False,
        "breakeven_armed": False,
        "opened_at_ist": t_str,
        "opened_date_ist": t_dt.strftime("%Y-%m-%d"),
    }
    state["open_trades"].append(tr)
    add_log(state, f"[FNO_OPTIONS] OPENED {strat} x{lots} lots @ ₹{net_debit:.2f} | Margin ₹{margin_locked:,.0f}", t_str)
    return True


def _open_pair_trade(
    state: Dict[str, Any],
    sym_a: str,
    sym_b: str,
    label: str,
    side: str,
    pa: float,
    pb: float,
    t_dt: dt.datetime,
) -> bool:
    acct = state["accounts"]["ARBITRAGE_PAIR"]
    open_for_acct = [tr for tr in state["open_trades"] if tr["account"] == "ARBITRAGE_PAIR"]
    if len(open_for_acct) >= MAX_CONCURRENT_PER_ACCT or any(tr["symbol"] == sym_a for tr in open_for_acct):
        return False

    leg_notional = min(22000.0, acct["cash_inr"] * 0.25)
    if leg_notional < 8000.0:
        return False
    qa = round(leg_notional / pa, 2)
    qb = round(leg_notional / pb, 2)
    margin_locked = round(leg_notional * 2.0, 2)
    entry_fee = round(40.0 + margin_locked * 0.0005, 2)
    if acct["cash_inr"] < margin_locked + entry_fee:
        return False

    ratio = round((pa / pb) * 100.0, 2)
    sl_ratio = round(ratio * (0.982 if side == "LONG_SPREAD" else 1.018), 2)
    t2_ratio = round(ratio * (1.022 if side == "LONG_SPREAD" else 0.978), 2)

    acct["cash_inr"] = round(acct["cash_inr"] - margin_locked - entry_fee, 2)
    acct["total_fees_inr"] = round(acct["total_fees_inr"] + entry_fee, 2)
    t_str = md.fmt_ist(t_dt)
    tr = {
        "id": _next_trade_id(state, "ARB"),
        "account": "ARBITRAGE_PAIR",
        "symbol": sym_a,
        "pair_b": sym_b,
        "instrument": f"{sym_a}/{sym_b} ({label})",
        "side": side,
        "initial_qty": 1,
        "remaining_qty": 1,
        "qty_a": qa,
        "qty_b": qb,
        "entry_price": ratio,
        "entry_b": pb,
        "live_price": ratio,
        "sl_price": sl_ratio,
        "t1_price": ratio,
        "t2_price": t2_ratio,
        "margin_locked_inr": margin_locked,
        "unrealized_pnl_inr": 0.0,
        "opened_at_ist": t_str,
        "opened_date_ist": t_dt.strftime("%Y-%m-%d"),
    }
    state["open_trades"].append(tr)
    add_log(state, f"[ARBITRAGE_PAIR] OPENED {sym_a}/{sym_b} {side} @ ratio {ratio:.2f} | Margin ₹{margin_locked:,.0f}", t_str)
    return True


def _analyze_stock_bars(sym: str, t_dt: dt.datetime) -> Dict[str, Any]:
    yh = md.INDEX_SPECS[sym]["yahoo"] if sym in md.INDEX_SPECS else md.EQUITY_UNIVERSE[sym]["yahoo"]
    d1d = md.fetch_yahoo_chart(yh, "1d", "1y")
    d1h = md.fetch_yahoo_chart(yh, "1h", "1mo")
    d15 = md.fetch_yahoo_chart(yh, "15m", "5d")
    c1d, c1h, c15 = d1d.get("candles") or [], d1h.get("candles") or [], d15.get("candles") or []
    if len(c1d) < 55 or len(c1h) < 25 or len(c15) < 8:
        return {"symbol": sym, "error": "Insufficient candles"}

    closes_1d = [c["close"] for c in c1d]
    closes_1h = [c["close"] for c in c1h]
    price = float(d15.get("price") or c15[-1]["close"])
    e20_1d = md.calc_ema(closes_1d, 20)
    e50_1d = md.calc_ema(closes_1d, 50)
    e200_1d = md.calc_ema(closes_1d, 200)
    rsi_1d = md.calc_rsi(closes_1d, 14) or 50.0
    atr_1d = md.calc_atr(c1d, 14) or (price * 0.02)

    e20_1h = md.calc_ema(closes_1h, 20)
    rsi_1h = md.calc_rsi(closes_1h, 14) or 50.0
    atr_1h = md.calc_atr(c1h, 14) or (price * 0.008)

    today = t_dt.date()
    today_15 = [c for c in c15 if c["dt_ist"].date() == today]
    orb_bars = [c for c in today_15 if c["dt_ist"].hour == 9 and c["dt_ist"].minute in (15, 30)]
    orb_high = max((c["high"] for c in orb_bars), default=None)
    orb_low = min((c["low"] for c in orb_bars), default=None)

    tp_vol = sum(((c["high"] + c["low"] + c["close"]) / 3.0) * c["volume"] for c in today_15 if c["volume"] > 0)
    tot_vol = sum(c["volume"] for c in today_15 if c["volume"] > 0)
    vwap = (tp_vol / tot_vol) if tot_vol > 0 else price

    last15 = c15[-1]
    prev15 = c15[-2]
    last1d = c1d[-1]
    vols_1d = [c["volume"] for c in c1d if c["volume"] > 0]
    rvol = (last1d["volume"] / (sum(vols_1d[-11:-1]) / 10.0)) if len(vols_1d) >= 11 and last1d["volume"] > 0 else 1.0
    rng_1d = last1d["high"] - last1d["low"]
    close_loc = (last1d["close"] - last1d["low"]) / rng_1d if rng_1d > 0 else 0.5

    return {
        "symbol": sym,
        "price": price,
        "day_chg_pct": d1d.get("day_chg_pct") or 0.0,
        "e20_1d": e20_1d,
        "e50_1d": e50_1d,
        "e200_1d": e200_1d,
        "rsi_1d": rsi_1d,
        "atr_1d": atr_1d,
        "e20_1h": e20_1h,
        "rsi_1h": rsi_1h,
        "atr_1h": atr_1h,
        "orb_high": orb_high,
        "orb_low": orb_low,
        "vwap": vwap,
        "rvol": rvol,
        "close_loc": close_loc,
        "last15_up": last15["close"] > last15["open"] and last15["close"] > prev15["close"],
        "last15_dn": last15["close"] < last15["open"] and last15["close"] < prev15["close"],
    }


def evaluate_and_trade(state: Dict[str, Any], allow_new_entries: bool = True) -> Dict[str, Any]:
    t_dt = md.now_ist()
    t_str = md.fmt_ist(t_dt)
    macro_ctx = md.fetch_macro_context()
    india_vix = macro_ctx["india_vix"]
    state["india_vix"] = india_vix
    state["shock_mode"] = macro_ctx["shock_mode"]
    m = macro_ctx["macro"]
    state["macro_regime"] = (
        f"{macro_ctx['regime']} | NIFTY {m['NIFTY']['price']} ({m['NIFTY']['day_chg_pct']:+.2f}%) | "
        f"IndiaVIX {india_vix:.2f} | USD/INR {m['USDINR']['price']}"
    )

    catch_up_missed_candles(state, india_vix)

    market_open = md.is_nse_equity_open(t_dt)
    live_prices = md.fetch_live_prices()
    if state.get("open_trades") and live_prices:
        manage_open_trades(state, live_prices, t_dt, india_vix)

    hm = t_dt.hour * 60 + t_dt.minute
    if allow_new_entries and market_open and not state.get("campaign_completed"):
        all_syms = list(md.EQUITY_UNIVERSE.keys()) + list(md.INDEX_SPECS.keys())
        snapshots: Dict[str, Dict[str, Any]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            futs = {s: ex.submit(_analyze_stock_bars, s, t_dt) for s in all_syms}
            for s, f in futs.items():
                res = f.result()
                if "error" not in res:
                    snapshots[s] = res

        eq_snaps = [v for k, v in snapshots.items() if k in md.EQUITY_UNIVERSE]
        # 1. INTRADAY_ORB: 09:45 - 14:40 IST
        if (9 * 60 + 45) <= hm <= (14 * 60 + 40):
            for s in eq_snaps:
                if s["orb_high"] and s["price"] > s["orb_high"] and s["price"] > s["vwap"] and s["e20_1h"] and s["price"] > s["e20_1h"] and 35 <= s["rsi_1h"] <= 73:
                    _open_equity_trade(state, "INTRADAY_ORB", s["symbol"], "LONG", s["price"], round(s["atr_1h"] * 1.1, 2), round(s["atr_1h"] * 1.3, 2), 2.8, 5.0, "09:45 ORB Long + VWAP", t_dt)
                elif s["orb_low"] and s["price"] < s["orb_low"] and s["price"] < s["vwap"] and s["e20_1h"] and s["price"] < s["e20_1h"] and 27 <= s["rsi_1h"] <= 65:
                    _open_equity_trade(state, "INTRADAY_ORB", s["symbol"], "SHORT", s["price"], round(s["atr_1h"] * 1.1, 2), round(s["atr_1h"] * 1.3, 2), 2.8, 5.0, "09:45 ORB Short + VWAP", t_dt)

        # 2. SCALP_15M: 09:20 - 14:45 IST
        if (9 * 60 + 20) <= hm <= (14 * 60 + 45):
            for s in eq_snaps:
                if s["last15_up"] and s["price"] > s["vwap"] and s["e20_1h"] and s["price"] > s["e20_1h"] and 45 <= s["rsi_1h"] <= 72:
                    _open_equity_trade(state, "SCALP_15M", s["symbol"], "LONG", s["price"], round(s["atr_1h"] * 0.75, 2), round(s["atr_1h"] * 0.9, 2), 2.2, 5.0, "15m Momentum + VWAP", t_dt)
                elif s["last15_dn"] and s["price"] < s["vwap"] and s["e20_1h"] and s["price"] < s["e20_1h"] and 28 <= s["rsi_1h"] <= 55:
                    _open_equity_trade(state, "SCALP_15M", s["symbol"], "SHORT", s["price"], round(s["atr_1h"] * 0.75, 2), round(s["atr_1h"] * 0.9, 2), 2.2, 5.0, "15m Breakdown + VWAP", t_dt)

        # 3. BTST: 14:45 - 15:25 IST
        if (14 * 60 + 45) <= hm <= (15 * 60 + 25):
            for s in sorted(eq_snaps, key=lambda x: x["rvol"], reverse=True):
                if s["e20_1d"] and s["e50_1d"] and s["price"] > s["e20_1d"] > s["e50_1d"] and s["close_loc"] >= 0.68 and s["rvol"] >= 1.15 and s["rsi_1d"] <= 73:
                    _open_equity_trade(state, "BTST", s["symbol"], "LONG", s["price"], round(s["atr_1d"] * 0.9, 2), round(s["atr_1d"] * 1.0, 2), 2.0, 1.0, "BTST Closing Momentum", t_dt)

        # 4. SWING_1H_1D: 09:20 - 15:20 IST
        if (9 * 60 + 20) <= hm <= (15 * 60 + 20):
            for s in eq_snaps:
                if s["e20_1d"] and s["e50_1d"] and s["e20_1h"] and s["price"] > s["e20_1d"] > s["e50_1d"] and s["price"] > s["e20_1h"] and 45 <= s["rsi_1d"] <= 72:
                    _open_equity_trade(state, "SWING_1H_1D", s["symbol"], "LONG", s["price"], round(s["atr_1d"] * 1.25, 2), round(s["atr_1d"] * 1.3, 2), 2.8, 1.0, "1H+1D EMA20 Trend Swing", t_dt)

        # 5. POSITIONAL_MTF: 09:20 - 15:20 IST (Strong 200 DMA leaders)
        if (9 * 60 + 20) <= hm <= (15 * 60 + 20):
            for s in eq_snaps:
                if s["e20_1d"] and s["e50_1d"] and s["e200_1d"] and s["price"] > s["e20_1d"] > s["e50_1d"] > s["e200_1d"] and 50 <= s["rsi_1d"] <= 70:
                    _open_equity_trade(state, "POSITIONAL_MTF", s["symbol"], "LONG", s["price"], round(s["atr_1d"] * 1.4, 2), round(s["atr_1d"] * 1.4, 2), 3.0, 2.5, "MTF 2.5x Stage Leader", t_dt)

        # 6. FNO_OPTIONS: 09:20 - 15:15 IST
        if (9 * 60 + 20) <= hm <= (15 * 60 + 15):
            for idx_sym in ("NIFTY", "BANKNIFTY", "SENSEX"):
                s = snapshots.get(idx_sym)
                if not s or not s["e20_1d"] or not s["e20_1h"]:
                    continue
                if s["price"] > s["e20_1d"] and s["price"] > s["e20_1h"]:
                    _open_option_spread(state, idx_sym, "LONG", s["price"], india_vix, t_dt)
                elif s["price"] < s["e20_1d"] and s["price"] < s["e20_1h"]:
                    _open_option_spread(state, idx_sym, "SHORT", s["price"], india_vix, t_dt)

        # 7. ARBITRAGE_PAIR: 09:20 - 15:15 IST
        if (9 * 60 + 20) <= hm <= (15 * 60 + 15):
            for sa, sb, lbl in md.PAIR_SPREADS:
                xa, xb = snapshots.get(sa), snapshots.get(sb)
                if not xa or not xb:
                    continue
                diff_pct = xa["day_chg_pct"] - xb["day_chg_pct"]
                if diff_pct <= -1.0:
                    _open_pair_trade(state, sa, sb, lbl, "LONG_SPREAD", xa["price"], xb["price"], t_dt)
                elif diff_pct >= 1.0:
                    _open_pair_trade(state, sa, sb, lbl, "SHORT_SPREAD", xa["price"], xb["price"], t_dt)
    elif not market_open:
        status_note = "NSE Holiday" if md.is_nse_holiday(t_dt) else "NSE Equity & F&O Market CLOSED (Mon–Fri 09:15–15:30 IST)"
        add_log(state, f"{status_note} — auto-trading activates immediately at 09:15 IST open.", t_str)

    _recalc_totals(state, t_dt)
    save_state(state)
    pr.render_all(state, REPORTS_DIR)
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description="Indian Share Market 15-Day Paper Trader")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="Initialize fresh 15-day 7-account portfolio")
    sub.add_parser("run", help="Run one catch-up + scan + trade + render cycle")
    sub.add_parser("status", help="Print current portfolio JSON summary")

    args = parser.parse_args()
    if args.cmd == "init":
        st = load_state(reset=True)
        pr.render_all(st, REPORTS_DIR)
    elif args.cmd == "run":
        st = load_state(reset=False)
        st = evaluate_and_trade(st, allow_new_entries=True)
    else:
        st = load_state(reset=False)

    print(
        json.dumps(
            {
                "last_updated_ist": st["last_updated_ist"],
                "day_number": st["day_number"],
                "duration_days": st["duration_days"],
                "equity": st["equity"],
                "open_trades": len(st["open_trades"]),
                "closed_trades": len(st["closed_trades"]),
                "macro_regime": st["macro_regime"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
