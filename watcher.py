import os, json, requests

WEBHOOK = os.environ["DISCORD_WEBHOOK"]
ZONES = json.loads(os.environ["ZONES"])

def candles(pair):
    r = requests.get("https://api.kraken.com/0/public/OHLC",
                     params={"pair": pair, "interval": 5}, timeout=20).json()
    rows = next(v for k, v in r["result"].items() if k != "last")
    return [(float(x[2]), float(x[3]), float(x[4])) for x in rows[-3:]]  # high, low, close

for pair, lo, hi, name in ZONES:
    prev, cur = candles(pair)[-2:]
    touched = lambda c: c[0] >= lo and c[1] <= hi
    if touched(cur) and not touched(prev):
        requests.post(WEBHOOK, json={"content":
            f"ZONE ALERT: {pair} at {cur[2]:,.0f} entered {name} ({lo:,}-{hi:,})"}, timeout=15)
