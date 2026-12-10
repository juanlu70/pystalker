#!/usr/bin/env python3
"""
fix_garbage_bars.py - Remove garbage daily bars from all assets

Scans every asset's bars table for rows that cannot be real prices and
deletes them:

   1. non-numeric / non-positive prices (open, high, low or close NULL,
      NaN, infinite or <= 0),
   2. structurally broken candles (high < low, high below the body,
      low above the body),
   3. isolated extreme spikes: a bar priced more than --factor (default 50)
      times the median of its neighbours (or less than 1/factor of it) - a
      single absurd candle in an otherwise normal series (e.g. a 3,375,000
      high on a $10 asset), unlike a genuine rally or crash whose
      neighbouring candles climb or fall gradually.

Every removed bar is printed (date + values + reason). The database is
backed up first (a consistent SQLite snapshot, "<db>.bak-<timestamp>"),
and --dry-run reports without changing anything. The removed days come
back clean on the next "update" if the data provider serves them
properly now.

The printed dates are the application's on every platform: the calendar
day rendered in the system's local time (on Windows, whose calendar cannot
render the epochs before 1970, a bar's calendar day is derived from the
epoch itself).

Run it while the pystalker program is closed.

The flags follow the console programs' conventions: --db, --asset (ONE
rule in every console program: the official symbol, its personalized
display name, or an unambiguous part of either - an exact match wins),
--factor, --dry-run and --no-color (this tool prints no colors - the flag
exists for uniformity with the other console programs).

Usage:
   python console_programs/fix_garbage_bars.py
   python console_programs/fix_garbage_bars.py --dry-run
   python console_programs/fix_garbage_bars.py --asset AGPU
   python console_programs/fix_garbage_bars.py --factor 100
   python console_programs/fix_garbage_bars.py --db /path/to/pystalker.db
"""
import argparse
import math
import sqlite3
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

DB_DEFAULT = str(Path.home() / '.pystalker' / 'pystalker.db')
NEIGHBORS = 5        # bars on each side used to judge an isolated spike
MIN_NEIGHBORS = 3    # fewer than this: not enough context, skip the check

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


def resolve_asset(assets, text):
    """The asset behind an --asset value: THE ONE RULE of the console
    programs - its official symbol, its personalized display name, or an
    unambiguous part of either, all case-insensitive; an EXACT symbol or
    display name wins over the parts. Exits with a clean message when
    nothing matches or several do (the candidates are listed). assets:
    (symbol, display name) pairs, the symbol standing in when an asset has
    no display name."""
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


def backup_db(db_path):
    """Consistent snapshot backup of the database (SQLite backup API)."""
    backup_path = f"{db_path}.bak-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(backup_path)
    src.backup(dst)
    dst.close()
    src.close()
    return backup_path


def list_bars_tables(conn):
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%_bars'")
    return sorted(r[0] for r in cur.fetchall())


def display_name(conn, symbol):
    """The personalized display name of a symbol, None when it has none
    (read straight from the settings table - this program is standalone)."""
    try:
        row = conn.execute(
            f'SELECT value FROM "{symbol}_settings" WHERE key = ?',
            ('display_name',)).fetchone()
        return row[0] if row and row[0] else None
    except sqlite3.OperationalError:
        return None


def list_assets(conn, tables):
    """(symbol, display name) per asset this program can reach: every asset
    of the symbols table, plus any asset whose bars table still exists
    though it left the symbols table (its data is there). The symbol stands
    in when an asset has no display name."""
    try:
        symbols = [r[0] for r in conn.execute(
            'SELECT symbol FROM symbols ORDER BY symbol').fetchall()]
    except sqlite3.OperationalError:
        symbols = []
    known = dict.fromkeys(symbols + [t[:-len('_bars')] for t in tables])
    return [(s, display_name(conn, s) or s) for s in known]


def parse_value(value):
    """The price as a float, or None when it is not a usable number."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return v


def garbage_rows(rows, factor):
    """The garbage rows of one asset: [(rowid, timestamp, reason)].

    rows: [(rowid, timestamp, open, high, low, close)] ordered by time.
    """
    closes = [parse_value(r[5]) for r in rows]
    flagged = []          # (index, reason) - collected first, resolved below
    for i, (rowid, ts, o_raw, h_raw, l_raw, c_raw) in enumerate(rows):
        o, h, l, c = (parse_value(v) for v in (o_raw, h_raw, l_raw, c_raw))
        if o is None or h is None or l is None or c is None:
            flagged.append((i, 'non-numeric price'))
            continue
        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            flagged.append((i, 'non-positive price'))
            continue
        body_hi, body_lo = max(o, c), min(o, c)
        # a generous relative tolerance: providers store high/low with less
        # precision than open/close on old history (violations up to ~1% are
        # normal there) - only outright impossible bars are broken candles
        eps = max(1e-9, body_hi * 0.05)
        if h < l or h < body_hi - eps or l > body_lo + eps:
            flagged.append((i, f'broken candle (open {o:g} high {h:g} '
                                f'low {l:g} close {c:g})'))
            continue

    reasons = dict(flagged)
    for i in range(len(rows)):
        if i in reasons:
            continue
        neighbours = [closes[j] for j in range(max(0, i - NEIGHBORS),
                                                min(len(rows), i + NEIGHBORS + 1))
                        if j != i and j not in reasons]
        if len(neighbours) < MIN_NEIGHBORS:
            continue
        median = statistics.median(neighbours)
        if median <= 0:
            continue
        o, h, l, c = (parse_value(v) for v in rows[i][2:6])
        if max(o, h, l, c) > median * factor:
            reasons[i] = (f'isolated spike (bar up to {max(o, h, l, c):g} '
                          f'vs neighbours ~{median:g})')
        elif min(o, h, l, c) < median / factor:
            reasons[i] = (f'isolated dip (bar down to {min(o, h, l, c):g} '
                          f'vs neighbours ~{median:g})')

    return [(rows[i][0], rows[i][1], reasons[i])
            for i in sorted(reasons)]


def build_parser(parser):
    """This tool's flags (the console programs' conventions)."""
    parser.add_argument('--db', default=DB_DEFAULT,
                        help=f"path to the database (default: {DB_DEFAULT})")
    parser.add_argument('--asset', default=None,
                        help="clean a single asset instead of all - its official "
                             "symbol, its personalized display name, or an "
                             "unambiguous part of either (an exact match wins)")
    parser.add_argument('--factor', type=float, default=50.0,
                        help="an isolated bar counts as garbage when it is this many times "
                             "its neighbours' median price (default: 50)")
    parser.add_argument('--dry-run', action='store_true',
                        help="report what would be cleaned without changing anything")
    parser.add_argument('--no-color', action='store_true',
                        help="plain text without ANSI colors")


def run(args):
    if not Path(args.db).exists():
        print(f"Database not found: {args.db}")
        sys.exit(1)
    db_path = args.db

    conn = sqlite3.connect(db_path)
    tables = list_bars_tables(conn)
    if args.asset is not None:
        # the console programs' ONE --asset rule: ONE asset (its official
        # symbol, its display name or an unambiguous part of either)
        symbol, _ = resolve_asset(list_assets(conn, tables), args.asset)
        table = f'{symbol}_bars'          # sqlite_master stores names unquoted
        if table not in tables:
            print(f"{symbol} has no bars table")
            conn.close()
            sys.exit(1)
        tables = [table]

    # scan first, report everything, then delete
    found = []      # (table, [(rowid, ts, reason)])
    for table in tables:
        rows = conn.execute(
            f'SELECT rowid, timestamp, open, high, low, close FROM "{table}" '
            f'ORDER BY timestamp').fetchall()
        if not rows:
            continue
        garbage = garbage_rows(rows, args.factor)
        if garbage:
            found.append((table, garbage))

    print(f"Scanned {len(tables)} bars table(s) in {db_path}")
    if not found:
        print("\nNo garbage bars found. Database is already clean.")
        conn.close()
        return

    print(f"\nGarbage bars ({sum(len(g) for _, g in found)} in "
          f"{len(found)} of {len(tables)} asset(s)):\n")

    def show(value):
        try:
            return f"{float(value):g}"
        except (TypeError, ValueError):
            return str(value) if value is not None else "NULL"

    for table, garbage in found:
        symbol = table[:-len('_bars')].strip('"')
        print(f"{symbol}: {len(garbage)} bar(s)")
        for rowid, ts, reason in garbage:
            row = conn.execute(
                f'SELECT open, high, low, close FROM "{table}" WHERE rowid = ?',
                (rowid,)).fetchone()
            date = bar_datetime(ts).strftime('%Y-%m-%d')
            print(f"  {date}  open {show(row[0])}  high {show(row[1])}  "
                  f"low {show(row[2])}  close {show(row[3])}   ({reason})")
    print()

    if args.dry_run:
        print("Dry run: nothing changed.")
        conn.close()
        return

    backup_path = backup_db(db_path)
    print(f"Backup written to: {backup_path}\n")

    removed = 0
    for table, garbage in found:
        for rowid, _, _ in garbage:
            conn.execute(f'DELETE FROM "{table}" WHERE rowid = ?', (rowid,))
            removed += 1
    conn.commit()
    print(f"Removed {removed} garbage bar(s). The days come back clean on the "
          f"next update if the provider serves them properly now.")
    conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Remove garbage daily bars (non-numeric/non-positive prices, "
                    "broken candles, isolated extreme spikes) from the pystalker database")
    build_parser(parser)
    run(parser.parse_args(argv))
    return 0


if __name__ == '__main__':
    sys.exit(main())
