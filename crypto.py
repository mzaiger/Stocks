"""Crypto side of the Stock & Crypto Board.

Coins are ranked the way stocks are (Gainers, Losers, Most Active, Buzz), but crypto never closes, so this runs on EVERY workflow run:
nights, weekends and holidays included, when the stock part has nothing to do. stocks.py calls run() once per workflow run.

CoinGecko: price, 24-hour change, 24-hour dollar volume, market cap, rank and logo for the top 250 coins, in ONE request per run. A free Demo key in
    the GitHub secret COINGECKO_KEY is strongly recommended: CoinGecko's keyless API shares a small rate limit (about 5 calls a minute) per IP address
    and says it is not meant for scheduled polling, and GitHub's runners share IP addresses. Free plan: attribution required ("Data provided by
    CoinGecko", the page footer has it), 10,000 calls a month (this uses about 3,000).
CoinPaprika (no key): the fallback when CoinGecko refuses a run (HTTP 429 and the like).
ApeWisdom (no key): Reddit mention counts from its crypto list (BUZZ filter "all-crypto").
Gemini (secret GEMINI_KEY, see why.py): a short 'why is it trending' line per coin.
No FMP request is ever spent here, so the stock side's 250-a-day budget is untouched.

Own files, so nothing on the stock side changes shape:
    data/crypto.json             what the page reads
    state/crypto/snaps/*.json    one small snapshot per run (only as many as the time frames need)
    state/crypto/trending.json   when each coin first got on the board without going off it (the "35m ago" on a tile)
    state/crypto/profiles.json   a coin's website (CoinGecko), remembered for 30 days
    state/crypto/why.json        the 'why trending' lines
    state/crypto/meta.json       when the last pull happened and which source answered
Coins are keyed "BTC-USD" (symbol + "-USD", Yahoo Finance's own crypto symbol), so they can never collide with a stock ticker such as LINK.
"""
from __future__ import annotations

import json
import math
import os
import random
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote as urlquote

import requests

import why

# ---------- settings (all can be overridden with environment variables) ----------
ON = os.environ.get("CRYPTO", "1") != "0"                                    # CRYPTO=0 switches the crypto tiles off
INTERVAL = int(os.environ.get("INTERVAL_MIN", "15"))                         # minutes between runs (the same value the stock side uses)
CG_KEY = os.environ.get("COINGECKO_KEY", "").strip().strip("\"'")            # optional: a free CoinGecko Demo API key (GitHub secret COINGECKO_KEY)
COINS = max(10, min(250, int(os.environ.get("CRYPTO_COINS", "250"))))        # top coins by market cap that are looked at (one CoinGecko page holds 250)
LIST_N = int(os.environ.get("CRYPTO_LIST_SIZE", "50"))                       # coins on each of the gainers, losers and most-active lists
MIN_MCAP = float(os.environ.get("CRYPTO_MIN_MARKET_CAP", "100000000"))       # no micro-caps
MIN_DVOL = float(os.environ.get("CRYPTO_MIN_DOLLAR_VOLUME", "5000000"))      # dollars traded in the last 24 hours
MIN_MOVE = float(os.environ.get("CRYPTO_MIN_MOVE", "2"))                     # a coin counts as a gainer / loser once its 24-hour move is at least this many percent
BUZZ_FILTER = os.environ.get("CRYPTO_BUZZ_FILTER", "all-crypto")             # ApeWisdom community filter
BUZZ_PAGES = int(os.environ.get("CRYPTO_BUZZ_PAGES", "1"))                   # 100 tickers per page
PROFILES_PER_RUN = int(os.environ.get("COIN_PROFILES_PER_RUN", "1"))         # CoinGecko lookups per run for a coin's website (0 = none)
PROFILE_TTL_DAYS = int(os.environ.get("COIN_PROFILE_TTL_DAYS", "30"))        # how long a website is remembered
PROFILE_RETRY_DAYS = int(os.environ.get("COIN_PROFILE_RETRY_DAYS", "14"))    # retry a coin that had no website after this
RETRY_MIN = int(os.environ.get("CRYPTO_RETRY_MINUTES", "30"))                # after CoinGecko refuses a website lookup, wait this long before the next one
WHY_MAX = int(os.environ.get("CRYPTO_WHY_MAX_PER_RUN", "60"))                # coins per Gemini call (most important first)
OFF_TOLERANCE = int(os.environ.get("OFF_BOARD_TOLERANCE", "2"))              # snapshots a coin may miss and still count as "never went off the board"
EXCLUDE = {s.strip().upper() for s in os.environ.get("CRYPTO_EXCLUDE", "").split(",") if s.strip()}     # extra symbols to leave out
DATA = Path(os.environ.get("DATA_DIR", "data"))
STATE = Path(os.environ.get("STATE_DIR", "state")) / "crypto"

UA = {"User-Agent": "stock-board/1.0", "Accept": "application/json"}
CG_BASE = "https://api.coingecko.com/api/v3"
PAPRIKA_URL = "https://api.coinpaprika.com/v1/tickers"
APE_URL = "https://apewisdom.io/api/v1.0/filter/{flt}/page/{page}"
KIND = "-USD"

# Stablecoins and wrapped / staked copies repeat another asset's numbers and never "trend", so they stay off the board.
STABLE = set("USDT USDC DAI USDE USDS FDUSD TUSD USDD PYUSD BUSD USDP GUSD FRAX LUSD USD1 USDG RLUSD USDTB USDF CRVUSD GHO SUSDE SUSDS BFUSD USDY USYC BUIDL USTB USDM EURC EURT".split())
WRAPPED = set("WBTC WETH WBETH STETH WSTETH CBBTC CBETH WEETH EETH EZETH RSETH RETH METH LBTC SOLVBTC JITOSOL MSOL BNSOL WBNB WSOL".split())
WRAPPED_RE = re.compile(r"\b(wrapped|staked|restaked|bridged|binance-peg)\b", re.I)
DOLLAR_RE = re.compile(r"usd|dollar|stable|tether", re.I)


def set_dirs(data, state):
    """Point the crypto files somewhere else (the demo does this); the crypto state always lives in a crypto/ folder inside `state`."""
    global DATA, STATE
    DATA, STATE = Path(data), Path(state) / "crypto"


# ---------- small helpers ----------
def read(path, default):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError):
        return default


def write(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")


def num(v):
    if v is None or v == "":
        return None
    try:
        x = float(str(v).replace(",", "").replace("%", "").replace("$", ""))
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def sig(x, n=8):
    """Round to n significant digits: a price like 0.0000231 must not become 0.0."""
    return float(f"{x:.{n}g}") if x is not None else None


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def mean(vals):
    v = [x for x in vals if x is not None]
    return sum(v) / len(v) if v else None


def norm_sym(s):
    s = re.sub(r"[^A-Z0-9]", "", str(s or "").upper())
    return s if 1 <= len(s) <= 12 else None


def slug(s):
    s = str(s or "").strip()
    return s if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,80}", s) else None


def norm_site(w):
    w = str(w or "").strip()
    if not w:
        return None
    if not re.match(r"^https?://", w, re.I):
        w = "https://" + w
    m = re.match(r"^(https?://[A-Za-z0-9.-]+\.[A-Za-z]{2,})(/[^\s]*)?$", w[:200], re.I)
    if not m:
        return None
    path = m.group(2) or ""
    return "https://" + m.group(1).split("://", 1)[1].lower() + ("" if path == "/" else path)      # CoinGecko's links often end in a bare "/"


def get_json(url, params=None, headers=None, tries=2):
    status = 0
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers={**UA, **(headers or {})}, timeout=30)
            status = r.status_code
            if status == 200:
                return r.json(), 200
            if status == 429 or status >= 500:
                if i + 1 < tries:
                    time.sleep(4 * (i + 1))
                continue
            return None, status
        except requests.RequestException as e:         # never print the exception: its text contains the URL
            status = 0
            print(f"  network error ({type(e).__name__})")
            if i + 1 < tries:
                time.sleep(4 * (i + 1))
        except ValueError:
            return None, status
    return None, status


def cg_headers():
    return {"x-cg-demo-api-key": CG_KEY} if CG_KEY else {}


# ---------- price sources ----------
def coin_row(sym, name, p, c, rch, v, mc, rank, img, cid):
    """One coin as the rest of this file wants it, or None if it has no usable symbol or price."""
    sym, p = norm_sym(sym), num(p)
    if not sym or p is None or p <= 0:
        return None
    v, mc, rank = num(v), num(mc), num(rank)
    return {"sym": sym, "n": (str(name or "").strip()[:60] or None), "p": p, "c": num(c), "rch": num(rch),
            "v": v if v is not None and v >= 0 else None, "mc": mc if mc and mc > 0 else None, "mcr": int(rank) if rank and rank > 0 else None,
            "img": img if isinstance(img, str) and img.startswith("https://") and len(img) < 300 else None, "id": cid}


def fetch_coingecko():
    """The top coins by market cap in one request: [rows] or None."""
    data, st = get_json(f"{CG_BASE}/coins/markets", {"vs_currency": "usd", "order": "market_cap_desc", "per_page": COINS, "page": 1,
                                                     "sparkline": "false", "price_change_percentage": "24h"}, cg_headers())
    if not isinstance(data, list) or not data:
        print(f"  CoinGecko: no usable data (HTTP {st})" + (" - the COINGECKO_KEY was refused" if CG_KEY and st in (401, 403) else ""))
        return None
    rows = [coin_row(r.get("symbol"), r.get("name"), r.get("current_price"), r.get("price_change_percentage_24h"), r.get("price_change_24h"),
                     r.get("total_volume"), r.get("market_cap"), r.get("market_cap_rank"), r.get("image"), slug(r.get("id")))
            for r in data if isinstance(r, dict)]
    return [r for r in rows if r] or None


def fetch_paprika():
    """The same numbers from CoinPaprika (no key): [rows] or None. It has no CoinGecko id, so the CoinGecko link and website come from earlier runs."""
    data, st = get_json(PAPRIKA_URL, {"quotes": "USD", "limit": COINS})       # keyless: the top 2,000 coins; "limit" just shortens the answer
    if not isinstance(data, list) or not data:
        print(f"  CoinPaprika: no usable data (HTTP {st})")
        return None
    rows = []
    for r in data:
        if not isinstance(r, dict):
            continue
        rank = num(r.get("rank"))
        if not rank or rank < 1 or rank > COINS:
            continue
        q = (r.get("quotes") or {}).get("USD") or {}
        p, c = num(q.get("price")), num(q.get("percent_change_24h"))
        rch = p - p / (1 + c / 100) if p and c is not None and c > -100 else None
        pid = str(r.get("id") or "")
        row = coin_row(r.get("symbol"), r.get("name"), p, c, rch, q.get("volume_24h"), q.get("market_cap"), rank,
                       f"https://static.coinpaprika.com/coin/{pid}/logo.png" if re.fullmatch(r"[a-z0-9._-]+", pid) else None, None)
        if row:
            rows.append(row)
    return rows or None


def fetch_prices():
    """(rows, source) from CoinGecko, else CoinPaprika; (None, None) if both refuse."""
    rows = fetch_coingecko()
    if rows:
        return rows, "coingecko"
    rows = fetch_paprika()
    if rows:
        print("  CoinGecko refused this run: the numbers come from CoinPaprika")
        return rows, "coinpaprika"
    return None, None


def fetch_buzz():
    """Reddit mentions for coins (ApeWisdom's crypto list): [{"sym", "n", "m", "m24"}] or None."""
    out = {}
    for page in range(1, BUZZ_PAGES + 1):
        data, st = get_json(APE_URL.format(flt=BUZZ_FILTER, page=page), tries=2)
        res = data.get("results") if isinstance(data, dict) else None
        if not isinstance(res, list):
            print(f"  ApeWisdom crypto page {page}: no usable data (HTTP {st})")
            break
        for r in res:
            if not isinstance(r, dict):
                continue
            sym = norm_sym(re.sub(r"(\.X|-USD)$", "", str(r.get("ticker") or "").upper()))
            m = num(r.get("mentions"))
            if sym and m is not None and (sym not in out or m > out[sym]["m"]):
                out[sym] = {"sym": sym, "n": (str(r.get("name") or "").strip()[:60] or None), "m": int(m), "m24": int(num(r.get("mentions_24h_ago")) or 0)}
    return sorted(out.values(), key=lambda b: -b["m"]) or None


# ---------- filters ----------
def pegged(c):
    """Stablecoins and wrapped / staked copies."""
    sym, name = c["sym"], c.get("n") or ""
    if sym in STABLE or sym in WRAPPED or WRAPPED_RE.search(name):
        return True
    ch = c.get("c")
    return 0.97 <= c["p"] <= 1.03 and (ch is None or abs(ch) <= 0.6) and bool(DOLLAR_RE.search(f"{name} {sym}"))


def passes(c):
    if c.get("mc") is not None and c["mc"] < MIN_MCAP:
        return False
    if c.get("v") is not None and c["v"] < MIN_DVOL:
        return False
    return True


def universe(coins):
    """{"BTC-USD": row} for every coin that passes the filters. The biggest coin keeps a symbol that two coins share."""
    uni = {}
    for c in sorted(coins, key=lambda c: -(c.get("mc") or 0)):
        key = c["sym"] + KIND
        if key in uni or c["sym"] in EXCLUDE or pegged(c) or not passes(c):
            continue
        uni[key] = c
    return uni


# ---------- one snapshot ----------
def build_snapshot(now, coins, buzz, src, prow=None):
    """Every coin that is on a list: the top LIST_N gainers and losers (24-hour move of at least MIN_MOVE), the LIST_N most traded, and the coins
    Reddit talks about. rows = {"BTC-USD": {...}} with the ranks gr / lr / ar (lists) and br (Buzz), counted among the coins that passed the filters."""
    uni = universe(coins)
    prow = prow or {}

    def top(pred, keyf):
        return sorted((k for k, c in uni.items() if pred(c)), key=keyf)[:LIST_N]

    up = top(lambda c: c.get("c") is not None and c["c"] >= MIN_MOVE, lambda k: -uni[k]["c"])
    down = top(lambda c: c.get("c") is not None and c["c"] <= -MIN_MOVE, lambda k: uni[k]["c"])
    act = top(lambda c: c.get("v") is not None, lambda k: -uni[k]["v"])
    rows = {}

    def base(k):
        c = uni[k]
        d = {x: c[x] for x in ("n", "p", "c", "rch", "v", "mc", "mcr", "img", "id") if c.get(x) is not None}
        old = prow.get(k) or {}
        for x in ("id", "img"):                                   # CoinPaprika has no CoinGecko id: keep the one an earlier run knew
            if x not in d and old.get(x):
                d[x] = old[x]
        return d

    for i, k in enumerate(up, 1):
        rows.setdefault(k, base(k))["gr"] = i
    for i, k in enumerate(down, 1):
        rows.setdefault(k, base(k))["lr"] = i
    for i, k in enumerate(act, 1):
        rows.setdefault(k, base(k))["ar"] = i
    by_sym = {k[:-len(KIND)]: k for k in uni}
    br = 0
    for b in buzz or []:
        k = by_sym.get(b["sym"])
        if not k or "br" in rows.get(k, {}):
            continue
        br += 1
        d = rows.setdefault(k, base(k))
        d["m"], d["m24"], d["br"] = b["m"], b["m24"], br
    for d in rows.values():
        for x in ("p", "rch"):
            if d.get(x) is not None:
                d[x] = sig(d[x])
        if d.get("c") is not None:
            d["c"] = round(d["c"], 4)
        for x in ("v", "mc"):
            if x in d:
                d[x] = int(d[x])
    return {"t": iso(now), "src": src, "ok": {"g": 1, "l": 1, "a": 1, "b": int(bool(buzz))}, "rows": rows}


# ---------- streaks: how long a coin has been on the board ----------
def streak_step(streaks, rows, t):
    """One snapshot: a coin that is on the board keeps its start time; one that misses more than OFF_TOLERANCE snapshots in a row is dropped,
    so it starts a new run when it comes back."""
    for sym in list(streaks):
        if sym not in rows:
            streaks[sym]["m"] = streaks[sym].get("m", 0) + 1
            if streaks[sym]["m"] > OFF_TOLERANCE:
                del streaks[sym]
    for sym in rows:
        if sym in streaks:
            streaks[sym]["m"] = 0
        else:
            streaks[sym] = {"s": iso(t), "m": 0}
    return streaks


def snap_files():
    return sorted((STATE / "snaps").glob("*.json"))


def replay_streaks():
    streaks = {}
    for f in snap_files():
        sn = read(f, None)
        if sn:
            streak_step(streaks, sn["rows"], parse_iso(sn["t"]))
    return streaks


def update_streaks(rows, now):
    path = STATE / "trending.json"
    streaks = read(path, None)
    if streaks is None:                                          # first run: rebuild the runs from the saved snapshots
        streaks = replay_streaks()
    else:
        streak_step(streaks, rows, now)
    write(path, streaks)
    return streaks


def windows_for(i):
    """Time frames (minutes) the board is built for: only the latest snapshot by default, plus BOARD_WINDOWS (the same variable the stock board reads)."""
    extra = {int(x) for x in os.environ.get("BOARD_WINDOWS", "").replace(" ", "").split(",") if x.isdigit() and int(x) >= i}
    return sorted({i} | extra)


def prune(latest_t):
    """Keep only what the time frames need (plus a few snapshots): crypto runs round the clock, so a day of history would be 96 files."""
    keep_from = latest_t - timedelta(minutes=max(windows_for(INTERVAL)) + 3 * INTERVAL)
    for f in snap_files():
        s = read(f, None)
        if not s or parse_iso(s["t"]) < keep_from:
            f.unlink()


# ---------- scores (0 to 100), the same formulas as the stock board ----------
def gain_score(c):
    if c is None:
        return None
    return 0.0 if c < MIN_MOVE else min(100.0, 100 * math.log1p(c) / math.log1p(50))      # +50% or more = 100


def loss_score(c):
    if c is None:
        return None
    return 0.0 if c > -MIN_MOVE else min(100.0, 100 * math.log1p(-c) / math.log1p(50))     # -50% or worse = 100


def vol_score(dollars):
    return max(0.0, min(1.0, (math.log10(max(dollars, 1)) - 6) / 4)) * 100          # $1M = 0, $10B = 100


def snapshot_scores(s):
    rows, ok = s["rows"], s["ok"]
    max_m = max([r.get("m", 0) for r in rows.values()] or [0])
    out = {}
    for sym, r in rows.items():
        g = (gain_score(r.get("c")) or 0.0) if ok["g"] else None
        l = (loss_score(r.get("c")) or 0.0) if ok["l"] else None
        if not ok["a"]:
            a = None
        elif "ar" not in r or not r.get("v"):
            a = 0.0
        else:
            a = vol_score(r["v"])                                                    # v is dollars traded in 24 hours
        if not ok["b"]:
            b = None
        elif "m" not in r or max_m <= 0:
            b = 0.0
        else:
            b = 100 * math.log1p(r["m"]) / math.log1p(max_m)
        out[sym] = (g, l, a, b)
    return out


def importance_key(rows):
    """Sort key: coins on the most rankings first, then the best rank."""
    def key(sym):
        r = rows[sym]
        return (-sum(k in r for k in ("gr", "lr", "ar", "m")), min(r.get("gr", 999), r.get("lr", 999), r.get("ar", 999), r.get("br", 999)))
    return key


def build_board():
    """data/crypto.json from the saved snapshots (no API calls). None if there is no snapshot yet."""
    snaps = [x for x in (read(f, None) for f in snap_files()) if x]
    snaps.sort(key=lambda s: s["t"])
    if not snaps:
        return None
    wins = windows_for(INTERVAL)
    latest = snaps[-1]
    latest_t = parse_iso(latest["t"])
    board = {"updated": iso(datetime.now(timezone.utc)), "interval": INTERVAL, "windows": wins, "asof": latest["t"], "source": latest.get("src"), "snaps": {},
             "filters": {"min_market_cap": MIN_MCAP, "min_dollar_volume": MIN_DVOL, "min_move": MIN_MOVE, "coins": COINS},
             "sources": {k: bool(latest["ok"].get(k)) for k in ("g", "l", "a", "b")}, "coins": {}}
    profiles = read(STATE / "profiles.json", {})
    why_cache = read(STATE / "why.json", {})
    streaks = read(STATE / "trending.json", None)
    if streaks is None:
        streaks = replay_streaks()
    scored = [(parse_iso(s["t"]), s, snapshot_scores(s)) for s in snaps]

    last_seen, appear = {}, {}                                    # newest snapshot each coin appeared in, and every snapshot time it appeared in
    for t, s, _ in scored:
        for sym, r in s["rows"].items():
            last_seen[sym] = (t, r)
            appear.setdefault(sym, []).append(t)
    gap = timedelta(minutes=INTERVAL * 2.5)

    def trending_since(times):
        start = prev = times[-1]
        for t in reversed(times[:-1]):
            if prev - t > gap:
                break
            start = prev = t
        return start

    table = {}
    for w in wins:
        cutoff = latest_t - timedelta(minutes=w) + timedelta(minutes=INTERVAL / 2)
        part = [x for x in scored if x[0] >= cutoff]
        board["snaps"][str(w)] = len(part)
        for sym in {sym for _, s, _ in part for sym in s["rows"]}:
            gs, ls, as_, bs, seen = [], [], [], [], 0
            for _, s, sc in part:
                if sym in s["rows"]:
                    g, l, a, b = sc[sym]
                    seen += 1
                else:                                             # not on any list in this snapshot = not a mover
                    ok = s["ok"]
                    g, l, a, b = (0.0 if ok["g"] else None), (0.0 if ok["l"] else None), (0.0 if ok["a"] else None), (0.0 if ok["b"] else None)
                gs.append(g); ls.append(l); as_.append(a); bs.append(b)
            g, l, a, b = mean(gs), mean(ls), mean(as_), mean(bs)
            mv = [x for x in (g, l) if x is not None]
            mover = max(mv) if mv else None                       # a coin is a gainer or a loser, never both
            have = [x for x in (mover, a, b) if x is not None]
            on = sum(1 for x in (g, l, a, b) if x)                # rankings (tabs) the coin is on in this time frame
            allv = sum(have) / len(have) if len(have) >= 2 and on >= 2 else None     # All needs 2 of the 4 rankings
            table.setdefault(sym, {})[str(w)] = [None if x is None else round(x, 1) for x in (g, l, a, b, allv)] + [seen]

    for sym, per in table.items():
        if not any((v or 0) > 0 for arr in per.values() for v in arr[:5]):
            continue
        t, r = last_seen[sym]
        pf, wy = profiles.get(sym) or {}, why_cache.get(sym) or {}
        st = {"n": r.get("n"), "p": r.get("p"), "c": r.get("c"), "rch": r.get("rch"), "v": r.get("v"), "mc": r.get("mc"), "mcr": r.get("mcr"),
              "img": r.get("img"), "id": r.get("id"), "m": r.get("m"), "m24": r.get("m24"),
              "since": (streaks.get(sym) or {}).get("s") or iso(trending_since(appear[sym])), "web": pf.get("w"),
              "why": wy.get("d"), "why_t": wy.get("t") if wy.get("d") else None, "s": per}
        board["coins"][sym] = {k: v for k, v in st.items() if v is not None}
    write(DATA / "crypto.json", board)
    return board


# ---------- coin websites (CoinGecko coin page), cached for a long time ----------
def needs_profile(e, now):
    if not e:
        return True
    return (now - parse_iso(e["t"])).days >= (PROFILE_TTL_DAYS if e.get("w") else PROFILE_RETRY_DAYS)


def fetch_profiles(rows, meta, now):
    """Look up the website of the most important coins that are not cached yet: PROFILES_PER_RUN CoinGecko requests at most per run.
    A refusal (rate limit, key) stops the lookups for RETRY_MIN minutes; it never affects the snapshot."""
    if PROFILES_PER_RUN <= 0:
        return
    pm = meta.setdefault("profile", {})
    if pm.get("fail_t") and (now - parse_iso(pm["fail_t"])).total_seconds() < RETRY_MIN * 60:
        return
    prof = read(STATE / "profiles.json", {})
    prof = {s: e for s, e in prof.items() if (now - parse_iso(e["t"])).days < 365}
    todo = [s for s in sorted(rows, key=importance_key(rows)) if rows[s].get("id") and needs_profile(prof.get(s), now)][:PROFILES_PER_RUN]
    for sym in todo:
        data, st = get_json(f"{CG_BASE}/coins/{urlquote(rows[sym]['id'], safe='')}",
                            {"localization": "false", "tickers": "false", "market_data": "false", "community_data": "false",
                             "developer_data": "false", "sparkline": "false"}, cg_headers(), tries=1)
        if isinstance(data, dict):
            home = [h for h in ((data.get("links") or {}).get("homepage") or []) if isinstance(h, str) and h.strip()]
            prof[sym] = {"w": norm_site(home[0]) if home else None, "t": iso(now)}
            pm.pop("fail_t", None)
        elif st == 404:                                          # CoinGecko does not know this id: try again in a while
            prof[sym] = {"w": None, "t": iso(now)}
        else:
            pm["fail_t"] = iso(now)
            print(f"  coin website lookup refused (HTTP {st}); trying again in {RETRY_MIN} minutes")
            break
    write(STATE / "profiles.json", prof)


# ---------- one run ----------
def run(now=None, force=False):
    """Take one crypto snapshot and rebuild data/crypto.json. Returns 0 on success, 1 if nothing could be saved (the old numbers then stay on the page)."""
    if not ON:
        return 0
    now = now or datetime.now(timezone.utc)
    meta = read(STATE / "meta.json", {})
    try:
        last = parse_iso(meta["last"]) if meta.get("last") else None
    except (KeyError, ValueError, TypeError):
        last = None
    if not force and last and (now - last).total_seconds() < INTERVAL * 0.4 * 60:
        print("Crypto: the last pull was less than 40% of an interval ago (a duplicate trigger?): skipping.")
        return 0
    print("Crypto:")
    coins, src = fetch_prices()
    if not coins:
        print("  no price source answered: the coin tiles keep their last values")
        return 1
    buzz = fetch_buzz()
    files = snap_files()
    prev = read(files[-1], None) if files else None
    snap = build_snapshot(now, coins, buzz, src, (prev or {}).get("rows"))
    if not snap["rows"]:
        print("  no coin passed the filters: nothing saved")
        return 1
    write(STATE / "snaps" / (now.strftime("%Y%m%dT%H%M%SZ") + ".json"), snap)
    update_streaks(snap["rows"], now)
    r = snap["rows"].values()
    print(f"  Snapshot {snap['t']} [{src}]: {len(snap['rows'])} coins (gainers {sum('gr' in x for x in r)}, losers {sum('lr' in x for x in r)}, "
          f"active {sum('ar' in x for x in r)}, buzz {sum('m' in x for x in r)})")
    try:
        fetch_profiles(snap["rows"], meta, now)
    except Exception as e:                                       # a failed website lookup must never lose the snapshot
        print(f"  coin website step failed ({type(e).__name__}); continuing")
    try:
        why.update({s: {**x, "k": "c"} for s, x in snap["rows"].items()}, now, STATE, importance_key(snap["rows"]), limit=WHY_MAX)
    except Exception as e:                                       # nor must a failed "why trending" step
        print(f"  why-trending step failed ({type(e).__name__}); continuing")
    prune(now)
    build_board()
    meta.update(last=iso(now), src=src)
    write(STATE / "meta.json", meta)
    return 0


# ---------- commands used by stocks.py: check and demo ----------
def check():
    """python stocks.py check calls this: one request to each crypto source, printed."""
    print("Crypto (no FMP requests):")
    print("  COINGECKO_KEY: " + ("set (CoinGecko Demo key)" if CG_KEY else "NOT set (CoinGecko says its keyless API is not meant for scheduled polling and shares about 5 calls a minute per IP address, so runs may fall back to CoinPaprika; a free Demo key is recommended)"))
    cg = fetch_coingecko()
    print("  CoinGecko markets: " + (f"{len(cg)} coins, first {cg[0]['sym']} ${cg[0]['p']:,} ({cg[0]['c'] if cg[0]['c'] is not None else '?'}% in 24h), "
                                     f"{sum(1 for r in cg if r['img'])} logos" if cg else "not available from here"))
    pp = fetch_paprika()
    print("  CoinPaprika (fallback): " + (f"{len(pp)} coins, first {pp[0]['sym']} ${pp[0]['p']:,}" if pp else "not available from here"))
    buzz = fetch_buzz()
    print("  ApeWisdom crypto list: " + (f"{len(buzz)} tickers, most talked about {buzz[0]['sym']} ({buzz[0]['m']} mentions)" if buzz else "not available from here"))
    rows = cg or pp
    if rows:
        print(f"  Coins that pass the filters (market cap >= ${MIN_MCAP:,.0f}, 24h dollars traded >= ${MIN_DVOL:,.0f}, no stablecoins or wrapped / staked copies): {len(universe(rows))} of {len(rows)}")


def demo():
    """Fake coins for previewing (python stocks.py demo calls this after it has pointed DATA / STATE at demo_data / demo_state)."""
    for p in (STATE, DATA / "crypto.json"):
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            p.unlink()
    rnd = random.Random(11)
    cg = "https://coin-images.coingecko.com/coins/images/"
    spec = [("BTC", "Bitcoin", 96500, 1.9e12, 4.2e10, cg + "1/large/bitcoin.png", "bitcoin"), ("ETH", "Ethereum", 3650, 4.4e11, 2.1e10, cg + "279/large/ethereum.png", "ethereum"),
            ("XRP", "XRP", 2.35, 1.35e11, 5.5e9, None, "ripple"), ("SOL", "Solana", 218, 1.05e11, 5.8e9, cg + "4128/large/solana.png", "solana"),
            ("DOGE", "Dogecoin", 0.41, 6.0e10, 4.1e9, cg + "5/large/dogecoin.png", "dogecoin"), ("ADA", "Cardano", 1.02, 3.6e10, 1.4e9, cg + "975/large/cardano.png", "cardano"),
            ("TRX", "TRON", 0.27, 2.3e10, 8e8, None, "tron"), ("AVAX", "Avalanche", 41, 1.7e10, 9e8, None, "avalanche-2"),
            ("SHIB", "Shiba Inu", 0.0000231, 1.4e10, 1.2e9, None, "shiba-inu"), ("LINK", "Chainlink", 24.5, 1.5e10, 1.1e9, None, "chainlink"),
            ("DOT", "Polkadot", 7.9, 1.2e10, 5e8, None, "polkadot"), ("SUI", "Sui", 4.3, 1.3e10, 1.9e9, None, "sui"),
            ("PEPE", "Pepe", 0.0000189, 7.9e9, 2.2e9, None, "pepe"), ("NEAR", "NEAR Protocol", 5.4, 6.5e9, 7e8, None, "near"),
            ("UNI", "Uniswap", 13.8, 8.3e9, 4e8, None, "uniswap"), ("APT", "Aptos", 9.6, 4.6e9, 3e8, None, "aptos"),
            ("ICP", "Internet Computer", 11.2, 5.4e9, 2e8, None, "internet-computer"), ("HBAR", "Hedera", 0.29, 1.1e10, 4.5e8, None, "hedera-hashgraph"),
            ("LTC", "Litecoin", 104, 7.8e9, 9e8, None, "litecoin"), ("BCH", "Bitcoin Cash", 520, 1.0e10, 6e8, None, "bitcoin-cash"),
            ("RENDER", "Render", 7.1, 3.7e9, 3.3e8, None, "render-token"), ("FET", "Artificial Superintelligence Alliance", 1.3, 3.4e9, 4.4e8, None, "fetch-ai"),
            ("INJ", "Injective", 24, 2.3e9, 2.0e8, None, "injective-protocol"), ("ARB", "Arbitrum", 0.75, 3.0e9, 3.1e8, None, "arbitrum"),
            ("OP", "Optimism", 1.9, 2.3e9, 2.4e8, None, "optimism"), ("BONK", "Bonk", 0.0000335, 2.6e9, 6.1e8, None, "bonk"),
            ("WIF", "dogwifhat", 1.9, 1.9e9, 5.2e8, None, "dogwifcoin"), ("TON", "Toncoin", 5.7, 1.4e10, 3.2e8, None, "the-open-network"),
            ("XLM", "Stellar", 0.43, 1.3e10, 6.5e8, None, "stellar"), ("AAVE", "Aave", 320, 4.8e9, 5.5e8, None, "aave"),
            ("ATOM", "Cosmos", 6.2, 2.4e9, 1.5e8, None, "cosmos"), ("FIL", "Filecoin", 4.9, 3.1e9, 2.5e8, None, "filecoin"),
            ("SEI", "Sei", 0.52, 1.6e9, 2.8e8, None, "sei-network"), ("TIA", "Celestia", 5.1, 1.4e9, 1.8e8, None, "celestia"),
            ("ENA", "Ethena", 0.88, 2.5e9, 3.4e8, None, "ethena"), ("PENGU", "Pudgy Penguins", 0.044, 2.7e9, 9.1e8, None, "pudgy-penguins"),
            ("TRUMP", "Official Trump", 24.3, 4.9e9, 1.2e9, None, "official-trump"), ("VIRTUAL", "Virtuals Protocol", 1.8, 1.2e9, 2.2e8, None, "virtual-protocol")]
    st = {s[0]: {"p": s[2], "drift": rnd.uniform(-0.6, 0.9), "w": rnd.uniform(0.5, 2.2), "day": max(-24.0, min(30.0, rnd.gauss(0.8, 4.0) * (rnd.choice([2, 3, 4]) if rnd.random() < 0.25 else 1)))} for s in spec}
    heat = {s[0]: rnd.random() ** 2 * 900 for s in spec}
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    prev_rows = {}
    for t in [now - timedelta(minutes=INTERVAL * (3 - i)) for i in range(4)]:
        coins = []
        for rank, (sym, name, p0, mc, vol, img, cid) in enumerate(spec, 1):
            v = st[sym]
            v["day"] += rnd.gauss(v["drift"], 0.35 * v["w"])                      # the 24-hour change drifts from snapshot to snapshot
            p = p0 * (1 + v["day"] / 100)
            heat[sym] = max(5, heat[sym] * rnd.uniform(0.85, 1.2))
            coins.append(coin_row(sym, name, p, v["day"], p - p / (1 + v["day"] / 100), vol * rnd.uniform(0.7, 1.4), mc * (1 + v["day"] / 100), rank, img, cid))
        buzz = [{"sym": s, "n": None, "m": int(heat[s]), "m24": int(heat[s] * rnd.uniform(0.6, 1.3))} for s in sorted(heat, key=lambda s: -heat[s])[:30]]
        snap = build_snapshot(t, coins, buzz, "demo", prev_rows)
        write(STATE / "snaps" / (t.strftime("%Y%m%dT%H%M%SZ") + ".json"), snap)
        update_streaks(snap["rows"], t)
        prev_rows = snap["rows"]
    sites = {"BTC-USD": "bitcoin.org", "ETH-USD": "ethereum.org", "SOL-USD": "solana.com", "DOGE-USD": "dogecoin.com", "ADA-USD": "cardano.org", "LINK-USD": "chain.link", "UNI-USD": "uniswap.org"}
    write(STATE / "profiles.json", {s: {"w": "https://" + d, "t": iso(now)} for s, d in sites.items()})
    texts = ["Up on heavy trading after reports of a new exchange listing; Reddit chatter is up sharply from yesterday.",
             "Moving with the wider market on above-average volume; no clear news was found in the headlines.",
             "Reportedly rising after a protocol upgrade went live, with trading volume well above its recent level.",
             "Down in the last 24 hours as traders took profits following the recent rally; no clear news was found."]
    keys = list(prev_rows)
    write(STATE / "why.json", {k: {"d": texts[i % len(texts)], "t": iso(now - timedelta(minutes=3 * (i % 5)))} for i, k in enumerate(keys[:30])})
    b = build_board()
    return len(b["coins"]) if b else 0
