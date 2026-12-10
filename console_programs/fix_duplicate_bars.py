#!/usr/bin/env python3
"""
fix_duplicate_bars.py - One-time repair for duplicated daily bars

A timezone bug in the download path (yfinance returns tz-aware timestamps,
which were stored as true-UTC epochs, differing from the historical local
midnight epochs) left some assets with TWO rows per day. Affected charts
show two candles per day and all bar-indexed drawings (trendlines, channels)
shift to wrong positions.

This script:
   1. makes a backup copy of the database (consistent SQLite backup),
   2. for every *_bars table keeps ONE row per calendar day:
      - prefers the row already stored at local midnight (the canonical form
        used by the app's history),
      - otherwise keeps the earliest row of the day and rewrites its
        timestamp to local midnight, so future downloads REPLACE it
        instead of adding rows again,
      - deletes the remaining duplicate rows of the day.

The bar dates are the application's on every platform: the calendar day
rendered in the system's local time (on Windows, whose calendar cannot
render the epochs before 1970, a bar's calendar day is derived from the
epoch itself).

Run it while the pystalker program is closed.

The flags follow the console programs' conventions: --db, --asset (one
asset instead of all - the console programs' one rule: the official
symbol, its display name or an unambiguous part of either), --dry-run
and --no-color (this tool prints no colors - the flag exists for
uniformity with the other console programs).

Usage:
   python console_programs/fix_duplicate_bars.py
   python console_programs/fix_duplicate_bars.py --db path/to/pystalker.db
   python console_programs/fix_duplicate_bars.py --asset DIS
   python console_programs/fix_duplicate_bars.py --dry-run   (report only, change nothing)
"""
import argparse
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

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


def display_name(conn, symbol):
    """The asset's personalized display name, None when it has none (read
    straight from the settings table - this tool is standalone)."""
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


def plan_table(conn, table):
    """Compute the (delete_rowids, rewrite) plan for one table.

    rewrite is a list of (new_timestamp, rowid).
    """
    cur = conn.cursor()
    rows = cur.execute(f'SELECT timestamp, rowid FROM "{table}" ORDER BY timestamp').fetchall()
    by_day = {}
    for ts, rowid in rows:
        local = bar_datetime(ts).date()
        by_day.setdefault(local, []).append((ts, rowid))

    delete_rowids = []
    rewrites = []
    for day, day_rows in by_day.items():
        midnight = midnight_ts(day)
        keep = None
        for ts, rowid in day_rows:
            if ts == midnight:
                keep = (ts, rowid)
                break
        if keep is None:
            ts, rowid = day_rows[0]  # earliest row of the day
            keep = (ts, rowid)
            if ts != midnight:
                rewrites.append((midnight, rowid))
        for ts, rowid in day_rows:
            if rowid != keep[1]:
                delete_rowids.append(rowid)
    return len(rows), len(by_day), delete_rowids, rewrites


def build_parser(parser):
    """This tool's flags (the console programs' conventions)."""
    parser.add_argument('--db', default=DB_DEFAULT,
                        help=f"path to the database (default: {DB_DEFAULT})")
    parser.add_argument('--asset', default=None, metavar='NAME',
                        help="clean a single asset instead of all (the "
                             "console programs' one rule: the official "
                             "symbol, its display name or an unambiguous "
                             "part of either)")
    parser.add_argument('--dry-run', action='store_true',
                        help="report what would be cleaned without changing anything")
    parser.add_argument('--no-color', action='store_true',
                        help="plain text without ANSI colors")


def run(args):
    if not Path(args.db).exists():
        print(f"Database not found: {args.db}")
        sys.exit(1)
    db_path = args.db

    # quick pre-scan: does anything need cleaning?
    conn = sqlite3.connect(db_path)
    tables = list_bars_tables(conn)
    focus_table = None
    if args.asset is not None:
        # the console programs' ONE --asset rule: ONE asset (its
        # official symbol, its display name or an unambiguous part of
        # either)
        symbol, _ = resolve_asset(list_assets(conn, tables), args.asset)
        focus_table = f'{symbol}_bars'    # sqlite_master stores names unquoted
        if focus_table not in tables:
            print(f"{symbol} has no bars table")
            conn.close()
            sys.exit(1)
        tables = [focus_table]
    needs_work = False
    for table in tables:
        _, _, delete_rowids, rewrites = plan_table(conn, table)
        if delete_rowids or rewrites:
            needs_work = True
            break
    conn.close()

    if not needs_work:
        print(f"Scanning {len(tables)} bars tables in {db_path}")
        print("\nNo duplicated or non-midnight bars found. Database is already clean.")
        return

    if not args.dry_run:
        backup_path = backup_db(db_path)
        print(f"Backup written to: {backup_path}")

    conn = sqlite3.connect(db_path)
    tables = list_bars_tables(conn)
    if focus_table is not None:
        tables = [focus_table]
    print(f"Scanning {len(tables)} bars tables in {db_path}\n")

    total_deleted = total_rewritten = 0
    for table in tables:
        rows, days, delete_rowids, rewrites = plan_table(conn, table)
        if not delete_rowids and not rewrites:
            continue
        total_deleted += len(delete_rowids)
        total_rewritten += len(rewrites)
        action = "would delete" if args.dry_run else "deleting"
        print(f"{table}: {rows} rows over {days} days -> {action} {len(delete_rowids)} duplicates, "
              f"{'would normalize' if args.dry_run else 'normalizing'} {len(rewrites)} timestamps")
        if args.dry_run:
            continue
        cur = conn.cursor()
        if delete_rowids:
            cur.executemany(f'DELETE FROM "{table}" WHERE rowid = ?', [(r,) for r in delete_rowids])
        for new_ts, rowid in rewrites:
            cur.execute(f'UPDATE "{table}" SET timestamp = ? WHERE rowid = ?', (new_ts, rowid))
        conn.commit()

    conn.close()

    if total_deleted == 0 and total_rewritten == 0:
        print("\nNo duplicated bars found. Database is already clean.")
        return

    if args.dry_run:
        print(f"\nDRY RUN: {total_deleted} duplicate rows would be deleted, "
              f"{total_rewritten} timestamps normalized. No changes made.")
    else:
        print(f"\nDone: {total_deleted} duplicate rows deleted, "
              f"{total_rewritten} timestamps normalized to local midnight.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Remove duplicated daily bars from the pystalker database")
    build_parser(parser)
    run(parser.parse_args(argv))
    return 0


if __name__ == '__main__':
    sys.exit(main())
