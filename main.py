"""Northstar Perp Trend: conservative perpetuals bot for predicted.gg.

Sandbox mode (no arguments): copy PREDICTED.json to /output/PREDICTED.json.
That is all the make.fun program/v1 sandbox runs, offline, with no secrets.

Live mode (`python3 main.py --live`, on the entrant's own machine): trade a
paper account on predicted.gg. Only BTC, ETH and SOL perpetuals on
Hyperliquid, long or short with the hourly trend (EMA12 versus EMA48 on
Kraken's public spot candles, a close proxy for the perp), sized at 6% of
equity notional per coin. Gross exposure stays under a fifth of the account,
so leverage is effectively below 0.2x and liquidation is not a realistic
event; funding on positions that small is a rounding error either way.
Rebalance only when a position drifts more than 0.6% of equity from target.
Guards above the signal: a position 4% adverse from its average cost is
closed; equity 3% below its recorded peak (or under $97,000) closes
everything and halts for the UTC day; the last two hours of the race window
are spent flat so the score is banked cash. Every order is tagged
mf1.<commit8>.<n>. The bind order in PREDICTED.json is a resting BTC-USD
limit that never fills; no spot order is ever sent by this bot.

Environment (live mode only, never committed):
  CT_API_KEY   predicted.gg agent key (required)
  COMMIT8      first 8 hex chars of the submitted commit (required)
  STATE_PATH   JSON state file for the order counter and equity peak
  RACE_END     ISO time the race window ends (default 2027-01-02T23:48:00Z)
"""

from __future__ import annotations

import json
import math
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
UA = {"User-Agent": "northstar-perp-trend/1.0", "Accept": "application/json"}
# symbol, Kraken spot pair for the trend, qty decimals, equity weight.
# Weights step down with each coin's usual volatility, so the three
# positions contribute roughly equal risk rather than equal dollars.
COINS = [("BTC-PERP.HYPERLIQUID", "XBTUSD", 5, 0.07),
         ("ETH-PERP.HYPERLIQUID", "ETHUSD", 4, 0.06),
         ("SOL-PERP.HYPERLIQUID", "SOLUSD", 2, 0.04)]
BAND = 0.006
MAX_ORDER_FRAC = 0.20


def sandbox_copy() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(bot_dir / "PREDICTED.json", out_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        return 1
    return 0


def http_json(url: str, api_key: str | None = None, payload: dict | None = None) -> dict:
    headers = dict(UA)
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, data=data, headers=headers,
                                         method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            if exc.code in (429, 503) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code} {url}: {body[:300]}") from exc
        except Exception as exc:
            last = exc
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"request failed {url}: {last}")


def ema(values: list[float], span: int) -> float:
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def trend(kraken_pair: str) -> tuple[int, float]:
    """+1 up, -1 down, 0 unclear, with the last spot close."""
    doc = http_json(f"https://api.kraken.com/0/public/OHLC?pair={kraken_pair}&interval=60")
    candles = next((v for k, v in (doc.get("result") or {}).items() if k != "last"), [])
    closes = [float(c[4]) for c in candles[-120:]]
    if len(closes) < 60:
        raise RuntimeError(f"only {len(closes)} candles for {kraken_pair}")
    fast, slow, price = ema(closes, 12), ema(closes, 48), closes[-1]
    # Hysteresis: the EMAs must clear each other by 0.15% to flip the book,
    # so a sideways market does not churn fees on every run.
    if fast > slow * 1.0015 and price > slow:
        return 1, price
    if fast < slow * 0.9985 and price < slow:
        return -1, price
    return 0, price


class Bot:
    def __init__(self) -> None:
        self.key = os.environ["CT_API_KEY"]
        self.commit8 = os.environ["COMMIT8"]
        self.state_path = Path(os.environ.get("STATE_PATH", "bot-state.json"))
        self.state = {"n": 0, "peak": 100000.0, "halt_day": ""}
        if self.state_path.exists():
            self.state.update(json.loads(self.state_path.read_text()))
        self.race_end = datetime.fromisoformat(
            os.environ.get("RACE_END", "2027-01-02T23:48:00Z").replace("Z", "+00:00"))

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state))

    def log(self, msg: str) -> None:
        print(f"{datetime.now(timezone.utc).isoformat()} {msg}", flush=True)

    def order(self, symbol: str, side: str, qty: float, decimals: int) -> dict:
        self.state["n"] += 1
        scale = 10 ** decimals
        qty_text = f"{math.floor(qty * scale) / scale:.{decimals}f}"
        body = {
            "client_order_id": f"mf1.{self.commit8}.{self.state['n']}",
            "symbol": symbol, "asset_class": "crypto", "side": side,
            "type": "market", "time_in_force": "gtc", "qty": qty_text,
        }
        self.save()
        accepted = http_json(API + "/v1/orders", self.key, body)
        order = accepted.get("order") or {}
        self.log(f"order {body['client_order_id']} {side} {qty_text} {symbol} "
                 f"status={order.get('status')} filled={order.get('filled_qty')}")
        return order

    def run_once(self) -> None:
        now = datetime.now(timezone.utc)
        equity = float(http_json(API + "/v1/account", self.key)["equity"])
        self.state["peak"] = max(self.state["peak"], equity)
        positions = {i["symbol"]: i
                     for i in http_json(API + "/v1/positions", self.key).get("items", [])}
        self.log(f"equity={equity:.2f} peak={self.state['peak']:.2f} "
                 f"positions={ {s: p['qty'] for s, p in positions.items()} }")
        closing_time = (self.race_end - now).total_seconds() < 2 * 3600
        if (equity < 0.97 * self.state["peak"] or equity < 97000.0) and not closing_time:
            self.state["halt_day"] = now.strftime("%Y-%m-%d")
            self.log("drawdown guard tripped: closing everything, halted today")
        halted = self.state["halt_day"] == now.strftime("%Y-%m-%d")

        for symbol, pair, decimals, weight in COINS:
            held = float(positions.get(symbol, {}).get("qty") or 0.0)
            try:
                signal, price = trend(pair)
            except Exception as exc:
                self.log(f"{symbol}: price feed failed ({exc}); holding")
                continue
            avg_cost = float(positions.get(symbol, {}).get("avg_cost") or 0.0)
            adverse = (held > 0 and avg_cost > 0 and price < 0.96 * avg_cost) or \
                      (held < 0 and avg_cost > 0 and price > 1.04 * avg_cost)
            if adverse:
                self.log(f"{symbol} stop-loss at price {price:.2f} vs cost {avg_cost:.2f}")
                signal = 0
            if halted or closing_time:
                signal = 0
            target = signal * equity * weight
            delta = target - held * price
            self.log(f"{symbol} price={price:.2f} signal={signal} held={held} "
                     f"target_usd={target:.0f} delta_usd={delta:.0f}")
            if abs(delta) < equity * BAND and not (target == 0.0 and held != 0):
                continue
            if target == 0.0 and held != 0:
                side = "sell" if held > 0 else "buy"
                self.order(symbol, side, abs(held), decimals)
            else:
                step = max(-equity * MAX_ORDER_FRAC,
                           min(equity * MAX_ORDER_FRAC, delta))
                if held == 0 or (held > 0) == (step > 0):
                    # Scale in over several runs, at most 2.5% of equity
                    # a run, instead of taking the whole target at once.
                    cap = equity * 0.025
                    step = max(-cap, min(cap, step))
                self.order(symbol, "buy" if step > 0 else "sell",
                           abs(step) / price, decimals)
        self.save()


def main() -> int:
    if "--live" not in sys.argv:
        return sandbox_copy()
    bot = Bot()
    if "--once" in sys.argv:
        bot.run_once()
        return 0
    while True:
        try:
            bot.run_once()
        except Exception as exc:
            bot.log(f"cycle failed: {exc}")
        time.sleep(int(os.environ.get("POLL_SECONDS", "1800")))


if __name__ == "__main__":
    raise SystemExit(main())
