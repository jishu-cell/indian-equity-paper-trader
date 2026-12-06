#!/usr/bin/env python3
"""
Standalone Live Market Data, Technicals & Black-Scholes Option Pricer
for 15-Day Indian Share Market Paper Trader.
Pure Python standard library (zero external dependencies) — runs on Windows & GitHub Actions.
"""

from __future__ import annotations

import concurrent.futures
import json
import math
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

IST = timezone(timedelta(hours=5, minutes=30))
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
TV_INDIA_URL = "https://scanner.tradingview.com/india/scan"

# NSE Holidays (2026 baseline - expandable)
NSE_HOLIDAYS = {
    "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
    "2026-04-14", "2026-05-01", "2026-05-27", "2026-06-26", "2026-09-14",
    "2026-10-02", "2026-10-20", "2026-11-09", "2026-11-24", "2026-12-25",
}

EQUITY_UNIVERSE: Dict[str, Dict[str, str]] = {
    "RELIANCE": {"name": "Reliance Industries", "yahoo": "RELIANCE.NS", "tv": "NSE:RELIANCE", "sector": "Energy"},
    "HDFCBANK": {"name": "HDFC Bank", "yahoo": "HDFCBANK.NS", "tv": "NSE:HDFCBANK", "sector": "Banking"},
    "ICICIBANK": {"name": "ICICI Bank", "yahoo": "ICICIBANK.NS", "tv": "NSE:ICICIBANK", "sector": "Banking"},
    "SBIN": {"name": "State Bank of India", "yahoo": "SBIN.NS", "tv": "NSE:SBIN", "sector": "PSU Bank"},
    "AXISBANK": {"name": "Axis Bank", "yahoo": "AXISBANK.NS", "tv": "NSE:AXISBANK", "sector": "Banking"},
    "TCS": {"name": "Tata Consultancy Services", "yahoo": "TCS.NS", "tv": "NSE:TCS", "sector": "IT"},
    "INFY": {"name": "Infosys", "yahoo": "INFY.NS", "tv": "NSE:INFY", "sector": "IT"},
    "BHARTIARTL": {"name": "Bharti Airtel", "yahoo": "BHARTIARTL.NS", "tv": "NSE:BHARTIARTL", "sector": "Telecom"},
    "LT": {"name": "Larsen & Toubro", "yahoo": "LT.NS", "tv": "NSE:LT", "sector": "Infra"},
    "BAJFINANCE": {"name": "Bajaj Finance", "yahoo": "BAJFINANCE.NS", "tv": "NSE:BAJFINANCE", "sector": "Finance"},
    "MARUTI": {"name": "Maruti Suzuki", "yahoo": "MARUTI.NS", "tv": "NSE:MARUTI", "sector": "Auto"},
    "M&M": {"name": "Mahindra & Mahindra", "yahoo": "M&M.NS", "tv": "NSE:M_M", "sector": "Auto"},
    "SUNPHARMA": {"name": "Sun Pharma", "yahoo": "SUNPHARMA.NS", "tv": "NSE:SUNPHARMA", "sector": "Pharma"},
    "TITAN": {"name": "Titan Company", "yahoo": "TITAN.NS", "tv": "NSE:TITAN", "sector": "Consumer"},
    "TATASTEEL": {"name": "Tata Steel", "yahoo": "TATASTEEL.NS", "tv": "NSE:TATASTEEL", "sector": "Metal"},
    "ADANIENT": {"name": "Adani Enterprises", "yahoo": "ADANIENT.NS", "tv": "NSE:ADANIENT", "sector": "Diversified"},
    "HAL": {"name": "Hindustan Aeronautics", "yahoo": "HAL.NS", "tv": "NSE:HAL", "sector": "Defence"},
    "BEL": {"name": "Bharat Electronics", "yahoo": "BEL.NS", "tv": "NSE:BEL", "sector": "Defence"},
    "TRENT": {"name": "Trent Ltd", "yahoo": "TRENT.NS", "tv": "NSE:TRENT", "sector": "Retail"},
    "NTPC": {"name": "NTPC Ltd", "yahoo": "NTPC.NS", "tv": "NSE:NTPC", "sector": "Power"},
}

INDEX_SPECS: Dict[str, Dict[str, Any]] = {
    "NIFTY": {"name": "NIFTY 50", "yahoo": "^NSEI", "tv": "NSE:NIFTY", "step": 50, "lot_size": 75},
    "BANKNIFTY": {"name": "BANK NIFTY", "yahoo": "^NSEBANK", "tv": "NSE:BANKNIFTY", "step": 100, "lot_size": 30},
    "SENSEX": {"name": "BSE SENSEX", "yahoo": "^BSESN", "tv": "BSE:SENSEX", "step": 100, "lot_size": 20},
}

PAIR_SPREADS: List[tuple[str, str, str]] = [
    ("HDFCBANK", "ICICIBANK", "Private Bank Pair"),
    ("TCS", "INFY", "IT Largecap Pair"),
    ("HAL", "BEL", "Defence PSU Pair"),
]


def now_ist() -> datetime:
    return datetime.now(timezone.utc).astimezone(IST)


def fmt_ist(dt_obj: datetime) -> str:
    return dt_obj.strftime("%Y-%m-%d %H:%M IST")


def tick_round(price: float, tick: float = 0.05) -> float:
    return round(round(price / tick) * tick, 2)


def round_strike(price: float, step: int) -> float:
    return float(round(price / step) * step)


def is_nse_holiday(dt_ist: datetime) -> bool:
    return dt_ist.strftime("%Y-%m-%d") in NSE_HOLIDAYS


def is_nse_equity_open(dt_ist: datetime) -> bool:
    if dt_ist.weekday() >= 5 or is_nse_holiday(dt_ist):
        return False
    hm = dt_ist.hour * 60 + dt_ist.minute
    return (9 * 60 + 15) <= hm < (15 * 60 + 30)


def fetch_yahoo_chart(ticker: str, interval: str = "1h", rng: str = "1mo") -> Dict[str, Any]:
    enc = urllib.parse.quote(ticker, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?interval={interval}&range={rng}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        res = (raw.get("chart") or {}).get("result") or []
        if not res:
            return {"ticker": ticker, "error": "Empty chart", "candles": []}
        item = res[0]
        meta = item.get("meta") or {}
        ts_list = item.get("timestamp") or []
        q = ((item.get("indicators") or {}).get("quote") or [{}])[0]
        opens = q.get("open") or []
        highs = q.get("high") or []
        lows = q.get("low") or []
        closes = q.get("close") or []
        vols = q.get("volume") or []

        candles: List[Dict[str, Any]] = []
        for i, ts in enumerate(ts_list):
            o = opens[i] if i < len(opens) else None
            h = highs[i] if i < len(highs) else None
            l = lows[i] if i < len(lows) else None
            c = closes[i] if i < len(closes) else None
            v = vols[i] if i < len(vols) else 0
            if None in (o, h, l, c):
                continue
            dt_ist = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(IST)
            candles.append(
                {
                    "ts": int(ts),
                    "dt_ist": dt_ist,
                    "time_ist": dt_ist.strftime("%Y-%m-%d %H:%M"),
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": int(v or 0),
                }
            )

        reg = meta.get("regularMarketPrice")
        price = float(reg) if reg is not None else (candles[-1]["close"] if candles else None)
        prev = meta.get("previousClose")
        if prev is None and interval == "1d" and len(candles) >= 2:
            prev = candles[-2]["close"]
        if prev is None:
            prev = meta.get("chartPreviousClose")
        day_chg = round(((price - float(prev)) / float(prev)) * 100.0, 2) if (price and prev) else None
        return {
            "ticker": ticker,
            "price": round(price, 2) if price is not None else None,
            "day_chg_pct": day_chg,
            "candles": candles,
        }
    except Exception as exc:
        return {"ticker": ticker, "error": str(exc), "candles": []}


def fetch_live_prices(symbols: Optional[List[str]] = None) -> Dict[str, float]:
    """Fast live price snapshot via TradingView India Scanner."""
    target_syms = symbols or (list(EQUITY_UNIVERSE.keys()) + list(INDEX_SPECS.keys()))
    tv_to_sym: Dict[str, str] = {}
    for s in target_syms:
        if s in EQUITY_UNIVERSE:
            tv_to_sym[EQUITY_UNIVERSE[s]["tv"]] = s
        elif s in INDEX_SPECS:
            tv_to_sym[INDEX_SPECS[s]["tv"]] = s

    out: Dict[str, float] = {}
    if not tv_to_sym:
        return out

    payload = json.dumps({"symbols": {"tickers": list(tv_to_sym.keys())}, "columns": ["name", "close"]}).encode("utf-8")
    req = urllib.request.Request(TV_INDIA_URL, data=payload, headers={"User-Agent": UA, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for row in data.get("data") or []:
            tv_s = row.get("s")
            vals = row.get("d") or []
            if tv_s in tv_to_sym and len(vals) >= 2 and vals[1] is not None:
                out[tv_to_sym[tv_s]] = tick_round(float(vals[1]), 0.05)
    except Exception:
        pass
    return out


def fetch_macro_context() -> Dict[str, Any]:
    tickers = {"INDIAVIX": "^INDIAVIX", "NIFTY": "^NSEI", "USDINR": "INR=X", "BRENT": "BZ=F"}
    res: Dict[str, Any] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = {k: ex.submit(fetch_yahoo_chart, v, "1d", "5d") for k, v in tickers.items()}
        for k, f in futs.items():
            d = f.result()
            res[k] = {"price": d.get("price"), "day_chg_pct": d.get("day_chg_pct")}
    vix = (res.get("INDIAVIX") or {}).get("price") or 15.0
    vix_chg = (res.get("INDIAVIX") or {}).get("day_chg_pct") or 0.0
    shock = (vix >= 20.0) or (vix_chg >= 7.0)
    regime = "SHOCK_MODE" if shock else ("LOW_VOL" if vix < 13.5 else "NORMAL")
    return {"india_vix": vix, "vix_chg_pct": vix_chg, "shock_mode": shock, "regime": regime, "macro": res}


def calc_ema(vals: List[float], period: int) -> Optional[float]:
    if len(vals) < period:
        return None
    k = 2.0 / (period + 1)
    e = sum(vals[:period]) / period
    for v in vals[period:]:
        e = v * k + e * (1.0 - k)
    return e


def calc_rsi(closes: List[float], period: int = 14) -> Optional[float]:
    if len(closes) <= period:
        return None
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, period + 1)]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, period + 1)]
    ag, al = sum(gains) / period, sum(losses) / period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (period - 1) + max(d, 0.0)) / period
        al = (al * (period - 1) + max(-d, 0.0)) / period
    return 100.0 if al == 0 else 100.0 - (100.0 / (1.0 + ag / al))


def calc_atr(candles: List[Dict[str, Any]], period: int = 14) -> Optional[float]:
    if len(candles) <= period:
        return None
    trs = [
        max(
            candles[i]["high"] - candles[i]["low"],
            abs(candles[i]["high"] - candles[i - 1]["close"]),
            abs(candles[i]["low"] - candles[i - 1]["close"]),
        )
        for i in range(1, len(candles))
    ]
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_option_price(spot: float, strike: float, dte_days: float, iv_pct: float, opt_type: str, r: float = 0.0675) -> float:
    t = max(dte_days, 0.03) / 365.0
    sigma = max(iv_pct, 1.0) / 100.0
    sqrt_t = math.sqrt(t)
    d1 = (math.log(spot / strike) + (r + 0.5 * sigma * sigma) * t) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    if opt_type == "CE":
        val = spot * _norm_cdf(d1) - strike * math.exp(-r * t) * _norm_cdf(d2)
    else:
        val = strike * math.exp(-r * t) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
    return max(0.05, round(val, 2))


def price_option_spread(legs: List[Dict[str, Any]], spot: float, eval_dt: datetime, india_vix: float) -> float:
    net_pts = 0.0
    for leg in legs:
        dte = max(0.05, (leg["expiry_ts"] - eval_dt.timestamp()) / 86400.0)
        p = bs_option_price(spot, leg["strike"], dte, india_vix, leg["type"])
        net_pts += p if leg["side"] == "BUY" else -p
    return round(net_pts, 2)
