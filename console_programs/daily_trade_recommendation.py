#!/usr/bin/env python3
"""
daily_trade_recommendation.py - The trend call and tomorrow's levels

Standalone (plain sqlite3 and numpy on the database file, no pystalker
imports), the database only READ (mode=ro): the DAILY recommendation
program built from the three studies of docs/volatility_and_levels_study/
- data_flaws_found.md, trend_rule_backtest.md and levels_calendar.md.
Every asset's bars are checked first (1); for every asset whose bars can
be used it prints two things (2 and 3), both decided at the close of the
last bar and meant for the next day:

  1. THE DATA CHECKS (data_flaws_found.md) decide whether an asset is used
     at all. An asset is NOT USED when:
       - one of its last --check-bars (default 250) bars has no range (its
         high equals its low: the day's range is unknown, and so is every
         measure built on highs and lows), or
       - the open and the close are the same price on more than a quarter
         of its last 60 bars (the sign of a close that is a day old: on
         EURUSD=X and CHFUSD=X the daily close delivered by Yahoo Finance
         is the price at the START of the day, which made a true rise look
         like a gain of the next day).
     An asset also needs at least 61 bars. The assets not used are listed
     with their reasons.
  2. THE TREND CALL (trend_rule_backtest.md): be invested (long, never
     short) when the close is higher than the close --look-back (default
     20) days earlier; otherwise stay in cash. The position decided at a
     close is held over the next day. The call is given for BITCOIN,
     ETHEREUM and SOLANA (any source: the base name of the ticker) - the
     assets on which the study found the rule far ahead of staying invested
     all the time while being out of the market about half of the days -
     and NOT for the others, where the same rule gave no reliable gain
     (stock indices, gold, PAXG). --trend-all gives the call for every
     asset anyway, marked as not supported by the study. The program also
     prints the close the NEXT call is made against (the close of the bar
     --look-back days back from tomorrow): a close above it keeps or starts
     the long, a close below it ends it - and how many days the call has
     held.
  3. TOMORROW'S RANGE AND LEVELS (levels_calendar.md): the range of the
     next day, from its low to its high as a share of the last close. The
     prediction is the geometric mean of the last 20 ranges times a
     fitted factor for the size of today's range, the size and direction
     of today's move, the weekday of tomorrow (Saturday and Sunday for
     assets that trade on weekends), the calendar of tomorrow (the first
     trading day of a month, the first Friday of a month, the first
     trading day of a quarter, the third Friday) and, for the assets that
     trade on weekends, a weekday with the US stock market closed. In the
     study this had 5% to 15% less error than the plain average range of
     the last 20 days on data the factor was not fitted on, and a smaller
     error on almost every asset. THE LEVELS are the range above and below
     the last close that held the next day's high and low on about 80% of
     the days: they say where the high and the low can be expected, they
     are not targets and not stops (the study found the levels little
     better than those from the plain average range).

THE FACTORS are fixed numbers in this file, fitted once on 2026-12-19 on
369,650 days of the 64 assets of the study whose bars can be used. The
method, not these exact numbers, is what the study checked on data it was
not fitted on. The weekend and US-holiday effects were measured on four
crypto assets; applied to other assets that trade on weekends they are an
extrapolation.

THE BARS: one bar per calendar day in the system's local time, as the
application stores them. The bar of the current day may be INCOMPLETE (its
close is the latest price): the program says so, and the call made on it
can change by the close. --date runs the program as of a past day (only
the bars of that day or earlier are seen), so a past recommendation can be
read as it would have been made.

The tickers are shown as SOURCE/TICKER - Phemex/BTCUSDT, Yahoo/BTC-USD,
Pionex/... - each asset's data source read from its settings table (the
default source, which the application never writes there, is Yahoo). A row
with a personalized display name shows 'Name (Source/Ticker)'.

The console programs' common flags: --db, --asset (ONE rule in every
console program: the official symbol, its personalized display name, or
an unambiguous part of either - an exact match wins), --date (a validated
YYYY-MM-DD) and --no-color.

Usage:
  python console_programs/daily_trade_recommendation.py
  python console_programs/daily_trade_recommendation.py --asset BTC-USD
  python console_programs/daily_trade_recommendation.py --look-back 60
  python console_programs/daily_trade_recommendation.py --date 2026-12-12
  python console_programs/daily_trade_recommendation.py --trend-all
"""
import argparse
import math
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


# ------------------------------------------------ the data checks (data_flaws_found.md)
CHECK_BARS_DEFAULT = 250    # a day without a range among these last bars: not used
STALE_BARS = 60             # the stale-close sign is counted over these last bars
STALE_SHARE_DEFAULT = 0.25  # ... and disqualifies the asset above this share
MIN_BARS = 61               # the stale-close count (60 bars) and today's figures

# ------------------------------------------------ the trend call (trend_rule_backtest.md)
LOOK_BACK_DEFAULT = 20     # the close of this many days back is the trend's reference
TREND_BASES = ('BTC', 'ETH', 'SOL')   # the assets on which the study found the gain

# ------------------------------------------------ tomorrow's range and levels (levels_calendar.md)
RANGE_DAYS = 20             # the ranges and the returns of the last 20 days
# The factor's coefficients, fitted once on 2026-12-19 on 369,650 days of
# the 64 assets of the study whose bars can be used (the assets with a
# stale close or days without a range left out): the factor is the
# exponential of the sum coefficient x value. The values of a day:
#   0 the constant (1)
#   1 today's range against the geometric mean of the 20 days before it
#     (the logarithm of their ratio)
#   2 today's rise in standard deviations of the 20 days before (0 when today
#     fell), 3 today's fall the same way (0 when today rose)
#   4 tomorrow is Saturday, 5 tomorrow is Sunday - the assets trading on
#     weekends only (the study's crypto assets)
#   6 tomorrow is Monday, 7 Wednesday, 8 Thursday (Tuesday and Friday are
#     the reference)
#   9 tomorrow is the first trading day of a month, 10 the first Friday of
#     a month, 11 the first trading day of a quarter, 12 the third Friday
#   13 tomorrow is a weekday with the US stock market closed - the assets
#     trading on weekends only
BETA = (-0.025613, 0.247578, -0.011033, -0.039243, -0.420917, -0.097158, -0.009376,
        0.031704, 0.038238, 0.070320, 0.045887, 0.035227, -0.017863, -0.176336)
# THE LEVELS: the width that held the next day's high and low on 80% of the
# fitting days is this multiple of the predicted range, and this share of it
# lies above the close (the rest below it)
LEVELS_TIMES = 2.726486
LEVELS_SHARE = 0.522566

GREEN = '\033[32m'
RED = '\033[31m'
YELLOW = '\033[33m'
BOLD = '\033[1m'
RESET = '\033[0m'

WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday',
            'Saturday', 'Sunday')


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
    name."""
    src = data_source(conn, symbol)
    return f"{SOURCE_LABELS.get(src, src.capitalize())}/{symbol}"


def asset_label(conn, symbol):
    """The ASSET cell: 'Name (Source/Ticker)' when the asset has a
    personalized display name, 'Source/Ticker' otherwise."""
    name = get_display_name(conn, symbol)
    tick = ticker_label(conn, symbol)
    return f"{name} ({tick})" if name else tick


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


# --------------------------------------------------------------- the bars
def load_bars(conn, symbol, cutoff):
    """(dates, open, high, low, close) of the asset's daily bars stamped
    before the cutoff (None for every bar) - one bar per calendar day, the
    last stamp of a day winning, as the application reads them; None when
    the asset has no usable bar."""
    try:
        rows = conn.execute(
            f'SELECT timestamp, open, high, low, close FROM "{symbol}_bars" '
            f'ORDER BY timestamp').fetchall()
    except sqlite3.OperationalError:
        return None
    by_day = {}
    for ts, o, h, l, c in rows:
        if ts is None or (cutoff is not None and int(ts) >= cutoff):
            continue
        try:
            values = (float(o), float(h), float(l), float(c))
        except (TypeError, ValueError):
            continue
        if min(values) <= 0:
            continue
        by_day[bar_datetime(ts).date()] = (int(ts), values)
    if not by_day:
        return None
    days = sorted(by_day, key=lambda d: by_day[d][0])
    table = np.array([by_day[d][1] for d in days], dtype=float)
    return days, table[:, 0], table[:, 1], table[:, 2], table[:, 3]


def base_name(symbol):
    """The asset behind a ticker: the known quote and source suffixes
    removed (BTC-USD, BTCUSDT and BTC_USDT all give BTC; SOXL stays SOXL)."""
    s = symbol.upper()
    for suffix in ('_USDT', '-USD', 'USDT', 'USDC', '=X', '=F'):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[:-len(suffix)]
    return s


def data_check(h, l, o, c, check_bars, stale_share):
    """Whether the bars can be used: (usable, the reasons when not). The
    two checks of data_flaws_found.md, over the last bars."""
    reasons = []
    tail_h, tail_l = h[-check_bars:], l[-check_bars:]
    flat = int(np.sum(tail_h == tail_l))
    if flat:
        reasons.append(f"{flat} of its last {len(tail_h)} bars have no range "
                       f"(the high equals the low)")
    tail = slice(-STALE_BARS, None)
    width = h[tail] - l[tail]
    same = np.abs(o[tail] - c[tail]) <= np.maximum(0.02 * width, 1e-12)
    if float(np.mean(same)) > stale_share:
        reasons.append(f"the open and the close are the same price on "
                       f"{int(np.sum(same))} of its last {len(same)} bars "
                       f"(a close that looks a day old)")
    return not reasons, reasons


# --------------------------------------------------------------- the trend call
def trend_call(c, look_back):
    """The trend rule at the last close. Returns None with too few bars, or
    {'long': whether to be invested over the next day, 'since': how many
    days the call has held (the last included), 'ref': the close of
    look_back days back (today's reference), 'next_ref': the close the
    call after this one is made against (the bar look_back days back from
    tomorrow)}."""
    n = len(c)
    if n < look_back + 1:
        return None
    signal = c[look_back:] > c[:-look_back]
    long_now = bool(signal[-1])
    since = 1
    while since < len(signal) and bool(signal[-1 - since]) == long_now:
        since += 1
    return {'long': long_now, 'since': since,
            'ref': float(c[n - 1 - look_back]),      # the close of look_back days back
            'next_ref': float(c[n - look_back])}     # look_back days back from tomorrow


# --------------------------------------------------------------- the US market calendar
def easter(year):
    """Easter Sunday of a year (the Gregorian computus)."""
    a, b, cc = year % 19, year // 100, year % 100
    d, e, f = b // 4, b % 4, (b + 8) // 25
    g = (b - f + 1) // 3
    hh = (19 * a + b - d - g + 15) % 30
    i, k = cc // 4, cc % 4
    ll = (32 + 2 * e + 2 * i - hh - k) % 7
    m = (a + 11 * hh + 22 * ll) // 451
    month = (hh + ll - 7 * m + 114) // 31
    day = ((hh + ll - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def nth_weekday(year, month, weekday, n):
    """The n-th weekday of a month (weekday: Monday = 0)."""
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def observed(year, month, day):
    """A fixed-date holiday as the New York Stock Exchange observes it: on
    the day itself, the Friday before when it falls on a Saturday, the
    Monday after when it falls on a Sunday. New Year's Day is the
    exception: when it falls on a Saturday the market stays open on the
    Friday before (the Saturday itself is no weekday, so no closing day
    comes out of it)."""
    d = date(year, month, day)
    if d.weekday() == 5:
        return d if (month, day) == (1, 1) else d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def rule_holidays(year):
    """The weekdays the US stock market closes every year by rule."""
    last_monday = date(year, 5, 31)
    last_monday -= timedelta(days=last_monday.weekday())
    days = {observed(year, 1, 1), nth_weekday(year, 1, 0, 3),
            nth_weekday(year, 2, 0, 3), easter(year) - timedelta(days=2), last_monday,
            observed(year, 6, 19), observed(year, 7, 4),
            nth_weekday(year, 9, 0, 1), nth_weekday(year, 11, 3, 4),
            observed(year, 12, 25)}
    return {d for d in days if d.weekday() < 5}


class UsCalendar:
    """The weekdays the US stock market was or will be closed: read from
    SPY's bars inside their own dates (a weekday without a bar), and by the
    exchange's rules outside them."""

    def __init__(self, conn, cutoff):
        bars = load_bars(conn, 'SPY', cutoff)
        self.days = set(bars[0]) if bars else set()
        self.first = min(self.days) if self.days else None
        self.last = max(self.days) if self.days else None
        self.rules = {}

    def closed(self, day):
        """Whether the US stock market is closed on a weekday."""
        if self.first is not None and self.first <= day <= self.last:
            return day not in self.days
        if day.year not in self.rules:
            self.rules[day.year] = rule_holidays(day.year)
        return day in self.rules[day.year]


# --------------------------------------------------------------- tomorrow's range and levels
def next_day(last_day, weekend):
    """The day after the last bar: the next calendar day for an asset that
    trades on weekends, the next weekday otherwise."""
    tomorrow = last_day + timedelta(days=1)
    if not weekend:
        while tomorrow.weekday() >= 5:
            tomorrow += timedelta(days=1)
    return tomorrow


def tomorrow_range(o, h, l, c, last_day, weekend, us):
    """Tomorrow's range as a share of the last close and the plain average
    range of the last RANGE_DAYS days, or None with a missing value. The
    calculations are those of levels_calendar.md."""
    n = len(c)
    k = RANGE_DAYS
    pc = c[:-1]
    with np.errstate(divide='ignore', invalid='ignore'):
        rng = (h[1:] - l[1:]) / pc * 100.0        # the range over the previous close
        ret = (c[1:] / pc - 1.0) * 100.0
        logr = np.where(rng > 0, np.log(np.where(rng > 0, rng, 1.0)), np.nan)
    if n < k + 2 or np.isnan(logr[-k - 1:]).any():
        return None
    r_before = ret[-k - 1:-1]                    # the returns of the 20 days before today
    if np.isnan(r_before).any():
        return None
    mean = float(np.mean(r_before))
    sd = math.sqrt(max(float(np.mean(r_before * r_before)) - mean * mean, 1e-12))
    if not sd > 0:
        return None
    z = float(ret[-1]) / sd
    geo = math.exp(float(np.mean(logr[-k:])))     # the 20 days ending today
    x_rel = float(logr[-1]) - float(np.mean(logr[-k - 1:-1]))

    tomorrow = next_day(last_day, weekend)
    wd = tomorrow.weekday()
    first_of_month = tomorrow.month != last_day.month
    values = (
        1.0,
        x_rel,
        min(max(z, 0.0), 3.0),
        min(max(z, -3.0), 0.0),
        1.0 if weekend and wd == 5 else 0.0,
        1.0 if weekend and wd == 6 else 0.0,
        1.0 if wd == 0 else 0.0,
        1.0 if wd == 2 else 0.0,
        1.0 if wd == 3 else 0.0,
        1.0 if first_of_month else 0.0,
        1.0 if wd == 4 and tomorrow.day <= 7 else 0.0,
        1.0 if first_of_month and tomorrow.month in (1, 4, 7, 10) else 0.0,
        1.0 if wd == 4 and 15 <= tomorrow.day <= 21 else 0.0,
        1.0 if weekend and wd < 5 and us.closed(tomorrow) else 0.0,
    )
    factor = math.exp(float(np.dot(np.array(values), np.array(BETA))))
    return {'range': float(geo * factor), 'plain': float(np.mean(rng[-k:])),
            'factor': factor, 'tomorrow': tomorrow}


def day_marks(tomorrow, last_day, weekend, us):
    """What tomorrow is on the calendar (for the listing)."""
    marks = []
    if tomorrow.month != last_day.month:
        if tomorrow.month in (1, 4, 7, 10):
            marks.append('the first trading day of a quarter')
        else:
            marks.append('the first trading day of a month')
    wd = tomorrow.weekday()
    if wd == 4 and tomorrow.day <= 7:
        marks.append('the first Friday of a month')
    if wd == 4 and 15 <= tomorrow.day <= 21:
        marks.append('the third Friday of a month')
    if weekend and wd < 5 and us.closed(tomorrow):
        marks.append('the US stock market is closed')
    return marks


def days_behind(last_day, weekend, today):
    """How many days older than the newest bar the asset should have its
    last bar is (0 when it is the newest): yesterday for an asset that
    trades on weekends, the last weekday for the others."""
    newest = today - timedelta(days=1)
    if not weekend:
        while newest.weekday() >= 5:
            newest -= timedelta(days=1)
    return max((newest - last_day).days, 0)


def levels(close, predicted):
    """The prices above and below the last close between which the next
    day's high and the low stayed on about 80% of the days (the lower one
    is None when it would not be positive)."""
    width = LEVELS_TIMES * predicted / 100.0
    upper = close * (1.0 + LEVELS_SHARE * width)
    lower = close * (1.0 - (1.0 - LEVELS_SHARE) * width)
    return upper, (lower if lower > 0 else None)


def money(value):
    return f"{value:,.2f}"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="the daily trade recommendation - the trend call and "
                    "tomorrow's range and levels for every asset whose bars "
                    "can be used, from the three studies of "
                    "docs/volatility_and_levels_study")
    parser.add_argument('--db', default=DB_DEFAULT,
                        help=f"path to the database (default: {DB_DEFAULT})")
    parser.add_argument('--asset', default=None, metavar='NAME',
                        help="one asset instead of the list (the console "
                             "programs' one rule: the official symbol, its "
                             "display name or an unambiguous part of "
                             "either) - its lines, or the reason it is not used")
    parser.add_argument('--look-back', type=int, default=LOOK_BACK_DEFAULT, metavar='DAYS',
                        help=f"the trend rule's look-back in days (default: {LOOK_BACK_DEFAULT})")
    parser.add_argument('--check-bars', type=int, default=CHECK_BARS_DEFAULT, metavar='N',
                        help=f"an asset with a day without a range among its "
                             f"last N bars is not used (default: {CHECK_BARS_DEFAULT})")
    parser.add_argument('--stale-share', type=float, default=STALE_SHARE_DEFAULT, metavar='SHARE',
                        help=f"an asset whose open and close are the same "
                             f"price on more than this share of its last "
                             f"{STALE_BARS} bars is not used (default: {STALE_SHARE_DEFAULT:g})")
    parser.add_argument('--trend-all', action='store_true',
                        help="give the trend call for every asset, not only "
                             "Bitcoin, Ethereum and Solana (the study found "
                             "no reliable gain of the rule on the others)")
    parser.add_argument('--date', default=None, type=date_arg, metavar='YYYY-MM-DD',
                        help="run as of this past day (only the bars of that "
                             "day or earlier are seen)")
    parser.add_argument('--no-color', action='store_true',
                        help="plain text without ANSI colors")
    args = parser.parse_args(argv)

    if args.look_back < 1:
        sys.exit("--look-back must be at least 1 day")
    if args.check_bars < STALE_BARS:
        sys.exit(f"--check-bars must be at least {STALE_BARS}")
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
            symbols = [focus]

        # the as-of day: a bar is stamped at its own day's midnight, so
        # the bars stamped before the END of the day belong to it or
        # earlier (the 24/7 assets' bar of the following day must not
        # leak into a past run)
        cutoff = midnight_ts(args.date) + 86400 if args.date else None
        use_color = not args.no_color
        today = datetime.now().date()
        us = UsCalendar(conn, cutoff)

        rows, skipped = [], []
        for s in symbols:
            bars = load_bars(conn, s, cutoff)
            if bars is None:
                skipped.append((s, ['it has no usable bar']))
                continue
            days, o, h, l, c = bars
            if len(c) < MIN_BARS:
                skipped.append((s, [f"only {len(c)} bars (at least {MIN_BARS} needed)"]))
                continue
            usable, reasons = data_check(h, l, o, c, min(args.check_bars, len(c)), args.stale_share)
            if not usable:
                skipped.append((s, reasons))
                continue
            last_day = days[-1]
            # an asset that trades on weekends has a bar on a Saturday or
            # a Sunday among its last 30 bars
            weekend = any(d.weekday() >= 5 for d in days[-30:])
            in_scope = base_name(s) in TREND_BASES
            n = len(c)
            call = None
            if (in_scope or args.trend_all) and n > args.look_back:
                call = trend_call(c, args.look_back)
            rng = tomorrow_range(o, h, l, c, last_day, weekend, us)
            rows.append({
                'symbol': s, 'label': asset_label(conn, s), 'last': last_day,
                'close': float(c[-1]), 'incomplete': cutoff is None and last_day >= today,
                'behind': days_behind(last_day, weekend, today) if cutoff is None else 0,
                'weekend': weekend, 'in_scope': in_scope, 'call': call, 'range': rng,
                # the bars of the two references: look_back days back from
                # today, and look_back days back from tomorrow
                'ref_day': days[n - 1 - args.look_back] if call else None,
                'next_ref_day': days[n - args.look_back] if call else None})

        print(f"Report generated: "
              f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}")
        print(f"DAILY TRADE RECOMMENDATION - the trend call (look-back {args.look_back} days) "
              f"and tomorrow's range and levels, from the studies of "
              f"docs/volatility_and_levels_study")
        print(f"{len(rows)} of {len(symbols)} asset{'s' if len(symbols) != 1 else ''} "
              f"{'passes' if len(symbols) == 1 else 'pass'} the data checks; everything is decided "
              f"at the close of the last bar")
        print("THE TREND CALL is given for Bitcoin, Ethereum and Solana, where the study found "
              "the rule far ahead of staying invested all the time"
              + ("; --trend-all gives it for every asset, which the study does not support"
                 if args.trend_all else "")
              + ". The rule trades at the close and is long or in cash, never short.")
        print("THE LEVELS held the next day's high and low on about 80% of the days in the "
              "study's tests: they are expectations, not targets or stops.")

        if not rows:
            print("\nNo asset passes the data checks.")
        else:
            rows.sort(key=lambda r: (not r['in_scope'], base_name(r['symbol']), r['symbol']))
            width = max([len('ASSET')] + [len(r['label']) for r in rows])
            print(f"\n{'ASSET':<{width}} {'LAST BAR':<10}  {'CLOSE':>14}  {'TREND':<12} "
                  f"{'TURN LEVEL':>14}  {'RANGE':<18}  {'HIGH LEVEL':>14}  {'LOW LEVEL':>14}")
            for r in rows:
                close = r['close']
                call = r['call']
                if call:
                    cell = (f"LONG {call['since']}d" if call['long'] else f"cash {call['since']}d")
                    cell = colored(f"{cell:<12}", GREEN if call['long'] else RED, use_color,
                                   bold=call['long'])
                else:
                    cell = (colored(f"{'no call':<12}", YELLOW, use_color)
                            if not r['in_scope'] and not args.trend_all else f"{'-':<12}")
                turn = money(call['next_ref']) if call else '-'
                rng = r['range']
                if rng:
                    upper, lower = levels(close, rng['range'])
                    range_cell = f"{rng['range']:.2f}% ({rng['plain']:.2f}%)"
                    high_cell, low_cell = money(upper), money(lower) if lower else '-'
                else:
                    range_cell, high_cell, low_cell = '-', '-', '-'
                last = str(r['last']) + ('*' if r['incomplete'] else '')
                print(f"{r['label']:<{width}} {last:<10}  {money(close):>14}  {cell}  "
                      f"{turn:>14}  {range_cell:<18}  {high_cell:>14}  {low_cell:>14}")
            print("\n(TREND: the position held from tomorrow under the trend rule, and for how "
                  "many days that call has held; TURN LEVEL: the close tomorrow's call is made "
                  "against - a close above it is long, below it is in cash; RANGE: tomorrow's "
                  "range from low to high as a share of the close, the plain average of the "
                  "last 20 ranges in brackets; HIGH LEVEL / LOW LEVEL: the levels that held "
                  "about 80% of the days; * after the last bar's date: today's bar, still "
                  "incomplete, so the call can change by the close)")

            print("\nTHE RECOMMENDATIONS:")
            for r in rows:
                close = r['close']
                rng = r['range']
                note = (" (today's bar, still incomplete: the calls can change by the close)"
                        if r['incomplete'] else "")
                if r['behind']:
                    note += (f" (the last bar is {r['behind']} day{'s' if r['behind'] != 1 else ''} "
                             f"older than the newest expected: the data may not be up to date)")
                print(f"\n  {r['label']} - last close {money(close)} on {r['last']}" + note)
                call = r['call']
                if r['in_scope'] or args.trend_all:
                    supported = 'the study supports it for this asset' if r['in_scope'] \
                        else 'the study does NOT support it for this asset'
                    if not call:
                        print(f"     trend: no call, fewer bars than the look-back")
                    else:
                        turn = call['next_ref']
                        move = (turn / close - 1.0) * 100.0
                        reference = (f"the close of {r['next_ref_day']} ({args.look_back} days "
                                     f"back from tomorrow)")
                        if call['long']:
                            print(f"     trend ({supported}): "
                                  + colored("STAY LONG", GREEN, use_color, bold=True)
                                  + f" while {r['symbol']} closes above {money(turn)}, {reference}: "
                                  f"the rule leaves the market at a close {abs(move):.2f}% below "
                                  f"the last close. The call has held {call['since']} days; the last "
                                  f"close is above the close of {r['ref_day']} ({call['ref']:,.2f}).")
                        else:
                            print(f"     trend ({supported}): "
                                  + colored("STAY IN CASH", RED, use_color, bold=True)
                                  + f" until {r['symbol']} closes above {money(turn)}, {reference}: "
                                  f"the rule enters at a close {move:.2f}% above the last close. "
                                  f"The call has held {call['since']} days; the last close is "
                                  f"below the close of {r['ref_day']} ({call['ref']:,.2f}).")
                if not rng:
                    print("     tomorrow's range: not available (a missing value among the last "
                          "21 days)")
                    continue
                tomorrow = rng['tomorrow']
                marks = day_marks(tomorrow, r['last'], r['weekend'], us)
                name = WEEKDAYS[tomorrow.weekday()] + (f" ({', '.join(marks)})" if marks else '')
                upper, lower = levels(close, rng['range'])
                print(f"     tomorrow, {name}: the expected range {rng['range']:.2f}% of the close "
                      f"(the plain average of the last {RANGE_DAYS} ranges says {rng['plain']:.2f}%; "
                      f"the fitted factor {rng['factor']:.2f})")
                text = (f"     the levels for tomorrow (about 80% of the days): the high not above "
                        f"{money(upper)} ({(upper / close - 1.0) * 100:+.2f}%)")
                text += (f", the low not below {money(lower)} ({(lower / close - 1.0) * 100:+.2f}%)"
                          if lower else ", no positive level for the low")
                print(text)

        if skipped:
            print(f"\nNOT USED ({len(skipped)} asset{'s' if len(skipped) != 1 else ''}):")
            for s, reasons in sorted(skipped):
                print(f"  {asset_label(conn, s)}: " + '; '.join(reasons))
    finally:
        conn.close()


if __name__ == '__main__':
    main()
