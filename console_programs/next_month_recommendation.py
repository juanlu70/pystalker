#!/usr/bin/env python3
"""
next_month_recommendation.py - The best asset for the next month

Standalone (plain sqlite3 and numpy on the database file, no pystalker
imports): the MONTHLY sibling of next_week_recommendation.py - the
same five-rule structure of docs/all_2026_best_performing.md, applied
to calendar months instead of ISO weeks. THE HONEST HEADLINE FIRST:
the 2026 report measured WEEKLY winners - nothing in it measured a
monthly horizon - so this program EXTRAPOLATES the report's rules to a
month; it is a tool for reading the monthly picture, not a validated
monthly strategy.

  THE POOL (Rule 2, the explosion zone): the assets that moved >=
        --min-move (default 20% - a monthly move is far bigger than a
        weekly one) in the last COMPLETED calendar month (each asset's
        own last close of that month vs its last close of the month
        before). The completed month is the anchor's own month when
        the anchor is its last trading day, the month before that
        otherwise (a mid-month run measures the month that ended, not
        the one in progress).
  THE VEHICLE (Rule 1): identified from the bars exactly like the
        weekly program - the 90-day daily-returns regression against
        SOXX and SPY (a 3x semis vehicle, a high-beta single, a plain
        asset).
  THE FUEL - THE HISTORICAL VOLATILITY: the predictor's one-day call
        says nothing about a month ahead, so the fuel is the asset's
        REALIZED daily volatility - the standard deviation of its last
        20 daily returns, the same definition as volatility_target_stop
        .py's fallback. The score reaches 10/10 at 4.52%/day, the
        report's winners' median predicted daily volatility.
  THE DIRECTION IS NOT FORECAST (Rule 4): the report's weekly winners
        split 13 continuations and 13 snapbacks - nothing measured the
        monthly side - so the program recommends the ASSET and prints
        BOTH trade setups.
  THE CLUSTER (Rule 5): the 2026 families, scored as in the weekly
        program.

THE MONTHLY STOP of the printed setups: 2x the daily volatility x
sqrt(21) - the weekly calibration's logic (2x the daily sigma is about
one weekly sigma) scaled to a trading month, since volatility grows
with the square root of time. NOT calibrated on monthly winners: the
report measured weekly ones. When that distance exceeds the whole
price (100% - the hyper-volatile 3x vehicles), no long can be stopped
that far: the program says so (a long's whole stake is its risk)
instead of printing a negative price.

The score is capped (each rule at its maximum), so ties are common at
the top; they are broken by the HISTORICAL VOLATILITY - the realized
daily volatility, this program's basis - then by the symbol.

THE TICKERS ARE SHOWN AS SOURCE/TICKER - Phemex/SNXXUSDT, Yahoo/SOXL,
Pionex/... - each asset's data source read from its settings table
(the default source, which the application never writes there, is
Yahoo), so the assets of several data sources are told apart even when
they share a name. A row with a personalized display name shows
'Name (Source/Ticker)'.

The recommendation for the month after the last completed one (the
--date flag runs it as of a past day: only the bars of that day or
earlier are seen - for the 24/7 assets too, whose bar of the
following day is stamped at the next midnight). The bar timestamps
are rendered in the system's local time on every platform (on Windows,
whose calendar cannot render the epochs before 1970, the bar's own
calendar day is derived from the epoch itself - the same date the
other platforms show). The database is only READ (mode=ro).

The console programs' common flags: --db, --asset (ONE rule in every
console program: the official symbol, its personalized display name,
or an unambiguous part of either - an exact match wins; it narrows
the report to one asset), --date (a validated YYYY-MM-DD) and
--no-color.

Usage:
  python console_programs/next_month_recommendation.py
  python console_programs/next_month_recommendation.py --top 8
  python console_programs/next_month_recommendation.py --min-move 15
  python console_programs/next_month_recommendation.py --date 2026-11-20
  python console_programs/next_month_recommendation.py --asset SOXL
"""
import argparse
import calendar
import sqlite3
import sys
import time
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

with warnings.catch_warnings():
    # numpy's own notice about an experimental MSYS2 (MINGW-W64) build is
    # only noise for a console tool: hidden for this one import
    warnings.filterwarnings(
        'ignore', category=Warning,
        message='Numpy built with MINGW-W64 on Windows 64 bits is experimental')
    import numpy as np

DB_DEFAULT = str(Path.home() / '.pystalker' / 'pystalker.db')

# ------------------------------------------------ the bar timestamps, any platform
# The bars are stored as epoch seconds stamped at their calendar day's
# local midnight and are rendered in the system's local time, exactly like
# the application does. The WINDOWS calendar cannot render every epoch,
# though: it refuses the ones before 1970 (OSError: [Errno 22] Invalid
# argument - the assets with history since 1962 carry about 2,000 of them),
# which Linux and macOS render without trouble. Where the platform's
# calendar refuses an epoch, the bar's own calendar day is derived from
# the epoch itself: the midnight nearest to the stamp (a daily bar is
# stamped within half a day of its own midnight in every time zone) - the
# date the capable platforms render in local time.
EPOCH = datetime(1970, 1, 1)


def bar_datetime(ts):
    """The bar's local datetime - datetime.fromtimestamp, on any platform
    (the note above)."""
    ts = int(ts)
    try:
        return datetime.fromtimestamp(ts)
    except (OSError, OverflowError, ValueError):
        try:
            return EPOCH + timedelta(days=(ts + 43200) // 86400)
        except OverflowError:
            raise ValueError(f"invalid bar timestamp: {ts}") from None


def midnight_ts(day):
    """The epoch of a calendar day's local midnight - the canonical stamp
    of a daily bar, and (with one day added) the END of an as-of day - on
    any platform (the note above). day: a datetime.date."""
    midnight = datetime(day.year, day.month, day.day)
    try:
        return int(midnight.timestamp())
    except (OSError, OverflowError, ValueError):
        return int((midnight - EPOCH).total_seconds() + time.timezone)


def date_arg(text):
    """The --date type of the console programs: a clean 'invalid date'
    message instead of a traceback."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid date {text!r} - expected YYYY-MM-DD")

# the monthly stop of the printed setups: the weekly calibration's 2x
# the daily sigma, scaled to a trading month (volatility grows with the
# square root of time) - NOT calibrated on monthly winners
STOP_TIMES = 2.0
TRADING_DAYS_MONTH = 21
# the historical fuel's full mark: the 2026 winners' median PREDICTED
# daily volatility (docs/all_2026_best_performing.md, Rule 3)
FUEL_FULL_MARK = 4.52
# the realized volatility: the standard deviation of the last 20 daily
# returns (percent) - volatility_target_stop.py's definition
REALIZED_RETURNS = 20

# the 2026 clusters (docs/all_2026_best_performing.md, Rule 5): the
# fixed families of the year's winners; the 3x semis VEHICLES are
# detected from the bars, the single names live here
SEMIS_SINGLES = {'SNDK', 'SNDKUSDT', 'SMCI', 'SMCIUSDT', 'LITE', 'LITEUSDT',
                 'ALAB', 'ALABUSDT', 'NBIS', 'NBISUSDT', 'IONQ', 'IONQUSDT',
                 'MU', 'TSM', 'AMD', 'NVDA', 'AVGO', 'TSMUSDT'}
BIOTECH = {'MRNA', 'MRNAUSDT', 'CYPH', 'CYPHUSDT', 'CRCL', 'CRCLUSDT',
           'TEM', 'TEMUSDT'}
VOLATILITY = {'^VIX', 'UVXY', 'UVXYUSDT'}
ENERGY = {'NG=F', 'NGUSDT', 'AGPU', 'AGPUUSDT', 'PL=F'}

# the regime indexes (Rule 4's honest input)
REGIME_INDEXES = ('SPY', 'SOXX', '^VIX')

GREEN = '\033[32m'
RED = '\033[31m'
BOLD = '\033[1m'
RESET = '\033[0m'


def colored(text, color, enabled=True, bold=False):
    """text wrapped in ANSI codes; the padding must already be applied."""
    if not enabled or color is None:
        return text
    prefix = BOLD if bold else ''
    return f"{prefix}{color}{text}{RESET}"


def get_display_name(conn, symbol):
    """The personalized display name, None when there is none - read
    straight from the settings table (this program is standalone)."""
    try:
        row = conn.execute(
            f'SELECT value FROM "{symbol}_settings" WHERE key = ?',
            ('display_name',)).fetchone()
        return row[0] if row and row[0] else None
    except sqlite3.OperationalError:
        return None


# the data sources' short names for the listings (the application's own
# sources; a source it does not know is capitalized instead)
SOURCE_LABELS = {'yahoo': 'Yahoo', 'phemex': 'Phemex', 'pionex': 'Pionex'}


def data_source(conn, symbol):
    """The asset's data source - the data_source of its settings table,
    'yahoo' when none is stored (the default source the application
    never writes)."""
    try:
        row = conn.execute(
            f'SELECT value FROM "{symbol}_settings" WHERE key = ?',
            ('data_source',)).fetchone()
        src = row[0] if row and row[0] else None
    except sqlite3.OperationalError:
        src = None
    return (src or 'yahoo').lower()


def ticker_label(conn, symbol):
    """The ticker the way this program shows it - SOURCE/TICKER - so the
    assets of several data sources are told apart even when they share a
    name (the user's request: SNXXUSDT shows as Phemex/SNXXUSDT)."""
    src = data_source(conn, symbol)
    return f"{SOURCE_LABELS.get(src, src.capitalize())}/{symbol}"


def asset_label(conn, symbol):
    """The ASSET cell: 'Name (Source/Ticker)' when the asset has a
    personalized display name, 'Source/Ticker' otherwise."""
    name = get_display_name(conn, symbol)
    tick = ticker_label(conn, symbol)
    return f"{name} ({tick})" if name else tick


def load_closes(conn, symbol):
    """(timestamps, closes) of the asset's daily bars; empty when it
    has no table."""
    try:
        rows = conn.execute(
            f'SELECT timestamp, close FROM "{symbol}_bars" '
            f'WHERE close IS NOT NULL ORDER BY timestamp').fetchall()
    except sqlite3.OperationalError:
        return np.array([]), np.array([])
    if not rows:
        return np.array([]), np.array([])
    return (np.array([int(r[0]) for r in rows]),
            np.array([float(r[1]) for r in rows]))


def month_of(ts):
    """The (year, month) of the bar's calendar day."""
    d = bar_datetime(ts)
    return (d.year, d.month)


def prev_month(ym):
    """The calendar month before (year, month)."""
    y, m = ym
    return (y - 1, 12) if m == 1 else (y, m - 1)


def completed_month(anchor_date):
    """The last calendar month completed at the anchor: the anchor's own
    month when the anchor is at its last weekday (its last trading day,
    holidays aside), the month before that otherwise - a mid-month anchor
    has a month in progress, so the one that ENDED is the completed one.
    anchor_date: a datetime.date."""
    y, m = anchor_date.year, anchor_date.month
    last = date(y, m, calendar.monthrange(y, m)[1])
    while last.weekday() >= 5:
        last -= timedelta(days=1)
    return (y, m) if anchor_date >= last else prev_month((y, m))


def monthly_move(ts, c, done):
    """The asset's move of the completed calendar month vs the last close
    before it (each asset's own last close of that month), None when
    either side is missing. done: the (year, month) of the completed
    month."""
    last_done = last_prev = None
    for i, t in enumerate(ts):
        ym = month_of(t)
        if ym < done:
            last_prev = float(c[i])
        elif ym == done:
            last_done = float(c[i])
    if last_done is None or last_prev is None or last_prev <= 0:
        return None, None
    pct = (last_done / last_prev - 1) * 100.0
    return pct, last_done


def realized_vol(c):
    """The realized daily volatility - the standard deviation of the last
    REALIZED_RETURNS daily returns (percent), the historical fuel; None
    with too few bars."""
    n = REALIZED_RETURNS
    if len(c) < n + 1:
        return None
    rets = (c[-n:] / c[-n - 1:-1] - 1) * 100
    return float(np.std(rets, ddof=1))


def slope_vs(ref_ts, ref_c, ts, c, upto, days=90):
    """The slope and correlation of the asset's daily returns against a
    reference's over the trailing `days` returns ending at upto."""
    def rets(a_ts, a_c):
        m = a_ts <= upto
        ats, ac = a_ts[m][-days - 1:], a_c[m][-days - 1:]
        return {int(ats[i]): (ac[i + 1] / ac[i] - 1) * 100
                for i in range(len(ats) - 1) if ac[i] > 0}
    r1, r2 = rets(ref_ts, ref_c), rets(ts, c)
    common = sorted(set(r1) & set(r2))
    if len(common) < 40:
        return None, None
    x = np.array([r1[t] for t in common])
    y = np.array([r2[t] for t in common])
    return float(np.polyfit(x, y, 1)[0]), float(np.corrcoef(x, y)[0, 1])


def classify_vehicle(symbol, slope_soxx, r_soxx, slope_spy, r_spy):
    """(the vehicle label, the score 0-10) - identified from the bars,
    never from the name (the report's method). The INVERSE vehicles
    correlate NEGATIVELY with their underlying, so both tests use the
    absolute values. The volatility family is labeled what it is (it
    also moves opposite the semis, but it is not a leveraged product
    of them)."""
    if symbol in VOLATILITY:
        if slope_soxx is not None:
            return (f"the volatility vehicle (slope {slope_soxx:+.1f} vs SOXX)", 8)
        return ("the volatility vehicle", 8)
    if slope_soxx is not None and abs(slope_soxx) >= 1.8 and abs(r_soxx) >= 0.55:
        return (f"3x semis {'BULL' if slope_soxx > 0 else 'INVERSE'} "
                f"(slope {slope_soxx:+.1f} vs SOXX)", 10)
    if slope_spy is not None and abs(slope_spy) >= 1.8:
        return (f"high-beta single (slope {slope_spy:+.1f} vs SPY)", 7)
    return ("plain", 3)


def cluster_of(symbol, vehicle):
    v = vehicle.lower()
    if '3x semis' in v:
        return 'semis/AI', 5
    if symbol in SEMIS_SINGLES:
        return 'semis/AI', 5
    if symbol in BIOTECH:
        return 'biotech', 3
    if symbol in VOLATILITY:
        return 'volatility', 3
    if symbol in ENERGY:
        return 'energy', 3
    return 'other', 1


def resolve_asset(assets, text, show=None):
    """The asset behind an --asset value: THE ONE RULE of the console
    programs - its official symbol, its personalized display name, or an
    unambiguous part of either, all case-insensitive; an EXACT symbol or
    display name wins over the parts. Exits with a clean message when
    nothing matches or several do (the candidates are listed). assets:
    (symbol, display name) pairs, the symbol standing in when an asset has
    no display name. show: how a ticker is written in the messages (the
    bare symbol by default - these programs pass their Source/Ticker)."""
    typed = text.strip().lower()
    shown = show or (lambda s: s)
    matches = ([(s, n) for s, n in assets
                if typed and typed in (s.lower(), n.lower())]
               or [(s, n) for s, n in assets
                   if typed and (typed in s.lower() or typed in n.lower())])
    if not matches:
        hint = ', '.join(shown(s) if n == s else f"{shown(s)} ({n})"
                        for s, n in assets[:8])
        print(f"Asset \"{text}\" is not in the database. Stored assets: {hint}"
              f"{' ...' if len(assets) > 8 else ''}")
        sys.exit(1)
    if len(matches) > 1:
        hint = ', '.join(shown(s) if n == s else f"{shown(s)} ({n})"
                        for s, n in matches[:8])
        print(f"\"{text}\" matches several assets: {hint}"
              f"{' ...' if len(matches) > 8 else ''} - be more specific")
        sys.exit(1)
    return matches[0]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="the best asset for the NEXT month - the 2026 strategy "
                    "report's five-rule structure applied to calendar "
                    "months (an extrapolation: the report measured weekly "
                    "winners), the historical volatility as the fuel")
    parser.add_argument('--db', default=DB_DEFAULT,
                        help=f"path to the database (default: {DB_DEFAULT})")
    parser.add_argument('--min-move', type=float, default=20.0, metavar='PCT',
                        help="the explosion-zone threshold: the assets that "
                             "moved at least this percent in the last "
                             "completed calendar month (default: 20)")
    parser.add_argument('--top', type=int, default=5, metavar='N',
                        help="how many candidates to list (default: 5)")
    parser.add_argument('--asset', default=None, metavar='NAME',
                        help="one asset instead of the ranking (the console "
                             "programs' one rule: the official symbol, its "
                             "display name or an unambiguous part of "
                             "either) - its row, its true rank in the pool "
                             "and its trade setups, or a note when it is "
                             "outside the pool")
    parser.add_argument('--date', default=None, type=date_arg, metavar='YYYY-MM-DD',
                        help="run as of this past day (the pool month is the "
                             "last calendar month completed at that day)")
    parser.add_argument('--no-color', action='store_true',
                        help="plain text without ANSI colors")
    args = parser.parse_args(argv)

    if not Path(args.db).exists():
        print(f"Database not found: {args.db}")
        sys.exit(1)
    conn = sqlite3.connect(
        f"file:{quote(str(Path(args.db).resolve()))}?mode=ro", uri=True)
    try:
        symbols = [r[0] for r in conn.execute(
            'SELECT symbol FROM symbols ORDER BY symbol').fetchall()]
        if not symbols:
            print("The database has no assets yet.")
            sys.exit(1)

        # --asset: the report narrows to this ONE asset (the console
        # programs' one rule) - resolved now so a bad value fails
        # before any report is printed
        focus = None
        if args.asset is not None:
            focus, _ = resolve_asset(
                [(s, get_display_name(conn, s) or s) for s in symbols],
                args.asset,
                show=lambda s: ticker_label(conn, s))

        # the anchor: the newest bar at or before --date (or the newest).
        # The cutoff is the local midnight that ENDS the as-of day: a bar
        # is stamped at its own day's midnight, so only the bars STAMPED
        # BEFORE it belong to the as-of day or earlier - the 24/7 assets'
        # bar of the following day must not leak into a past run
        cutoff = (midnight_ts(args.date) + 86400
                  if args.date else None)
        closes = {}
        anchor_ts = 0
        for s in symbols:
            ts, c = load_closes(conn, s)
            if not len(c):
                continue
            if cutoff is not None:
                keep = ts < cutoff
                ts, c = ts[keep], c[keep]
            if len(c):
                closes[s] = (ts, c)
                anchor_ts = max(anchor_ts, float(ts[-1]))
        if not closes:
            print(f"No price data{' up to ' + str(args.date) if args.date else ''}.")
            sys.exit(1)

        # the completed calendar month (the pool month) and the one before
        anchor = bar_datetime(anchor_ts)
        done = completed_month(anchor.date())
        before = prev_month(done)
        done_label = f"{done[0]}-{done[1]:02d}"

        use_color = not args.no_color

        # the regime (Rule 4's input - the label's persistence was
        # measured on WEEKS only, never on months)
        regime, idx_moves = 'mixed', {}
        for s in REGIME_INDEXES:
            if s not in closes:
                continue
            pct, _ = monthly_move(*closes[s], done)
            if pct is not None:
                idx_moves[s] = pct
        if all(s in idx_moves for s in REGIME_INDEXES):
            if idx_moves['SPY'] > 0 and idx_moves['SOXX'] > 0 and idx_moves['^VIX'] < 0:
                regime = 'risk-on'
            elif idx_moves['SPY'] < 0 and idx_moves['SOXX'] < 0 and idx_moves['^VIX'] > 0:
                regime = 'risk-off'

        # the pool: the explosion zone of the completed month
        pool = []
        for s, (ts, c) in closes.items():
            pct, _ = monthly_move(ts, c, done)
            if pct is None or abs(pct) < args.min_move:
                continue
            pool.append((s, pct))

        print(f"Report generated: "
              f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}")
        print(f"NEXT MONTH RECOMMENDATION - the month after {done_label} "
              f"(the pool month, the 2026 strategy report's five-rule "
              f"structure on calendar months)")
        print("THE HONEST HEADLINE: the 2026 report measured WEEKLY "
              "winners - nothing measured a monthly horizon; these "
              "numbers EXTRAPOLATE its rules to a month")
        if idx_moves:
            parts = '  '.join(f"{ticker_label(conn, s)} {p:+.1f}%"
                               for s, p in idx_moves.items())
            print(f"the completed month {done_label}: {parts} -> the regime "
                  f"{regime} (the label's persistence was measured on weeks "
                  f"only - the direction is NOT forecast, see below)")
        print(f"the explosion zone (>= {args.min_move:g}% in {done_label}): "
              f"{len(pool)} asset(s)\n")

        # the references for the vehicle identification
        refs = {}
        for s in ('SOXX', 'SPY'):
            if s in closes:
                refs[s] = closes[s]

        candidates = []
        for s, pct in pool:
            vehicle, v_score = 'plain', 3
            if 'SOXX' in refs:
                sl, r = slope_vs(refs['SOXX'][0], refs['SOXX'][1],
                                 *closes[s], anchor_ts)
                if sl is not None:
                    vehicle, v_score = classify_vehicle(s, sl, r, None, None)
                    if vehicle == 'plain' and 'SPY' in refs:
                        sl2, r2 = slope_vs(refs['SPY'][0], refs['SPY'][1],
                                           *closes[s], anchor_ts)
                        if sl2 is not None:
                            vehicle, v_score = classify_vehicle(s, None, None,
                                                                sl2, r2)
            elif 'SPY' in refs:
                sl2, r2 = slope_vs(refs['SPY'][0], refs['SPY'][1],
                                   *closes[s], anchor_ts)
                if sl2 is not None:
                    vehicle, v_score = classify_vehicle(s, None, None, sl2, r2)
            cluster, c_score = cluster_of(s, vehicle)
            # THE HISTORICAL FUEL: the realized daily volatility (the
            # predictor's one-day call says nothing about a month ahead)
            vol = realized_vol(closes[s][1])
            e_score = min(abs(pct), 40.0) / 4.0
            f_score = (min(vol / FUEL_FULL_MARK, 1.0) * 10.0
                       if vol is not None else 0.0)
            total = v_score + e_score + f_score + c_score
            candidates.append({
                'symbol': s, 'label': asset_label(conn, s),
                'pct': pct, 'close': float(closes[s][1][-1]),
                'vehicle': vehicle, 'vol': vol,
                'v_score': v_score, 'e_score': e_score, 'f_score': f_score,
                'c_score': c_score, 'total': total, 'cluster': cluster})

        if not candidates:
            print(f"No asset moved >= {args.min_move:g}% in the completed "
                  f"month - the pool is empty.")
            print(f"(lower --min-move to widen the pool)")
            return

        # the ties in the capped score are broken by the HISTORICAL
        # VOLATILITY (the realized daily volatility, the user's basis for
        # this program), then by the symbol
        candidates.sort(key=lambda x: (-x['total'], -(x['vol'] or 0.0),
                                       x['symbol']))

        # --asset: the report narrows to the ONE requested asset - its
        # row with its TRUE rank in the pool and its trade setups; or
        # the honest note when it sits outside the pool (its own move,
        # the threshold it missed)
        rank = None
        if focus is not None:
            focus_row = next((c for c in candidates
                              if c['symbol'] == focus), None)
            if focus_row is None:
                if focus in closes:
                    fpct, _ = monthly_move(*closes[focus], done)
                    why = (f"it moved {fpct:+.1f}% in the completed month "
                           f"{done_label}, below the {args.min_move:g}% "
                           f"threshold"
                           if fpct is not None
                           else "it has no bars in the completed month")
                else:
                    why = "it has no bars"
                print(f"--asset {asset_label(conn, focus)} is OUTSIDE "
                      f"the pool: {why}.")
                print("(the pool is the explosion zone - lower --min-move "
                      "to widen it)")
                return
            rank = candidates.index(focus_row) + 1
            rows = [focus_row]
        else:
            rows = candidates[:max(1, args.top)]

        # the table
        if focus is not None:
            print(f"--asset {focus_row['label']}: rank {rank} of "
                  f"{len(candidates)} in the pool\n")
        # the ASSET column widens to fit its longest cell - "Name
        # (Source/Ticker)" is longer than a bare ticker
        asset_w = max([len('ASSET')] + [len(cd['label']) for cd in rows])
        hdr = (f"{'RANK':<5}{'ASSET':<{asset_w}}{'LAST MO':>9}  {'VEHICLE':<36}"
               f"{'FUEL (realized vol)':<21}{'SCORE':>6}")
        print(hdr)
        for idx, cd in enumerate(rows, 1):
            i = rank if focus is not None else idx
            color = GREEN if cd['pct'] > 0 else RED
            pct_s = colored(f"{cd['pct']:+8.1f}%", color, use_color)
            fuel = (f"{cd['vol']:.1f}% / 20d" if cd['vol'] is not None
                    else "no data")
            score_s = colored(f"{cd['total']:>5.1f}", GREEN if i == 1 else None,
                              use_color, bold=(i == 1))
            print(f"{i:<5}{cd['label']:<{asset_w}}{pct_s}  "
                  f"{cd['vehicle']:<36}"
                  f"{fuel:<21}{score_s}")
        print("\n(the score = the vehicle 0-10 + the explosion 0-10 + the "
              "historical fuel 0-10 + the cluster 0-5; the components "
              "below)")
        print("(ties in the score are broken by the historical "
              "volatility - the realized daily volatility - then the "
              "symbol)")

        # THE recommendation
        best = rows[0]
        print()
        if focus is not None and rank > 1:
            print(colored(f"THE REQUESTED ASSET FOR THE NEXT MONTH: "
                          f"{best['label']} (rank {rank} of "
                          f"{len(candidates)} - the pool's #1 is "
                          f"{candidates[0]['label']})", GREEN, use_color,
                          bold=True))
        else:
            print(colored(f"THE RECOMMENDATION FOR THE NEXT MONTH: {best['label']}",
                          GREEN, use_color, bold=True))
        print(f"  {best['label']} moved {best['pct']:+.1f}% "
              f"in the completed month {done_label} - the explosion zone - "
              f"and its vehicle is a {best['vehicle']}.")
        pts = [f"the vehicle score {best['v_score']}/10 (Rule 1, measured on "
               f"the weekly winners: the 3x leveraged products won 22/48 "
               f"weeks, the semis/AI complex 31/48)"]
        pts.append(f"the explosion score {best['e_score']:.1f}/10 (Rule 2: "
                   f"26/48 weekly winners came off a >=10% prior WEEK - "
                   f"the monthly move is the same idea, unmeasured)")
        if best['vol'] is not None:
            pts.append(f"the historical fuel {best['f_score']:.1f}/10: the "
                       f"realized daily volatility {best['vol']:.1f}% over the "
                       f"last {REALIZED_RETURNS} returns (the report's weekly "
                       f"winners ran a median 4.52%/day predicted - the "
                       f"full mark)")
        else:
            pts.append("NO realized volatility - fewer than "
                       f"{REALIZED_RETURNS + 1} bars of history")
        pts.append(f"the cluster {best['cluster']} (Rule 5: the winners "
                   f"repeat - 22 distinct assets over 48 weeks)")
        for p in pts:
            print(f"  - {p}")
        # both trade setups with the monthly stop
        entry = best['close']
        sigma = best['vol']
        print(f"\n  BOTH SIDES, each with its stop at {STOP_TIMES:g}x the "
              f"daily volatility x sqrt({TRADING_DAYS_MONTH}) - the weekly "
              f"calibration's logic scaled to a trading month (volatility "
              f"grows with the square root of time); NOT calibrated on "
              f"monthly winners:")
        if sigma:
            dist = STOP_TIMES * sigma * (TRADING_DAYS_MONTH ** 0.5)
            if dist >= 100.0:
                # the monthly distance exceeds the whole price: a LONG
                # can never be stopped below zero (its whole stake is
                # the risk); a SHORT's stop is still a real price above
                short_stop = entry * (1 + dist / 100.0)
                print(f"    the monthly stop distance is {dist:.1f}% - BEYOND "
                      f"the whole price: no long can be stopped that far")
                print(f"    LONG  entry {entry:.2f}  no stop below zero - the "
                      f"whole stake is the risk (100%): at 1% account risk "
                      f"{1.0 / 100:.2f}x the account")
                print(f"    SHORT entry {entry:.2f}  stop {short_stop:.2f} "
                      f"({dist:.1f}% above)  the risk {dist:.1f}%/unit: at 1% "
                      f"account risk {(1.0 / dist):.3f}x the account "
                      f"(no leverage)")
                print(f"    (volatility_target_stop.py --days "
                      f"{TRADING_DAYS_MONTH} gives this asset's calibrated "
                      f"target ladder and its 2x-daily-sigma stop)")
            else:
                long_stop = entry * (1 - dist / 100.0)
                short_stop = entry * (1 + dist / 100.0)
                print(f"    LONG  entry {entry:.2f}  stop {long_stop:.2f} "
                      f"({dist:.1f}% below)  the risk {dist:.1f}%/unit")
                print(f"    SHORT entry {entry:.2f}  stop {short_stop:.2f} "
                      f"({dist:.1f}% above)  the risk {dist:.1f}%/unit")
                print(f"    the position that makes the stop survivable: at 1% "
                      f"account risk, {(1.0 / dist):.3f}x the account "
                      f"(no leverage)")
        else:
            print("    (no realized volatility - run "
                  "volatility_target_stop.py with the realized fallback)")
        print(f"\n  THE DIRECTION, honestly: NOT forecast - the report's "
              f"weekly winners split 13 momentum continuations and 13 "
              f"snapback reversals from the same setup, and nothing "
              f"measured the monthly side; the explosion {best['pct']:+.1f}% "
              f"is the fuel for either.")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
