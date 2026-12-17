"""EUR paper experiment. Python 3.10+, standard library. No keys or order API.
Run python paper_eur.py for a fixed historical check and forward results
through yesterday UTC. Rerun to reconstruct the ledger from public candles.
Assumes fractional units, 0.40% fee + 0.10% slippage per side, no minimum
order, no taxes. Three separate equal cash sleeves. No leverage or shorts.
Illustrative 20-day momentum, independent of the Astra runner.
"""
from datetime import date, datetime, timedelta, timezone
import json
from math import isfinite
from urllib.request import urlopen

DAY = timedelta(days=1)
SYMBOLS = ("XBT", "ETH", "SOL")
START = date(2026, 12, 18)
COST = 0.005


def candles(symbol, today):
    url = f"https://api.kraken.com/0/public/OHLC?pair={symbol}EUR&interval=1440"
    with urlopen(url, timeout=30) as response:
        payload = json.load(response)
    if payload["error"]:
        raise ValueError(payload["error"])
    rows, = [v for k, v in payload["result"].items() if k != "last"]
    day = lambda row: datetime.fromtimestamp(row[0], timezone.utc).date()
    if day(rows[-1]) != today:
        raise ValueError(f"{symbol}: stale or inconsistent feed")
    data = {}
    for row in rows[:-1]:
        prices = float(row[1]), float(row[4])
        if day(row) in data or not all(isfinite(p) and p > 0 for p in prices):
            raise ValueError(f"{symbol}: invalid data")
        data[day(row)] = prices
    return data


def simulate(data, start, days, hold=False, cost=COST):
    # Yesterday's close vs 20 days earlier. Fill at the next open.
    cash = dict.fromkeys(SYMBOLS, 100 / 3)
    units = dict.fromkeys(SYMBOLS, 0.0)
    peak, drawdown, costs, trades = 100., 0., 0., []
    for i in range(days):
        d = start + i * DAY
        value = 0.
        for s in SYMBOLS:
            prices = data[s]
            op, close = prices[d]
            want = hold or prices[d-DAY][1] > prices[d-21*DAY][1]
            if want and cash[s]:
                amount = cash[s] / (1 + cost)
                units[s], cash[s] = amount / op, 0.
                costs += amount * cost
                trades.append((str(d), s, "BUY", op))
            if units[s] and (not want or i == 29):
                px = op if not want else close
                amount = units[s] * px
                cash[s], units[s] = amount * (1 - cost), 0.
                costs += amount * cost
                trades.append((str(d), s, "SELL", px))
            value += cash[s] + units[s] * close
        peak = max(peak, value)
        drawdown = max(drawdown, 1 - value / peak)
    return value, costs, drawdown, trades


def report(data, start, days):
    print(start, "through", start + (days-1)*DAY, "UTC")
    for hold in (False, True):
        v, c, dd, trades = simulate(data, start, days, hold)
        print("Hold" if hold else "Momentum", f"EUR {v:.2f}, costs {c:.2f}, max daily drawdown {dd:.2%}, fills {len(trades)}")
        if not hold:
            for trade in trades:
                print(*trade)


if __name__ == "__main__":
    today = datetime.now(timezone.utc).date()
    data = {s: candles(s, today) for s in SYMBOLS}
    report(data, date(2026, 11, 17), 30)
    days = min(30, (today - START).days)
    if days > 0:
        report(data, START, days)
    else:
        print("No completed forward days yet.")
