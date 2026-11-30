import os, json, requests
from datetime import datetime, timezone

WEBHOOK = os.environ["DISCORD_WEBHOOK"]
PAIR = "XBTUSD"
MANUAL = json.loads(os.environ.get("ZONES") or "[]")

def ohlc(interval):
    r = requests.get("https://api.kraken.com/0/public/OHLC",
                     params={"pair": PAIR, "interval": interval}, timeout=20).json()
    rows = next(v for k, v in r["result"].items() if k != "last")
    return [(float(x[2]), float(x[3]), float(x[4])) for x in rows]  # high, low, close

def pivots(c, n):
    out = []
    for i in range(n, len(c) - n):
        w = c[i - n:i + n + 1]
        if c[i][0] == max(x[0] for x in w): out.append(c[i][0])
        if c[i][1] == min(x[1] for x in w): out.append(c[i][1])
    return out

def cluster(levels, tol=0.01):
    groups = []
    for p in sorted(levels):
        if groups and p <= groups[-1][0] * (1 + tol):
            groups[-1].append(p)
        else:
            groups.append([p])
    return [(min(g) * 0.998, max(g) * 1.002, len(g)) for g in groups]

def post(text):
    requests.post(WEBHOOK, json={"content": text}, timeout=15)

d1, h4, m5 = ohlc(1440), ohlc(240), ohlc(5)[-3:]
prev, cur = m5[-2], m5[-1]
price = cur[2]

zones = cluster(pivots(d1, 4) + pivots(h4, 6))
zones = [z for z in zones if z[2] >= 2 and abs((z[0] + z[1]) / 2 - price) / price < 0.10]
for pair, lo, hi, name in MANUAL:
    zones.append((lo, hi, 0))

now = datetime.now(timezone.utc)
if now.hour == 5 and now.minute < 5:
    lines = [f"{lo:,.0f}-{hi:,.0f} ({n} touches)" for lo, hi, n in sorted(zones)]
    post(f"Daily zones (BTC {price:,.0f}):\n" + "\n".join(lines))

for lo, hi, n in zones:
    touched = lambda c: c[0] >= lo and c[1] <= hi
    if touched(cur) and not touched(prev):
        kind = "support" if prev[2] > hi else "resistance" if prev[2] < lo else "zone"
        post(f"ZONE ALERT: BTC {price:,.0f} reached {kind} {lo:,.0f}-{hi:,.0f} ({n} touches)")
