# Stock & Crypto Board

A static stock board in the same style as Movie Board, with crypto coins ranked alongside the stocks (see [Crypto](#crypto)). It ranks stocks by three scores, like Movie Board ranks by Rotten Tomatoes, IMDb and Box Office:

| Tab | Like (Movies) | Score (0 to 100) | Source |
|---|---|---|---|
| **Gainers** | Rotten Tomatoes | Price gain since the previous close, for any stock on the board up at least 1% | FMP, Yahoo |
| **Losers** | (none) | Price drop since the previous close, for any stock on the board down at least 1% | FMP, Yahoo |
| **Most Active** | IMDb | Dollars traded (price x volume), for stocks on FMP's most-active list | FMP |
| **Buzz** | Box Office | Reddit mentions in the last 24 hours | ApeWisdom |
| **All** | All | The price-move score (Gainers or Losers, whichever applies), Most Active and Buzz averaged evenly, **only for stocks on at least 2 of the 4 rankings** | |

On top of the ranked tabs, the **All** tab starts with three **index tiles** (S&P 500, Dow, Nasdaq) that are not ranked: they carry ranks 0.1, 0.2 and 0.3 so they sit above #1 (see [Index tiles](#index-tiles-sp-500-dow-nasdaq)).

**Crypto coins** go through the same four rankings (the table above; a coin's change and volume are over the last 24 hours). The page has a **Show** control (Both / Stocks / Crypto) and every coin tile carries a CRYPTO badge. Crypto never closes, so coins update on every run, nights and weekends included, and cost no FMP requests (see [Crypto](#crypto)).

A Google Apps Script timer (the same pattern as SlickDealsTracker) triggers a GitHub Actions workflow every 15 minutes, around the clock. Every run takes a **crypto** snapshot and, while a stock trading session is open (since 6 December 2026 that is nearly round the clock on business days: Sunday 9 PM to Friday 8 PM Eastern, see [When it runs](#when-it-runs)), a **stock** snapshot, and commits them as JSON. `index.html` (GitHub Pages) reads `data/board.json` and `data/crypto.json`.

## API key (GitHub secret)

| Secret name | Service | Used for |
|---|---|---|
| `FMP_Key` | [Financial Modeling Prep](https://site.financialmodelingprep.com/developer) (free plan, 250 requests/day) | Biggest gainers, biggest losers, most actives, company websites (profile); the screener and batch quote only if your plan allows them |
| `GEMINI_KEY` | Google Gemini (the same secret name TrendingTopics and SportsDashboard use) | The "why is it trending" line on each tile. Optional: without it the tiles simply have no line |
| `COINGECKO_KEY` | [CoinGecko](https://www.coingecko.com/en/api) (free Demo key) | Coin prices, 24-hour changes, volumes and logos. **Optional but strongly recommended**: without it the keyless API is used, which CoinGecko says is not meant for scheduled polling (about 5 calls a minute shared per IP address, and GitHub's servers share IP addresses), so runs fall back to CoinPaprika. See [Crypto](#crypto) |

Add them under **Settings > Secrets and variables > Actions**. ApeWisdom, CoinPaprika, Yahoo Finance (quotes and headlines) and Google News need no key. Locally, set environment variables with the same names.

## Files

| File | What it is |
|---|---|
| `index.html` | The page: tabs, Newest / Ranking sort, Show (Both / Stocks / Crypto), favorites, stock and coin tiles |
| `stocks.py` | Does the work. `run` (one stock snapshot while the market trades, then one crypto snapshot through `crypto.py`), `rebuild` (boards from saved snapshots, no key), `check` (test the APIs), `demo` (fake stocks and coins for previewing) |
| `why.py` | Fetches recent headlines and makes the one Gemini call per run that writes the "why is it trending" lines (one more call per run for the coins) |
| `crypto.py` | The crypto half: CoinGecko (CoinPaprika as the fallback) and ApeWisdom's crypto list, own snapshots, scores, streaks and `data/crypto.json`. Called by `stocks.py run` on every run |
| `.github/workflows/stocks.yml` | Runs on a `repository_dispatch` event (`trigger-stocks-pull`) or manually; no cron schedule. The stock half exits by itself when the market session is closed; the crypto half runs every time |
| `apps-script/Code.gs` | The Google Apps Script timer that sends the event. Paste it into script.google.com |
| `data/board.json` | What the page reads: every stock on the latest snapshot with its numbers and scores, plus the `indices` block for the index tiles, rebuilt on each run |
| `data/crypto.json` | What the page reads for the coins: every coin on the latest crypto snapshot with its numbers and scores, rebuilt on every run (see [Crypto](#crypto)) |
| `state/snaps/*.json` | One small file per snapshot, kept for about a day (for "trending since"), then deleted |
| `state/usage.json` | FMP requests spent today (the day turns over at 8:30 PM Eastern) and when the lists were last asked for |
| `state/lists.json` | FMP's three lists (gainers, losers, most active) as last read. Outside the regular session they are read about once an hour and this copy is used in between |
| `state/meta.json` | Cached quote info, and which optional FMP endpoints the plan does not allow today |
| `state/profiles.json` | Company website and market cap from FMP's company profile, remembered for 30 days (14 days if a company had no website) |
| `state/why.json` | The "why trending" line for each stock and when it was written |
| `state/indices.json` | The newest Yahoo quote for each index tile (level, change, previous close, open, high, low, 52-week range, quote time), refreshed every run |
| `state/trending.json` | When each stock first got on the board (without going off it), for the "35m ago" on the tile |
| `state/crypto/` | The crypto half's own state: `snaps/`, `trending.json`, `profiles.json`, `why.json`, `meta.json` (see [Crypto](#crypto)) |
| `requirements.txt` | `requests`, `tzdata`, `curl_cffi` |

## First run

1. Add the `FMP_Key` secret.
2. **Actions > Update stocks > Run workflow**, tick **Run even when the market is closed**. This makes one snapshot outside market hours so you can see it work.
3. Optional: `FMP_Key=... python stocks.py check` prints what each API returned (HTTP status, row count, field names). It uses 5 of the day's 250 requests (gainers, actives, batch quote, quote, profile). Run it if a tab looks empty. It also tries the crypto sources (CoinGecko, CoinPaprika, ApeWisdom's crypto list; they cost no FMP requests) and says whether `COINGECKO_KEY` is set.
4. Turn on GitHub Pages for the repo. To preview with fake data first: `python stocks.py demo`, then `python -m http.server` and open `http://localhost:8000/index.html?data=demo_data`.
5. Set up the Apps Script timer (next section). It now sends the event around the clock so that coins update at night and on weekends: if you have an older copy of `Code.gs` in Apps Script, paste the new one over it.
6. Recommended: create a free CoinGecko Demo key and save it as the secret `COINGECKO_KEY` (see [Crypto](#crypto)).

## Timing (Google Apps Script)

GitHub's cron schedule is not used. `apps-script/Code.gs` sends a `repository_dispatch` event, the same way SlickDealsTracker works:

| Function | What it does |
|---|---|
| `triggerStocks` | The function your **15-minute trigger runs**. It sends `trigger-stocks-pull` to the repo on **every** tick, day and night, weekends and holidays included, because crypto never closes. `stocks.py` itself checks the real Eastern time (so daylight saving is handled) and skips the stock half when no stock session is open: it runs Sunday 9:00 PM to Friday 8:00 PM, not from 8:00 to 9:00 PM and not on market holidays (before 6 December 2026: Monday to Friday, 4:00 AM to 8:00 PM). The stock schedule lives only in `session_of()` in `stocks.py`, so there is nothing to keep in sync |
| `testStocks` | Run by hand once: sends the event even when the market is closed (the workflow gets `force = true`) |
| `sendStocksDispatch_` | Helper that calls the GitHub API. Never run it directly |

Setup:

1. At [script.google.com](https://script.google.com/home/) open the project you use for the timers and paste in `apps-script/Code.gs`, **at the top level of the file** (not inside another function). Check the `STOCKS_REPO` line (`mzaiger/Stocks`) matches the repo's real name, and save. (Older copies of this file had a `STOCKS_OVERNIGHT_FROM` line and only sent the event while stocks trade. Both are gone: the script no longer decides when stocks trade, so nothing in it has to match `OVERNIGHT_FROM` in the workflow any more.)
2. **Project Settings > Script Properties**: the `GITHUB_TOKEN` property. If it is the token you already use for SlickDealsTracker and it has the `repo` scope, it works for this repo too and you add nothing. A new fine-grained token needs access to this repo with **Contents: Read and write**.
3. Choose `testStocks` in the function dropdown and click Run; approve the permissions. In **Executions** you want "Stocks workflow dispatched." (HTTP 204), and an "Update stocks" run should appear under the repo's Actions tab. HTTP 401 or 403 means the token; 404 means the repo name or the token's access to it.
4. On the **Triggers** page (clock icon) make sure there is **one** time-driven trigger, every 15 minutes, that runs `triggerStocks`. If you already have a 15-minute trigger, change its function to `triggerStocks` instead of adding a second one.

Notes:
* Apps Script fires "every 15 minutes" at slightly irregular moments, and the snapshot windows allow for that. `stocks.py` also skips any run that comes less than 40% of an interval after the previous one, so a double trigger or an extra manual run cannot burn the FMP limit. `crypto.py` has the same 40% guard for its own pulls.
* The Apps Script no longer mirrors the stock schedule or the NYSE holiday calendar: it sends the event on every tick and `stocks.py` (which has the calendar built in) decides whether the stock half runs, so a run outside the stock schedule is crypto only and makes no stock API call. To switch overnight stock runs off, set `OVERNIGHT: "0"` in the workflow. If you keep an older `Code.gs` that only sends the event while stocks trade, nothing breaks: the coins then simply update only during those hours.
* The Calendar permission some people see in the prompt does not come from this file; the permission prompt covers everything in the project. This file only uses an external request (to GitHub) and the script property.
* `repository_dispatch` workflows only run from the repo's default branch.

## All the limits per run (15-minute interval)

| Service | Requests per run | Per day (up to 92 runs) | Limit |
|---|---|---|---|
| FMP | 3 (gainers, losers, actives) on the runs that read the lists (every run in the regular session, about once an hour at other times), plus up to 4 profile lookups and a few single quotes if the budget allows | about 130 for the lists plus the optional ones, capped by the script | 250 per day |
| ApeWisdom | 1 for stocks (only on a run with a stock session) | 92 | none stated |
| ApeWisdom (crypto list) | 1, on every run | 96 | none stated |
| CoinGecko | 1 (the top 250 coins), plus up to `COIN_PROFILES_PER_RUN` (default 1) website lookup for a coin not cached yet | about 100 (96 runs, round the clock) plus the lookups while the cache fills | Demo key: 10,000 calls a month (this uses about 3,000 a month), 100 a minute. Keyless: about 5 a minute shared per IP address, not meant for scheduled polling. Free plan needs attribution (the page footer has it) |
| CoinPaprika | 1, only on a run where CoinGecko refused | 0 on a normal day | keyless, 20,000 requests a month on the free plan |
| Yahoo index quotes | 3 (cookie, crumb, one batch quote for the three indices and their three ETFs), plus up to 3 chart lookups only for an index the batch missed | about 280 | same unofficial feed as below |
| Yahoo quotes | 3 (cookie, crumb, batch quote) plus up to 60 one-by-one lookups only for stocks the batch missed | about 280 to 7,000 | not published; about 2,000 per hour per IP is reported |
| Yahoo / Google News headlines | 1 or 2 per stock that needs a "why trending" line (at most 25) | a few hundred | none stated |
| **Gemini** | **1 call per run, rewriting the line for every stock on the board, and 1 more per run for the coins (at most 60)** | **92 + 96** | free tier is reported at about 500 per day and 10 per minute for the flash-lite models; Google shows the real figures in AI Studio |
| GitHub Actions | 1 run (stocks and crypto together) | 96 (every tick, day and night; the stock half only works in a session) | unlimited for public repos |
| Google Apps Script | 1 call | 96 | well inside its quotas |

Gemini only goes over the limit if a model is unavailable: the chain `3.5 -> 3.1 -> 2.5 flash-lite` then makes up to 3 attempts for that run. A call carries at most `WHY_MAX_PER_RUN` (100) stocks, roughly 20,000 to 30,000 input tokens. To cut calls, set `WHY_TTL_HOURS=4` (only stocks with no line or a 4-hour-old line are sent); to cut the size of a call, lower `WHY_MAX_PER_RUN`. The headline feeds are fetched 6 at a time (`NEWS_WORKERS`), about 100 to 200 small requests per run.

## When it runs

From **Sunday 6 December 2026** Nasdaq and NYSE Arca trade 23 hours a day, five days a week (the exchanges call it 23x5; it is not 24/7). The board follows them in real Eastern time, so EST and EDT both work. Each snapshot is labelled with its session:

| Session | Eastern time | Badge on a tile |
|---|---|---|
| Overnight | 9:00 PM to 4:00 AM | **ON** |
| Pre-market | 4:00 AM to 9:30 AM | **Pre** |
| Regular | 9:30 AM to 4:00 PM | (none) |
| After-hours | 4:00 PM to 8:00 PM | **AH** |
| Pause | 8:00 PM to 9:00 PM | no snapshot |

* **Sunday 9:00 PM to Friday 8:00 PM**, with the one-hour pause every weeknight (the exchanges use it for clearing and maintenance) and nothing from Friday 8:00 PM to Sunday 9:00 PM. `stocks.py` checks the real Eastern time; outside the schedule the stock half of a run exits immediately without calling any stock API (the crypto half still runs, see the next bullet).
* **Crypto is not on this schedule.** Crypto never closes, so every run also takes a crypto snapshot: in the 8:00 to 9:00 PM pause, on weekends, on holidays, whatever the stock session. Outside the stock schedule a run is crypto only. See [Crypto](#crypto).
* **Holidays** follow the exchanges' rule: on a weekday holiday the market closes at 8:00 PM the evening before and reopens at 9:00 PM on the holiday itself (that overnight session already belongs to the next trading day); when the holiday is a Friday, trading resumes on Sunday at 9:00 PM. The NYSE holiday calendar is built in (New Year's, MLK, Presidents, Good Friday, Memorial, Juneteenth, July 4, Labor, Thanksgiving, Christmas, with the weekend rules). Early-close days are not special-cased.
* **Before 6 December 2026** nothing runs overnight and the old window (Monday to Friday, 4:00 AM to 8:00 PM) applies. The launch time is `OVERNIGHT_FROM` in the workflow `env`: if the exchanges move the date, change it there. `OVERNIGHT: "0"` goes back to the old window for good.
* If a trigger is ever late or missed, a window just holds one fewer snapshot.
* **Extended hours:** FMP's gainers and most-active lists only really move in the regular session (in a day of saved snapshots they were unchanged, or nearly, for hours before 9:30 and after 4:00), so outside it they are read about once an hour and re-used in between (see [Rate limits](#rate-limits-fmp-free-250-requests-per-day)). The prices and changes on a tile come from Yahoo's quote, which has pre-market, after-hours and overnight fields, and refresh on every run. The price block shows the **regular-session price** with its **point change and percent change** and an arrow, as on a quote page (for example `$162.85 -3.34 -2.01% ▼`); in pre-market, after-hours and overnight a **second line** shows the **Pre**, **AH** or **ON** price with its own point and percent change (`ON $161.90 -0.95 -0.58% ▼`). The newest of the three wins: a stock that has traded overnight shows its overnight price, and pre-market replaces it once pre-market trading starts. Before the open the first line is the last close and the previous day's change. The pre-market and overnight changes are measured against the last close and the after-hours change against today's close, so all three are measured from the regular-session price shown above them (the overnight change is worked out from that price, not taken from Yahoo's own field). At weekends and on holidays the **last extended-hours trade stays shown** (Yahoo reports the market as closed but still has it) until a newer one comes; a price from before the last close is ignored. Overnight trading is thin, so an ON price can be hours old. **The Chg box shows the regular-session change**, the same one Gainers and Losers are ranked on and the one FMP's lists are built from, so a tab stays full overnight and on weekends; the extended-hours move is on the second price line. Before the open the regular-session change is still the previous day's. This needs the Yahoo quote to work; the chart-feed and FMP fallbacks only have regular-session numbers. **Volume stays the regular-session volume** (Yahoo's free feed has no reliable pre-market or overnight volume), so in the morning it is the previous day's total. To go back to regular hours only, set `SESSION_START=09:30`, `SESSION_END=16:00` and `OVERNIGHT=0` in the workflow `env`.
* **If the ON line never shows:** run `FMP_Key=... python stocks.py check`. It prints the session it thinks it is in and, for AAPL, Yahoo's market state and overnight price. If Yahoo does not send an overnight price even for stocks that did trade overnight, the tiles keep showing the last after-hours price (AH) until pre-market starts; everything else keeps working.
* **Overnight, a snapshot is only saved when something changed** (a price, a volume or the Reddit counts), so in quiet hours the page can say "Latest snapshot 40m ago · checked 5m ago": the job ran, nothing moved.

## Rate limits (FMP free: 250 requests per day)

FMP's free plan still allows **250 requests per day** (checked in December 2026; plans can change, see FMP's pricing page). Gainers, losers and most actives are 1 request each, so reading the three lists costs 3. With a 23-hour trading day, **reading them on every 15-minute run would no longer fit** (92 runs x 3 = 277), so the lists are read **on every run in the regular session (9:30 AM to 4:00 PM, when they move) and about once an hour at any other time** (`FMP_OFFHOURS_MINUTES`, 60). The last read is kept in `state/lists.json` and re-used in between, while prices, volumes and the pre-market / after-hours / overnight moves come from Yahoo (no key, no FMP request) on **every** run. If your plan allows it, a fourth **screener** call returns volume and market cap for every stock that passes the filters; on the free plan the screener is refused (HTTP 402), so it is tried once a day and then skipped. Gemini and the headline feeds do not use FMP requests.

A full 23-hour trade date (Monday to Thursday) costs:

| Interval | Runs | List reads | Requests for the lists | Fits in 250? |
|---|---|---|---|---|
| 30 min | 46 | 29 | 88 | Yes |
| 15 min | 91 | 42 | 127 | Yes, about 100 left for profile and quote look-ups after the 20-request margin |
| 10 min | 137 | 56 | 169 | Yes, about 60 left |
| 5 min | 276 | 94 | 283 | No |
| 15 min, lists read on every run (the old way) | 91 | 91 | 274 | No |

(The daily screener probe adds 1.) **15 minutes is what the workflow uses; 10 minutes is now the fastest interval that fits** (the old 15-minute limit came from reading the lists on every run, and it would have been 277 requests a day on the new schedule). Apps Script triggers can only be set to 5, 10, 15 or 30 minutes, or hourly.

The script protects the limit itself. It counts requests per **trade date** in `state/usage.json`: the day turns over at 8:30 PM Eastern, inside the nightly pause when nothing runs, so a session is never cut in two at midnight. It keeps back 3 requests for every list read still to come that day (plus 1 per run if the screener works on your plan) and a margin of 20. **Only what is left over is spent on the optional calls**: company profile lookups (up to 4 per run, most important stocks first: on the most rankings, then best rank) and single quotes. At 15 minutes that leaves roughly 100 optional calls a day; websites and market caps are remembered for 30 days, so the cache fills within a few days. If the day's budget runs out anyway, or FMP does not answer, the runs carry on without reading the lists: they re-use the saved ones and keep refreshing the prices from Yahoo (saved lists older than `LISTS_MAX_HOURS`, 30, are not used, and then no snapshot is saved until FMP answers again). A failed read is not retried on every run outside the regular session, only once an hour.

**Where the numbers on a tile come from.** Every stock on the board, including Reddit-only ones, needs price, change, volume and market cap. FMP's free plan blocks the screener and the batch quote (HTTP 402) and its most-active list has no volume, so each run tries these in order and fills in whatever is still missing:

1. FMP screener (1 request, only if your plan has it).
2. **Yahoo Finance batch quote**, no key and no FMP request: all gainers, most-active and Reddit tickers in one call (plus a cookie and a crumb request). It uses `curl_cffi` to look like Chrome, because Yahoo answers 429 to plain Python requests.
3. **Yahoo chart feed**, one symbol at a time (up to `YAHOO_CHARTS_PER_RUN` = 60), for any stock the batch call missed or if the batch call was refused. It gives price, change and volume.
4. **Last known values:** a missing price, change or volume is kept from the previous snapshot if that is less than 3 intervals old; a missing market cap comes from the previous snapshot or the profile cache.
5. **FMP quotes** (a few single calls per run, within the request budget) for whatever is still missing, most important stocks first. A symbol FMP does not know is not asked about again for a day.

Yahoo is an unofficial feed that can change or block cloud IPs without notice; after a refusal the script waits 60 minutes (`YAHOO_RETRY_MINUTES`). A Reddit-only ticker that no source can price is left out, because the filters cannot run on it. Run `python stocks.py check` to see which sources your setup can reach.

### Changing the interval

Change `INTERVAL_MIN` in the workflow **and** the trigger's interval on the Apps Script Triggers page to the same value (10, 15 or 30 minutes, or hourly; 5 minutes does not fit FMP's free limit, see above).

The page shows the latest snapshot only, so there are no time frame buttons by default. To bring them back, set `BOARD_WINDOWS` in the workflow `env`, for example `BOARD_WINDOWS: "60,240,1440"`: the board then also averages the scores over the last 1, 4 and 24 hours (measured back from the latest snapshot), and the page shows one button per time frame.

## Scores

Each snapshot scores every stock on the three axes. A stock only scores on a ranking if it is on that list. (If you turn on extra time frames with `BOARD_WINDOWS`, the scores are averaged over all snapshots in the frame, and a snapshot where the stock is on none of the lists counts as 0, so a stock that stays on the lists beats one that spiked once.)

* **Gainers:** `100 x ln(1 + change%) / ln(51)` (change = the regular-session change) for any stock on the board that is up at least `MIN_MOVE` percent (default 1), whichever list it came from, so +5% is about 45, +10% about 61, +20% about 77, +50% or more is 100.
* **Losers:** the same formula on the size of the drop, for any stock on the board that is down at least `MIN_MOVE` percent: -5% is about 45, -10% about 61, -50% or worse is 100. A stock is a gainer or a loser, never both in one snapshot.
* **Most Active:** dollars traded on a log scale, $1M = 0 and $10B = 100, for stocks on the most-active list. If volume is missing from the list, its rank on the list is used instead.
* **Buzz:** `100 x ln(1 + mentions) / ln(1 + mentions of the most-mentioned stock)` from ApeWisdom's 24-hour mention count. The Buzz chip also shows the change from the 24 hours before.
* **All:** the average of three scores (price move, Most Active, Buzz), **only if the stock is on at least 2 of the 4 rankings** (a score above 0 on at least two tabs). The price-move score is the Gainers score for a gainer and the Losers score for a loser, so a stock is not held back by the one of the two lists it can never be on. A stock on all three beats one on two with similar scores because the missing one counts as 0.

**Time frames** exist only if you set `BOARD_WINDOWS` (see above); they are measured back from the latest snapshot (not from the clock), so on a weekend the 24-hour frame still shows the last trading day.

## Filters (so small stocks do not ruin the board)

Applied when each snapshot is taken. All can be overridden with environment variables in the workflow.

| Filter | Default | Variable |
|---|---|---|
| Share price at least | $2.50 | `MIN_PRICE` |
| Exchange | NASDAQ, NYSE, AMEX, BATS, CBOE (no OTC) | `EXCHANGES` |
| Market cap at least (when known) | $150M | `MIN_MARKET_CAP` |
| Dollars traded at least (when known) | $2.5M | `MIN_DOLLAR_VOLUME` |
| Shares traded today at least (screener) | 250,000 | `MIN_SHARE_VOLUME` |
| Move to count as a gainer or loser (percent) | 1 | `MIN_MOVE` |
| Ticker must look like a real symbol | 1 to 6 letters | |

**How the filters use the screener (if your plan has it):** each run asks FMP's screener for every stock with a market cap, price and share volume above the limits (`isActivelyTrading`, no ETFs or funds, up to `UNIVERSE_LIMIT` = 1000 rows). That one call supplies the volume and market cap shown on the tiles. When the answer is complete (more than 200 rows and not cut off by the limit), any stock on the gainers, most-active or Reddit list that is **not** in it is dropped: it is below a limit, or it is an ETF or fund. If the answer is missing or looks cut off (always the case on the free plan), nothing is dropped this way: the price, exchange, market cap and dollar-volume limits are applied to each stock using the Yahoo or FMP quote values, and a limit is skipped when its value is unknown.

Reddit tickers get their price, change, volume and market cap from the screener or the Yahoo batch quote (all 100 in one request); if neither works, up to `BUZZ_LOOKUP` (40) of them get an FMP quote instead, and a ticker that cannot be priced is left out. Other settings: `BUZZ_FILTER` (default `all-stocks`; also `wallstreetbets`, `stocks`, ...) and `BUZZ_PAGES` (100 tickers each).

## Index tiles (S&P 500, Dow, Nasdaq)

Three extra tiles that are not part of the rankings. They lead the **All** tab (and the Trendslope Live Stream) because their ranks are **0.1, 0.2 and 0.3**, below the #1 stock, so they sort first under both Ranking and Newest. The pill on the tile says INDEX instead of a number. The other tabs do not show them; star one and it also appears under **★ Favorites**.

| Tile | Yahoo symbol | Pre / AH / ON from | Rank |
|---|---|---|---|
| S&P 500 | `^GSPC` | SPY | 0.1 |
| DOW (Dow Jones Industrial Average) | `^DJI` | DIA | 0.2 |
| NASDAQ (Nasdaq Composite) | `^IXIC` | QQQ | 0.3 |

* **Data:** Yahoo Finance's keyless quote feed, so it costs no FMP requests. One batch quote asks for the three indices and their three ETFs; for an index it does not return, Yahoo's chart feed is asked instead. If both fail, the tile keeps its last saved values and its time shows their real age. The newest quote of each index is kept in `state/indices.json` and copied into `data/board.json` under `indices` on every run (a failure here never loses the stock snapshot).
* **Tile:** the index level with the point and percent change since the previous close and an arrow; the full name and the previous close; one line on how far the level is from its 52-week high and low; **Open**, **High** and **Low** with each one's distance from the previous close; a green dot and "Open" or "Closed" with how long ago Yahoo last updated the level (so at night and on weekends it shows the last close); and links to the official index site, Yahoo Finance, TradingView and Google Finance. The tile image is the favicon of the index provider's site (S&P Global, Dow Jones, Nasdaq), with the letters as the fallback.
* **Pre, AH and ON:** the indices only trade 9:30 AM to 4:00 PM ET, so outside the regular session the tile gets a **Pre**, **AH** or **ON** (overnight) line like a stock tile (the badge, a level, points and percent) and the move comes from the index's ETF: SPY for the S&P 500, DIA for the Dow, QQQ for the Nasdaq (the Nasdaq-100, a close stand-in for the Composite). The ETF's quote is read the way a stock's is: the newest pre-market, after-hours or overnight trade wins, the last trade stays until a newer one comes, and one from before the last close is ignored. As on Yahoo the move is measured from the last regular level (the close for AH, the last close for Pre) and applied to the index, `level × (1 + ETF %)`, so the level on that line is implied, not an index print; hover it for the ETF and the time of its last trade. There is no line during the regular session. On an ETF's ex-dividend day its pre-market move can read lower by about the dividend (roughly 0.3% for SPY, quarterly). Futures were left out because their change is measured from the previous settlement, which would repeat the day's move instead of showing the Pre / AH one.
* **No scores or filters:** index tiles are not counted in "N stocks", are not scored, and are not run through the price, market cap or volume filters.
* **Change them:** edit `INDEX_DEFS` in `stocks.py` (Yahoo symbol, label, full name, rank, icon domain, links, and the ETF for the Pre / AH line). For example swap `^IXIC` for `^NDX` (Nasdaq-100, with `QQQ`) or add `^RUT` with rank 0.4 (and `IWM`). Both this page and Trendslope draw whatever `indices` holds, so no page edit is needed. `INDICES=0` in the workflow `env` turns the tiles off. `python stocks.py check` prints the three index levels it can reach.

## Crypto

Coins are ranked like stocks: the same tabs (All, Gainers, Losers, Most Active, Buzz), the same 0 to 100 scores and the same "All needs 2 of the 4 rankings" rule. The difference is that **crypto never closes**, so `crypto.py` runs on **every** workflow run (nights, weekends and holidays included), uses **no FMP requests**, and keeps its own files so nothing on the stock side changes shape. `python stocks.py rebuild` and `python stocks.py demo` cover coins too.

| What | Source | Key |
|---|---|---|
| Price, 24-hour change, 24-hour dollar volume, market cap, rank and logo of the top 250 coins (one request per run) | [CoinGecko](https://www.coingecko.com/en/api) | `COINGECKO_KEY`, a free Demo key (recommended, see below) |
| The same numbers when CoinGecko refuses a run | [CoinPaprika](https://api.coinpaprika.com/) | none |
| Reddit mentions (the Buzz tab) | ApeWisdom's crypto list (`all-crypto`) | none |
| A coin's website (up to `COIN_PROFILES_PER_RUN` = 1 lookup per run until the cache is full, then remembered for 30 days) | CoinGecko's coin page | the same key |
| The "why is it trending" line | Gemini, from Yahoo Finance / Google News headlines (see above) | `GEMINI_KEY` |

**Get a CoinGecko Demo key.** CoinGecko says its keyless API shares a small rate limit per IP address (about 5 calls a minute) and is not meant for scheduled polling, and GitHub's runners share IP addresses, so without a key a run may be refused (HTTP 429). It then falls back to CoinPaprika, which works but has no CoinGecko ids (the CoinGecko link and the website come from earlier runs). A free Demo key avoids that: sign up at [coingecko.com/en/api](https://www.coingecko.com/en/api), create a Demo key in the developer dashboard, and add it as the repository secret `COINGECKO_KEY` (the workflow already passes it along). The free Demo plan is 10,000 calls a month, and this uses about 3,000. `python stocks.py check` says whether the key is set and what each source returned.

**What gets on the board.** Of the top coins by market cap: the biggest 24-hour gainers and losers that moved at least `CRYPTO_MIN_MOVE`, the most traded by dollars in 24 hours, and the coins ApeWisdom's crypto list talks about. A coin on any of these lists is on the board, and the ranks on the tiles are counted among the coins that passed the filters:

| Filter | Default | Variable |
|---|---|---|
| Market cap at least | $100M | `CRYPTO_MIN_MARKET_CAP` |
| Dollars traded in the last 24 hours at least | $5M | `CRYPTO_MIN_DOLLAR_VOLUME` |
| 24-hour move to count as a gainer or loser (percent; 1% is an ordinary day for a coin) | 2 | `CRYPTO_MIN_MOVE` |
| Coins on each of the gainers, losers and most-traded lists | 50 | `CRYPTO_LIST_SIZE` |
| Top coins by market cap that are looked at | 250 (one CoinGecko page) | `CRYPTO_COINS` |
| Stablecoins and wrapped / staked copies | left out: a built-in list of symbols, any name with "wrapped", "staked", "restaked", "bridged" or "Binance-Peg", and coins pegged to $1 with a dollar-like name | `CRYPTO_EXCLUDE` adds symbols, comma separated |
| Reddit list | `all-crypto`, 1 page of up to 100 tickers | `CRYPTO_BUZZ_FILTER`, `CRYPTO_BUZZ_PAGES` |

Stablecoins and wrapped copies repeat another asset's numbers: they would fill Most Active and never trend. A coin that fails a filter is left out even if Reddit talks about it.

**Scores** use the stock formulas (see [Scores](#scores)) with these differences:

* **Change** is the rolling **24-hour change**: crypto has no previous close. A coin needs at least `CRYPTO_MIN_MOVE` percent to count as a gainer or loser.
* **Most Active** is the dollars traded in the last 24 hours on the same log scale ($1M = 0, $10B = 100), for the coins on the most-traded list.
* **Buzz** is relative to the most-mentioned **coin**, not the most-mentioned stock.
* In the **Both** view stocks and coins sit in one list sorted by score, and the rank numbers count across both. **Show: Stocks** or **Crypto** counts within one kind.

**Keys.** A coin is keyed `BTC-USD` (symbol plus `-USD`, which is also Yahoo Finance's own crypto symbol), so it can never collide with a stock ticker (LINK, SUI, ONE...). Favorites use the same key. If two coins share a symbol, the bigger one by market cap is kept.

**The coin tile** is the stock tile with these changes: the picture is the coin's logo (then the website's favicon, then the symbol letters); a small **CRYPTO** badge sits next to the symbol; the price shows as many decimals as a small price needs (`$0.0000231`); the percent and point change on the price line are over the last **24 hours** and there is no pre-market / after-hours line; the first box is labelled **24h**; **Volume** is dollars traded in 24 hours (`$42.0B`) instead of shares; the name line is the coin's name and market cap (hover for its rank by market cap); and the links are the official website (when known), CoinGecko, Yahoo Finance, TradingView and Reddit.

**When something fails.** CoinGecko is tried first, then CoinPaprika. If both fail, nothing is saved and the coin tiles keep their last values; the status line at the top of the page shows how old they are (`Crypto 45m ago`). A failed website lookup, a failed Gemini call or a failed Reddit read never loses the snapshot (with no Reddit read the Buzz scores are unknown instead of 0).

**Files**, all separate from the stock files:

| File | What it is |
|---|---|
| `data/crypto.json` | What the page reads, rebuilt on every run. It does not exist until the first crypto run, and the page works without it |
| `state/crypto/snaps/*.json` | One small snapshot per run. Only as many are kept as the time frames need (a few by default; `BOARD_WINDOWS` applies to coins too) |
| `state/crypto/trending.json` | When each coin got on the board without going off it (the "35m ago") |
| `state/crypto/profiles.json` | A coin's website, remembered for 30 days (14 days if it had none) |
| `state/crypto/why.json` | The coins' "why trending" lines |
| `state/crypto/meta.json` | When the last pull was and which source answered |

Other settings, all optional: `COIN_PROFILES_PER_RUN` (website lookups per run; 0 turns them off), `COIN_PROFILE_TTL_DAYS`, `CRYPTO_WHY_MAX_PER_RUN`, `CRYPTO_RETRY_MINUTES` (the pause after CoinGecko refuses a website lookup). `CRYPTO: "0"` in the workflow `env` switches the whole crypto half off, and the page then shows only stocks. To preview coins with fake data, run `python stocks.py demo` and open `index.html?data=demo_data`.

## The page

Each tile, top to bottom:

1. **Rank and favorite:** the rank in the current tab (top right) and the favorite star (top left).
2. **Company icon:** the favicon of the company's website when the FMP profile has one (requested at 128 px and shown large), otherwise FMP's logo for the ticker, otherwise the ticker letters. Favicons are often small, so some look soft.
3. **Ticker, then the price block:** the ticker links to Yahoo Finance and ends with a ↗ arrow, like the other links. Under it the regular-session price with its point change, percent change and an arrow ▲/▼; in pre-market, after-hours and overnight a second line with the **Pre**, **AH** or **ON** price and its own change.
4. **Company name and market cap**, for example "Robinhood Markets · $210B".
5. **Why it is trending:** the Gemini line (see below), if there is one yet.
6. **Three boxes:** **Chg** (the regular-session percent change that Gainers and Losers are ranked on; the pre-market / after-hours change is on the price line above), **Volume** (shares traded today, for example 52.3M) and **Buzz** (Reddit mentions in 24 hours with the change from the day before side by side, for example 21K ▲11%). Under each, on a line level across the three boxes, is the stock's rank on that tab (large and dark), or "—" if it is not on that ranking.
7. **How long it has been trending:** for example "35m ago", "10h 5m ago" (same wording as the other boards). It counts from **the first time the stock got on the board without having gone off it**. A stock that is missing from more than 2 snapshots in a row (`OFF_BOARD_TOLERANCE`, 30 minutes at the 15-minute interval) has gone off the board and starts a new count when it returns; one or two missed snapshots do not reset it. Snapshots only exist while a session is open, so weekends, holidays and the nightly 8:00 to 9:00 PM pause do not break the count. The start times are kept in `state/trending.json` (rebuilt from the saved snapshots the first time). Hover for the date and time. It updates every 30 seconds without reloading.
8. **Links at the bottom:** the company website (only if known), Yahoo Finance, TradingView, StockTwits and Reddit ($TICKER search).

The scores still decide the order of the tabs, but they are .

Also: the five tabs (All, Gainers, Losers, Most Active, Buzz); **Sort: Newest / Ranking** (Newest puts the stocks that started trending most recently first, the same "35m ago" shown on each tile; Ranking orders by the tab's score; the choice is remembered); and **Show: Both / Stocks / Crypto** (stocks and coins together, or one kind only; with one kind the rank numbers count within it, and the index tiles only show when stocks do; the choice is remembered); and **★ Favorites** (starred stocks and coins are saved in your browser; ones not on the lists right now show greyed out; Favorites follows the Show choice). A coin tile is described under [Crypto](#crypto). The page reloads the data every 5 minutes, and `?data=demo_data` loads the demo folder instead of `data/`.

## Why is it trending (Gemini)

Copied from the TrendingTopics approach. `why.py`:

1. After each snapshot, takes **every stock in it** (`WHY_TTL_HOURS` is 0 by default: lines are rewritten on every run). Set `WHY_TTL_HOURS=4` to ask only for stocks with no line yet or a 4-hour-old line.
2. Fetches up to 5 recent headlines per such stock from Yahoo Finance's ticker feed (Google News as the fallback; no key needed).
3. Sends all of them, with the stock's numbers (the regular-session change and, in pre-market, after-hours or overnight, the extended-hours change and price too, volume, market cap, which rankings, Reddit mentions), in **one Gemini call per run** (at most `WHY_MAX_PER_RUN` = 100 stocks, most important first) and asks for one or two short sentences. The model chain is `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`, then `gemini-2.5-flash-lite`, tried in that order when a model is unavailable.
4. The prompt tells the model to use only the material it is given, to say so plainly when the headlines do not explain the move, and not to predict or advise. Nothing is written back if Gemini fails; the old line stays and the stock is asked about again on the next run.

Lines are stored in `state/why.json` for 7 days and copied into `data/board.json`. The coins get the same treatment from `crypto.py` in a call of their own (at most `CRYPTO_WHY_MAX_PER_RUN` = 60 coins), with the 24-hour figures and a headline search for the coin's name plus "crypto"; their lines live in `state/crypto/why.json` and go into `data/crypto.json`. Without `GEMINI_KEY` the tiles just have no line. A line is only as good as the headlines found, so some will honestly say that no clear news was found.

## Notes

* Git history grows by one small snapshot file and a rewritten `board.json` per run (about 92 commits per day). Crypto adds a rewritten `data/crypto.json` and one small snapshot per run, on every run of every day (about 96 commits a day, weekends included); it only keeps the few snapshots its time frames need, so its folder stays tiny. The files are small and delta-compress well, but if the repo size bothers you, squash old history now and then.
* Coin data is provided by CoinGecko, whose free plan requires attribution (the footer of the page says "Data provided by CoinGecko" with a link; keep it) and is meant for non-commercial use.
* Data can be delayed and is not financial advice. FMP's free plan is for personal use; check its terms before putting the site to commercial use.
* The FMP logo (`images.financialmodelingprep.com/symbol/TICKER.png`) is only the second choice for the tile icon, and is also used when no website is known. Favicons come from Google's favicon service.
