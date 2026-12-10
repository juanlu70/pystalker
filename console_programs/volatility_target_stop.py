#!/usr/bin/env python3
"""
volatility_target_stop.py - The best target and the best stop loss
level for any asset

Standalone (plain sqlite3 and numpy on the database file, no pystalker
imports): the target-and-stop program of the weekly strategy
(docs/all_2026_best_performing.md) - the companion of
next_week_recommendation.py. For any asset you could buy or sell with
that strategy, it sets the target and the stop from THE VOLATILITY
PREDICTOR's honest call for the next trading day (the same fuel the
strategy selects on):

  sigma_day = the predicted daily percent volatility of the asset
              (the journal volatility_predictions' latest row on a
              live run - run volatility_prediction.py first - or the
              honest as-of walk volatility_accuracy_days with --date),
              falling back to the REALIZED volatility (the standard
              deviation of the last 20 daily returns) when nothing is
              stored, flagged as the fallback. WITH --date ONLY WHAT
              EXISTED BY THAT DATE IS VISIBLE: the journal rows made
              after it are invisible (the latest row made on or
              before it is the freshest legal call).

THE CALIBRATED BEST STOP: K = 2.0x sigma_day. Measured on the 48 weekly
winners of 2026 (the analysis behind docs/all_2026_best_performing.md):
the winners' maximum adverse excursion within their winning week was a
median of only 0.47x sigma_day (12 of 48 never went against the entry
at all), and a stop at

     1.0x sigma_day would have stopped  8/26 winners (69% survive)
     1.5x sigma_day                    7/26        (73% survive)
     2.0x sigma_day                    4/26        (85% survive)
     3.0x sigma_day                    3/26        (88% survive)

2x is the sweet spot: it lets the winners run (85%) while staying a
meaningful distance from the entry - and it equals 0.9x sigma_week
(the weekly standard deviation of a 5-day hold, sigma_day x sqrt(5)),
about one weekly sigma, the classic size for a week-long position.
--stop-times overrides the multiple.

THE CALIBRATED BEST TARGET: the mirror measurement, fixed to THE
5-DAY HOLD (the weekly strategy's - the user's final word: "make the
target reach in 5 days only, forget about 3, 4, 6 and 7 days") - the
same 48 weekly winners, their maximum FAVORABLE excursion within the
5 bars after the week's baseline close (the touched extreme: the
high for a long, the low for a short), in units of the same honest
as-of sigma_day, on the 26 winners with the walk's honest call (the
walk covers through 2026-10-28 - the never-walked SNXX family and
the post-walk weeks have none). The winners travel several sigmas in
their winning week (the median favorable excursion: 10.27x), and the
fraction reaching K x sigma_day within those 5 bars:

     1.0x sigma_day    100%        3.0x sigma_day     96%
     1.5x             100%        4.0x               92%
     2.0x             100%        5.0x               88%
     2.24x (1x sigma_week) 100%   4.47x (2x sigma_week) 88%

THE BEST TARGET (the user's rule, the largest K still reached by at
least two thirds of the winners): 6.25x sigma_day (19/26 = 73%
reach), against the 2x stop a 3.1:1 reward:risk. --target-times
overrides the K.

The program prints THE TARGET LADDER - the stop ladder's exact rungs
(1x, 1.5x, 2x, 3x sigma_day, 1x and 2x sigma_week) plus the
recommended K as its own rung, each row with its PRICE LEVEL, its
percent distance and its reach within the 5-day hold, the <==
marking the recommendation - THE RECOMMENDED target (with its
reward:risk against the recommended stop), the whole STOP LADDER, THE
RECOMMENDED stop, and THE POSITION that makes the stop survivable
(the risk per unit -> the position size at --risk percent of the
account: the leveraged vehicles need tiny positions because their
sigma is huge). --stop shows only the stop section, --target only
the target section; no flag shows both, and both flags show both.

The database is only READ (mode=ro). The bar timestamps are rendered in
the system's local time on every platform (on Windows, whose calendar
cannot render the epochs before 1970, the bar's own calendar day is
derived from the epoch itself - the same date the other platforms show);
with --date only the bars of that day or earlier are seen (a bar is
stamped at its own day's midnight, so the 24/7 assets' bar of the
following day does not leak into a past check).

The console programs' common flags: --db, --asset (ONE rule in every
console program: the official symbol, its personalized display name, or
an unambiguous part of either - an exact match wins), --date (a validated
YYYY-MM-DD) and --no-color.

Usage:
  python console_programs/volatility_target_stop.py --asset AAPL
  python console_programs/volatility_target_stop.py --asset SKDD --direction short
  python console_programs/volatility_target_stop.py --asset SPY --entry 612.50 --stop-times 3
  python console_programs/volatility_target_stop.py --asset MRNA --date 2026-11-20
  python console_programs/volatility_target_stop.py --asset SOXL --target
  python console_programs/volatility_target_stop.py --asset SOXL --target-times 3
"""
import argparse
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

# the measured best stop (the docstring's calibration): 2x the
# predicted daily volatility
STOP_TIMES_DEFAULT = 2.0
SQRT5 = 5 ** 0.5

# THE CALIBRATED BEST TARGET for THE 5-DAY HOLD (the docstring's
# calibration): the largest K x sigma_day still reached by at least
# two thirds of the 26 winners with the honest walk sigma - the hold
# is THE WEEK, fixed (the user's final word: "make the target reach
# in 5 days only, forget about 3, 4, 6 and 7 days")
TARGET_TIMES_DEFAULT = 6.25
# the winners' median favorable excursion (K x sigma_day) within the
# 5 bars - the context of the reach numbers
TARGET_MEDIAN_EXCURSION = 10.27
# THE CALIBRATION'S REACH, one source of truth: of the 26 winners
# with the honest walk sigma, how many reach K x sigma_day within the
# 5-day hold - the ladder's REACH column and the notes derive from it
TARGET_REACH_N = 26
TARGET_REACH = {
    1.0: 26,
    1.5: 26,
    2.0: 26,
    3.0: 25,
    4.0: 24,
    5.0: 23,
    SQRT5: 26,          # 1x sigma_week
    2 * SQRT5: 23,     # 2x sigma_week
    3.75: 25,
    4.75: 23,
    6.25: 19,           # the calibrated best
    7.25: 15,
    8.0: 14,
}


def reach_count(K):
    """The calibration's reach count for K within the 5-day hold,
    None when K was never measured."""
    for mk, count in TARGET_REACH.items():
        if abs(K - mk) < 1e-9:
            return count
    return None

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
    """The personalized display name, None when there is none (read
    straight from the settings table - this program is standalone)."""
    try:
        row = conn.execute(
            f'SELECT value FROM "{symbol}_settings" WHERE key = ?',
            ('display_name',)).fetchone()
        return row[0] if row and row[0] else None
    except sqlite3.OperationalError:
        return None


def load_closes(conn, symbol):
    """(timestamps, closes) of the asset's daily bars."""
    try:
        rows = conn.execute(
            f'SELECT timestamp, close FROM "{symbol}_bars" '
            f'WHERE close IS NOT NULL ORDER BY timestamp').fetchall()
    except sqlite3.OperationalError:
        return None, None
    if not rows:
        return None, None
    return (np.array([int(r[0]) for r in rows]),
            np.array([float(r[1]) for r in rows]))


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


def resolve_asset(assets, text):
    """The asset behind an --asset value: THE ONE RULE of the console
    programs - its official symbol, its personalized display name, or an
    unambiguous part of either, all case-insensitive; an EXACT symbol or
    display name wins over the parts (so SKDD is SKDD, not also
    SKDDUSDT). Exits with a clean message when nothing matches or several
    do (the candidates are listed). assets: (symbol, display name) pairs,
    the symbol standing in when an asset has no display name."""
    typed = text.strip().lower()
    matches = ([(s, n) for s, n in assets
                if typed and typed in (s.lower(), n.lower())]
               or [(s, n) for s, n in assets
                   if typed and (typed in s.lower() or typed in n.lower())])
    if not matches:
        hint = ', '.join(s if n == s else f"{s} ({n})" for s, n in assets[:8])
        print(f"Asset \"{text}\" is not in the database. Stored assets: {hint}"
              f"{' ...' if len(assets) > 8 else ''}")
        sys.exit(1)
    if len(matches) > 1:
        hint = ', '.join(s if n == s else f"{s} ({n})" for s, n in matches[:8])
        print(f"\"{text}\" matches several assets: {hint}"
              f"{' ...' if len(matches) > 8 else ''} - be more specific")
        sys.exit(1)
    return matches[0]


def predicted_vol(conn, symbol, raw_ts, anchor_ts, as_of=None):
    """(sigma, source, date, stale) - the honest predicted daily
    volatility: the as-of walk for the next trading day after the
    anchor (raw_ts: the UNFILTERED bars - with --date the future bars
    live beyond the cutoff), then the journal's latest row, then None.
    With --date, ONLY WHAT EXISTED BY THAT DATE: the journal rows made
    after the as-of day are invisible (the latest row made on or
    before it is the freshest legal call - no future leaking into a
    past check)."""
    nxt = raw_ts[raw_ts > anchor_ts]
    first_day = (bar_datetime(nxt[0]).strftime('%Y-%m-%d')
                 if len(nxt) else None)
    if first_day:
        row = conn.execute(
            'SELECT pred_vol, prob FROM volatility_accuracy_days '
            'WHERE symbol = ? AND predicted_for = ?', (symbol, first_day)).fetchone()
        if row and row[0] is not None:
            return abs(row[0]), f"the as-of walk (prob_high {row[1]:.2f})", first_day, False
    if as_of:
        rows = conn.execute(
            'SELECT predicted_vol, prob_high, predicted_date, made_at '
            'FROM volatility_predictions WHERE symbol = ? AND made_at <= ? '
            'ORDER BY made_at DESC LIMIT 1', (symbol, as_of + 'T23:59:59')).fetchall()
    else:
        rows = conn.execute(
            'SELECT predicted_vol, prob_high, predicted_date, made_at '
            'FROM volatility_predictions WHERE symbol = ? '
            'ORDER BY made_at DESC LIMIT 1', (symbol,)).fetchall()
    if rows and rows[0][0] is not None:
        stale = (first_day is not None and rows[0][2] != first_day)
        return (abs(rows[0][0]),
                f"the journal (prob_high {rows[0][1]:.2f})",
                rows[0][2], stale)
    return None, None, None, False


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="the best target and the best stop loss level for "
                    "any asset, from the volatility predictor's honest "
                    "call - the target calibrated on the 2026 weekly "
                    "winners (the largest K x sigma reached by at least "
                    "two thirds of them within 3-7 days), the stop "
                    "calibrated at 2x the predicted daily volatility")
    parser.add_argument('--db', default=DB_DEFAULT,
                        help=f"path to the database (default: {DB_DEFAULT})")
    parser.add_argument('--asset', required=True, metavar='NAME',
                        help="the asset - its official symbol, its personalized "
                             "display name, or an unambiguous part of either "
                             "(an exact match wins)")
    parser.add_argument('--direction', choices=('long', 'short'),
                        default='long',
                        help="the side you would trade (default: long)")
    parser.add_argument('--entry', type=float, default=None, metavar='PRICE',
                        help="your entry price (default: the last close)")
    parser.add_argument('--stop-times', type=float, default=STOP_TIMES_DEFAULT,
                        metavar='K',
                        help=f"the stop as K times the predicted daily "
                             f"volatility (default: {STOP_TIMES_DEFAULT:g}, "
                             f"the measured best for the weekly strategy)")
    parser.add_argument('--target-times', type=float, default=None,
                        metavar='K',
                        help="the target as K times the predicted daily "
                             "volatility, overriding the calibrated best "
                             f"(default: {TARGET_TIMES_DEFAULT:g}x, the "
                             "measured best for the 5-day hold)")
    parser.add_argument('--risk', type=float, default=1.0, metavar='PCT',
                        help="the account risk percent for the position "
                             "size line (default: 1)")
    parser.add_argument('--date', default=None, type=date_arg, metavar='YYYY-MM-DD',
                        help="as of this past day (only the bars of that day or "
                             "earlier are seen; the walk's honest prediction for "
                             "the next day)")
    parser.add_argument('--stop', action='store_true',
                        help="show only the stop section (default: both the "
                             "target and the stop)")
    parser.add_argument('--target', action='store_true',
                        help="show only the target section (default: both)")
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
        symbol, _ = resolve_asset(
            [(s, get_display_name(conn, s) or s) for s in symbols], args.asset)

        ts, c = load_closes(conn, symbol)
        if ts is None or not len(c):
            print(f"{symbol} has no price data.")
            sys.exit(1)
        raw_ts = ts
        # the cutoff is the local midnight that ENDS the as-of day: a bar
        # is stamped at its own day's midnight, so only the bars STAMPED
        # BEFORE it belong to the as-of day or earlier - the 24/7 assets'
        # bar of the following day must not leak into a past check
        cutoff = (midnight_ts(args.date) + 86400
                  if args.date else None)
        if cutoff is not None:
            keep = ts < cutoff
            ts, c = ts[keep], c[keep]
        if not len(c):
            print(f"{symbol} has no price data up to {args.date}.")
            sys.exit(1)

        use_color = not args.no_color
        entry = args.entry if args.entry is not None else float(c[-1])
        anchor = bar_datetime(ts[-1]).strftime('%Y-%m-%d')
        name = get_display_name(conn, symbol) or symbol

        sigma, source, sigma_date, stale = predicted_vol(conn, symbol,
                                                         raw_ts, float(ts[-1]),
                                                         as_of=(args.date.isoformat() if args.date else None))
        realized = None
        if len(c) >= 21:
            rets = (c[-21:] / c[-22:-1] - 1) * 100
            realized = float(np.std(rets, ddof=1))
        if sigma is None:
            sigma = realized
            source = None

        print(f"Report generated: "
              f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}")
        print(f"VOLATILITY TARGET & STOP  {name} ({symbol})  "
              f"{args.direction.upper()}  (the data as of {anchor})")
        print(f"Entry: {entry:.2f}"
              + ("  (your --entry)" if args.entry is not None
                 else f"  (the last close {anchor})"))
        if source:
            print(f"The predicted daily volatility: {sigma:.2f}%  "
                  f"[{source}, for {sigma_date}]")
            if stale:
                print(f"  NOTE: the stored prediction targets {sigma_date}, "
                      f"not the next trading day - run "
                      f"volatility_prediction.py for a fresh one")
        else:
            print(f"The predicted daily volatility: none stored - the "
                  f"REALIZED fallback: {sigma:.2f}% "
                  f"(the standard deviation of the last 20 daily returns)")
        if realized is not None and source:
            print(f"The realized 20-day volatility for context: "
                  f"{realized:.2f}%")
        if sigma is None or sigma <= 0:
            print("\nNo volatility to work with (no prediction stored and "
                  "less than 21 bars).")
            sys.exit(1)

        long_side = args.direction == 'long'
        # the section filters: no flag shows both, --stop only the
        # stop, --target only the target, both flags both again
        show_stop = (not args.target) or args.stop
        show_target = (not args.stop) or args.target

        def stop_price(K):
            """the stop at K x sigma from the entry, on the correct side."""
            d = K * sigma / 100.0
            return entry * (1 - d) if long_side else entry * (1 + d)

        def target_price(K):
            """the target at K x sigma from the entry, on the PROFIT
            side: above the entry for a long, below it for a short."""
            d = K * sigma / 100.0
            return entry * (1 + d) if long_side else entry * (1 - d)

        if show_stop:
            print(f"\nTHE STOP LADDER (K x the predicted daily volatility):")
            print(f"{'K':>6}{'LEVEL':>12}{'DISTANCE':>10}   note")
            ladder = [(1.0, '1x sigma_day - the tight'), (1.5, 'the suite/suite '
                      'study default'), (2.0, 'THE MEASURED BEST (85% of the 2026 '
                      'winners survived it)'), (3.0, '3x sigma_day'),
                      (SQRT5, '1x sigma_week (the weekly one-sigma)'),
                      (2 * SQRT5, '2x sigma_week - the wide')]
            for K, note in ladder:
                mark = '  <==' if abs(K - args.stop_times) < 1e-9 else ''
                print(f"{K:>6.2f}{stop_price(K):>12.2f}"
                      f"{K * sigma:>9.2f}%   {note}{mark}")

            price = stop_price(args.stop_times)
            dist = args.stop_times * sigma
            print()
            print(colored(f"THE RECOMMENDED STOP: {price:.2f}  "
                          f"({dist:.2f}% {'below' if long_side else 'above'} "
                          f"the entry)", GREEN, use_color, bold=True))
            print(f"  {args.stop_times:g}x the predicted daily volatility "
                  f"({sigma:.2f}%/day) - the calibration measured on the 2026 "
                  f"weekly winners: the median adverse excursion within their "
                  f"winning weeks was only 0.47x, so 2x clears the normal noise; "
                  f"1.5x would have stopped 27% of them and 3x only saves 3 more")
            print(f"  the position that makes it survivable: the risk per unit "
                  f"is {dist:.2f}% -> at --risk {args.risk:g}% of the account, "
                  f"the position = {args.risk / dist:.2f}x the account "
                  f"(no leverage; a 3x vehicle needs this smallness)")
            if not long_side:
                print(f"  (a SHORT: the stop sits ABOVE the entry - the price "
                      f"rising to {price:.2f} is the exit)")

        if show_target:
            K_t = (args.target_times if args.target_times is not None
                   else TARGET_TIMES_DEFAULT)

            print(f"\nTHE TARGET LADDER (K x the predicted daily "
                  f"volatility, the reach within the 5-day hold):")
            print(f"{'K':>6}{'LEVEL':>12}{'DISTANCE':>10}{'REACH':>8}   note")
            # THE STOP LADDER'S EXACT RUNGS (the user's request: "the
            # stop ladder was great and I want the same with targets")
            # - the day multiples first, then the weekly sigmas - and
            # the recommended K as its own rung, inserted in its
            # natural place, the <== marking it
            rows = [(1.0, '1x sigma_day - the tight'),
                    (1.5, '1.5x sigma_day'),
                    (2.0, '2x sigma_day'),
                    (3.0, '3x sigma_day'),
                    (SQRT5, '1x sigma_week (the weekly one-sigma)'),
                    (2 * SQRT5, '2x sigma_week - the wide')]
            if not any(abs(K - K_t) < 1e-9 for K, _ in rows):
                count = reach_count(K_t)
                if args.target_times is not None:
                    best_note = '(your --target-times)'
                elif count:
                    best_pct = count / TARGET_REACH_N
                    best_note = (f"THE MEASURED BEST ({best_pct:.0%} of "
                                 f"the 2026 winners reached it within "
                                 f"5 days)")
                else:
                    best_note = 'the recommendation'
                best = (K_t, best_note)
                if K_t < SQRT5:
                    # among the day multiples, in its sorted place
                    pos = next((i for i, (K, _) in enumerate(rows)
                                if K < SQRT5 and K > K_t), 4)
                    rows.insert(pos, best)
                elif K_t < 2 * SQRT5:
                    rows.insert(5, best)   # before the 2x sigma_week rung
                else:
                    rows.append(best)      # beyond the weekly sigmas
            for K, note in rows:
                mark = '  <==' if abs(K - K_t) < 1e-9 else ''
                count = reach_count(K)
                reach_txt = (f"{count / TARGET_REACH_N:>7.0%}"
                             if count is not None else '-'.rjust(7))
                lvl = target_price(K)
                if lvl <= 0:
                    # a short's target below zero: no price can ever
                    # reach it - the honest cell is the unreachable dash
                    lvl_txt = '-'.rjust(12)
                    note += ' - beyond zero, unreachable'
                else:
                    lvl_txt = f"{lvl:>12.2f}"
                print(f"{K:>6.2f}{lvl_txt}"
                      f"{K * sigma:>9.2f}%{reach_txt}   {note}{mark}")

            price_t = target_price(K_t)
            cal_count = (reach_count(K_t)
                         if args.target_times is None else None)
            print()
            if price_t <= 0:
                print(colored(f"THE RECOMMENDED TARGET: beyond zero - no "
                              f"reachable target at {K_t:g}x the volatility "
                              f"on the short side",
                              RED, use_color, bold=True))
            else:
                print(colored(f"THE RECOMMENDED TARGET: {price_t:.2f}  "
                              f"({K_t * sigma:.2f}% "
                              f"{'above' if long_side else 'below'} the entry)",
                              GREEN, use_color, bold=True))
            print(f"  {K_t:g}x the predicted daily volatility "
                  f"({sigma:.2f}%/day)"
                  + ("  (your --target-times)" if args.target_times is not None
                     else " - the calibration's best for the 5-day hold: "
                          "the largest K still reached by at least two "
                          "thirds of the winners"))
            if cal_count:
                print(f"  the calibration: {cal_count}/{TARGET_REACH_N} = "
                      f"{cal_count / TARGET_REACH_N:.0%} of the 2026 "
                      f"weekly winners reached {K_t:g}x within 5 days "
                      f"(their median favorable excursion: "
                      f"{TARGET_MEDIAN_EXCURSION:.2f}x)")
            print(f"  the reward:risk against the recommended stop: "
                  f"{K_t:g}x vs {args.stop_times:g}x = "
                  f"{K_t / args.stop_times:.1f}:1")
            if not long_side and price_t > 0:
                print(f"  (a SHORT: the target sits BELOW the entry - the "
                      f"price falling to {price_t:.2f} is the profit)")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
