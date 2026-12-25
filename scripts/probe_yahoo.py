#!/usr/bin/env python3
"""Probe Yahoo Finance 5-minute data for the NIFTY 50 list (standard library only).

Usage (from the project folder):
    python scripts/probe_yahoo.py PATH_TO/ind_nifty50list.csv
    python scripts/probe_yahoo.py PATH_TO/ind_nifty50list.csv --limit 5   # quick test
    python scripts/probe_yahoo.py PATH_TO/ind_nifty50list.csv --detail RELIANCE   # where are the gaps?

Needs internet. Writes docs/yahoo_probe_report.md. Read-only: no orders, no keys.
Yahoo's chart endpoint is unofficial and may rate-limit or change.
"""
import argparse, csv, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
EXPECTED_BARS = 75  # 09:15 to 15:30 in 5-minute bars
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=5m&range=60d"
HEADERS = {"User-Agent": "Mozilla/5.0 (probe_yahoo.py)"}


def load_symbols(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [r["Symbol"].strip() for r in rows if r.get("Symbol", "").strip()]


def fetch(symbol):
    url = URL.format(sym=urllib.parse.quote(symbol + ".NS", safe=""))
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def analyse(payload):
    result = (payload.get("chart") or {}).get("result")
    if not result:
        err = (payload.get("chart") or {}).get("error")
        raise ValueError(f"no result: {err}")
    r = result[0]
    stamps = r.get("timestamp") or []
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    closes = q.get("close") or []
    per_day, null_bars = {}, 0
    for ts, c in zip(stamps, closes):
        if c is None:
            null_bars += 1
            continue
        day = datetime.fromtimestamp(ts, IST).date()
        per_day[day] = per_day.get(day, 0) + 1
    latest = datetime.fromtimestamp(stamps[-1], IST) if stamps else None
    short_days = sorted(d for d, n in per_day.items() if n < EXPECTED_BARS - 3)
    return {
        "bars": sum(per_day.values()),
        "days": len(per_day),
        "null_bars": null_bars,
        "latest": latest,
        "short_days": short_days,
    }


def detail(payload):
    """Print where the gaps are, for one symbol (diagnosis aid)."""
    from collections import Counter
    r = payload["chart"]["result"][0]
    stamps = r.get("timestamp") or []
    closes = ((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    ok_by_day, null_by_day, null_by_time, first_last = {}, Counter(), Counter(), {}
    for ts, c in zip(stamps, closes):
        t = datetime.fromtimestamp(ts, IST)
        d = t.date()
        if c is None:
            null_by_day[d] += 1
            null_by_time[t.strftime("%H:%M")] += 1
        else:
            ok_by_day[d] = ok_by_day.get(d, 0) + 1
            lo, hi = first_last.get(d, (t, t))
            first_last[d] = (min(lo, t), max(hi, t))
    days = sorted(ok_by_day)
    print(f"Dates: {days[0]} to {days[-1]} ({len(days)} dates with data)")
    print("Weekend dates with data:", [str(d) for d in days if d.weekday() >= 5] or "none")
    print("Days whose non-null bar count is not 75:",
          [(str(d), ok_by_day[d]) for d in days if ok_by_day[d] != 75][:12] or "none")
    print("Most common first bar:", Counter(v[0].strftime("%H:%M") for v in first_last.values()).most_common(2))
    print("Most common last bar:", Counter(v[1].strftime("%H:%M") for v in first_last.values()).most_common(2))
    print("Null bars by time of day (top 8):", null_by_time.most_common(8))
    print("Null bars by date (top 8):", [(str(d), n) for d, n in null_by_day.most_common(8)])


def probe(symbols, fetcher=fetch, sleep=1.0):
    out = []
    for i, s in enumerate(symbols):
        rec = {"symbol": s}
        for attempt in (1, 2):
            try:
                rec.update(analyse(fetcher(s)))
                rec["ok"] = True
                break
            except (urllib.error.URLError, ValueError, OSError, KeyError) as e:
                rec["ok"], rec["error"] = False, str(e)[:120]
                time.sleep(sleep * 2)
        out.append(rec)
        if i < len(symbols) - 1:
            time.sleep(sleep)
    return out


def report(recs):
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    ok = [r for r in recs if r["ok"]]
    bad = [r for r in recs if not r["ok"]]
    lines = [f"# Yahoo 5-minute probe ({now})", "",
             f"Symbols tested: {len(recs)}. OK: {len(ok)}. Failed: {len(bad)}.", "",
             "| Symbol | Status | Bars | Days | Latest bar (IST) | Null bars | Days with few bars |",
             "|---|---|---|---|---|---|---|"]
    for r in recs:
        if r["ok"]:
            lat = r["latest"].strftime("%Y-%m-%d %H:%M") if r["latest"] else "-"
            lines.append(f"| {r['symbol']} | ok | {r['bars']} | {r['days']} | {lat} | "
                         f"{r['null_bars']} | {len(r['short_days'])} |")
        else:
            lines.append(f"| {r['symbol']} | FAILED: {r.get('error','')} | - | - | - | - | - |")
    lines += ["", "Notes: a full session is 75 bars. 'Days with few bars' counts days with "
              "fewer than 72. Compare 'Latest bar' with the real time to judge data delay."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("--limit", type=int, default=0, help="test only the first N symbols")
    ap.add_argument("--detail", metavar="SYMBOL", help="print gap diagnosis for one symbol and exit")
    ap.add_argument("--out", default=os.path.join("docs", "yahoo_probe_report.md"))
    a = ap.parse_args(argv)
    if a.detail:
        detail(fetch(a.detail))
        return 0
    symbols = load_symbols(a.csv_path)
    if a.limit:
        symbols = symbols[: a.limit]
    recs = probe(symbols)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(report(recs))
    print(f"Wrote {a.out}: {sum(r['ok'] for r in recs)}/{len(recs)} ok")
    return 0 if all(r["ok"] for r in recs) else 1


if __name__ == "__main__":
    sys.exit(main())
