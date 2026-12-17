"""Intraday paper replay only. Python 3.10+. No credentials, no orders.
python intraday.py --minutes 15 --days 6
Each model independently starts with virtual EUR 100. Rebalance equal cash
sleeves daily at UTC midnight. Close all positions at the final candle close.
Ignore minimum lots, taxes and latency. Fills are idealized, not executable.
"""
import argparse
import json
import math
from datetime import datetime, timezone
from urllib.request import urlopen

PAIRS = ("XBT", "ETH", "SOL")
COST = .004 + .001  # assumed commission + slippage, each side


def load(pair, minutes):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}EUR&interval={minutes}"
    with urlopen(url, timeout=30) as response:
        raw = json.load(response)
    if raw["error"]:
        raise ValueError(raw["error"])
    rows, = [v for k, v in raw["result"].items() if k != "last"]
    bars = {}
    for row in rows[:-1]:
        t = int(row[0])
        prices = float(row[1]), float(row[4])
        if t in bars or not all(math.isfinite(x) and x > 0 for x in prices):
            raise ValueError("Duplicate or invalid candle")
        bars[t] = prices
    return bars


def replay(data, minutes, days, end, model, cost=COST):
    step = minutes * 60
    start = end - days * 86400
    total = peak = 100.
    fees = dd = count = 0
    for day in range(start, end, 86400):
        cash = dict.fromkeys(PAIRS, total / 3)
        units = dict.fromkeys(PAIRS, 0.)
        for t in range(day, day + 86400, step):
            total = 0.
            for p in PAIRS:
                bars = data[p]
                op, close = bars[t]
                # Last completed close vs preceding 4 hours of closes.
                last = bars[t-step][1]
                history = [bars[j][1] for j in range(t-step-14400, t-step, step)]
                avg = sum(history) / len(history)
                if model == "breakout":
                    enter, leave = last > max(history), last < avg
                elif model == "dip":
                    enter, leave = last < avg * .99, last >= avg
                else:
                    raise ValueError(model)
                final = t + step == day + 86400
                if cash[p] and enter and not final:
                    amount = cash[p] / (1 + cost)
                    cash[p], units[p] = 0., amount / op
                    fees += amount * cost
                if units[p] and (leave or final):
                    amount = units[p] * (op if leave else close)
                    cash[p], units[p] = amount * (1 - cost), 0.
                    fees += amount * cost
                    count += 1
                total += cash[p] + units[p] * close
            peak = max(peak, total)
            dd = max(dd, 1 - total / peak)
    return total, count, fees, dd


def report(data, minutes, days, end):
    step = minutes * 60
    start = end - days * 86400
    for p in PAIRS:
        if any(t not in data[p] for t in range(start-14400-step, end, step)):
            raise ValueError(f"Missing {p} candles or insufficient history")
    print(datetime.fromtimestamp(start, timezone.utc), "until (exclusive)",
          datetime.fromtimestamp(end, timezone.utc), minutes, "min")
    for name in ("breakout", "dip"):
        net, count, fees, dd = replay(data, minutes, days, end, name)
        gross = replay(data, minutes, days, end, name, 0)[0]
        print(name, f"net={net:.8f} gross={gross:.2f} roundtrips={count} costs={fees:.4f} drawdown={dd:.2%}")
    hold = sum(100/3 * data[p][end-step][1] / data[p][start][0] for p in PAIRS)
    print(f"hold net={hold*(1-COST)/(1+COST):.8f} cash=100")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=int, choices=[15, 60], default=15)
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--end", help="Exclusive UTC end YYYY-MM-DD, default today")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    end = datetime.strptime(args.end, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.end else now.replace(hour=0, minute=0, second=0, microsecond=0)
    if end > now or not 1 <= args.days <= 30:
        parser.error("Use 1-30 completed days")
    report({p: load(p, args.minutes) for p in PAIRS}, args.minutes, args.days, int(end.timestamp()))
