#!/usr/bin/env python3
"""
Real-Time 5-Second Live Price, Execution & GitHub Sync Watcher
for the 15-Day Indian Share Market Portfolio (7 x ₹1,00,000 = ₹7,00,000).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
LOGS_DIR = ROOT_DIR / "logs"
LOG_FILE = LOGS_DIR / "watcher.log"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import equity_paper_trader as ep  # noqa: E402
import market_data as md  # noqa: E402
import portfolio_render as pr  # noqa: E402


def log(msg: str) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    line = f"[{md.fmt_ist(md.now_ist())}] {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


def _hidden_startupinfo() -> Any:
    if os.name != "nt":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    return si


def run_git(args: list[str], timeout: int = 25) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["GCM_INTERACTIVE"] = "never"
    env["GIT_TERMINAL_PROMPT"] = "0"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        ["git", *args],
        cwd=ROOT_DIR,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        creationflags=flags,
        startupinfo=_hidden_startupinfo(),
    )


def git_sync_push(reason: str) -> None:
    try:
        if not (ROOT_DIR / ".git").exists():
            return
        remotes = run_git(["remote"], timeout=10)
        if not remotes.stdout.strip():
            return
        run_git(["add", "state/", "reports/", "README.md"], timeout=15)
        diff = run_git(["diff", "--staged", "--quiet"], timeout=15)
        if diff.returncode != 0:
            run_git(["commit", "-m", f"Indian equity 15d sync ({reason})"], timeout=15)
            # Rebase safely in case GitHub Actions committed while PC was off
            run_git(["pull", "--rebase", "--autostash", "origin", "main"], timeout=30)
            push = run_git(["push", "origin", "main"], timeout=30)
            if push.returncode == 0:
                log(f"GitHub synced ({reason})")
            else:
                log(f"GitHub push warn: {push.stderr.strip()[:120]}")
    except Exception as exc:
        log(f"Git sync error: {exc}")


def main() -> None:
    log("Indian Share Market 15-Day Watcher started (Mon-Fri 09:15-15:30 IST live execution).")
    last_full_scan = 0.0
    last_render = 0.0
    last_git_push = 0.0

    while True:
        now_ts = time.time()
        t_dt = md.now_ist()
        try:
            st = ep.load_state(reset=False)
            if st.get("campaign_completed"):
                pr.render_all(st, ep.REPORTS_DIR)
                git_sync_push("15d_campaign_complete")
                log(f"15-Day Campaign completed! Final Equity: {pr.fmt_inr(st['equity'])}")
                break

            market_open = md.is_nse_equity_open(t_dt)
            prev_open = {tr["id"] for tr in st.get("open_trades", [])}
            prev_closed = len(st.get("closed_trades", []))

            if market_open:
                if now_ts - last_full_scan >= 180.0:
                    st = ep.evaluate_and_trade(st, allow_new_entries=True)
                    last_full_scan = time.time()
                    last_render = time.time()
                elif st.get("open_trades"):
                    live = md.fetch_live_prices()
                    if live:
                        ep.manage_open_trades(st, live, t_dt, st.get("india_vix", 15.0))
                        ep._recalc_totals(st, t_dt)
                        ep.save_state(st)
                        if now_ts - last_render >= 30.0:
                            pr.render_all(st, ep.REPORTS_DIR)
                            last_render = time.time()
            else:
                if now_ts - last_full_scan >= 600.0:
                    st = ep.evaluate_and_trade(st, allow_new_entries=False)
                    last_full_scan = time.time()
                    last_render = time.time()

            cur_open = {tr["id"] for tr in st.get("open_trades", [])}
            cur_closed = len(st.get("closed_trades", []))
            trade_changed = (cur_open != prev_open) or (cur_closed != prev_closed)
            if trade_changed or (market_open and now_ts - last_git_push >= 120.0) or (not market_open and now_ts - last_git_push >= 600.0):
                git_sync_push("trade_event" if trade_changed else "periodic_sync")
                last_git_push = time.time()

            time.sleep(5.0 if market_open else 45.0)
        except Exception as exc:
            log(f"Watcher cycle error: {exc}")
            time.sleep(15.0)


if __name__ == "__main__":
    main()
