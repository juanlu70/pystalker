#!/usr/bin/env python3

import sys
import time
import libdb_mysql
import libstats


sts = libstats.LibStats()
db = libdb_mysql.LibDBMysql()


class ProcessPreCurrHigh:
    # -- constructor --
    def __init__(self):
        self.debug_mode = 0
        self.sum = 0

        return

    # -- function to get arguments --
    def arguments(self, args: list) -> dict:
        tokens = {
            'ticker': "KR-XBTUSD",
            'date_ini': "",
            'secs_ini':  0,
            'date_end': "",
            'secs_end': 0,
            'delete': 0,
            'verbose': 1
        }

        for pos, key in enumerate(args):
            if key == "-h" or key == "--help":
                print(args[pos]+" USE: ")
                print("-h o --help\tThis help.")
                print("-t o --ticker\tTicker.")
                print("-i o --initial\tInitial date (time optional).")
                print("-e o --end\tEnd date (time optional). Same as initial date if empty.")
                print("-f\tSame as -e for legacy reasons")
                print("-d o --delete\tDelete all data before run.")
                print("-v o --verbose\tVerbose.")
                print("-vv o --most-verbose\tMost Verbose.")
                sys.exit()
            if key == "-t" or key == "--ticker":
                tokens['ticker'] = args[pos + 1].upper()
            if key == "-i" or key == "--initial":
                tokens['date_ini'] = args[pos + 1]
                if pos+2 < len(args):
                    if args[pos + 2].find(":") >= 0:
                        tokens['date_ini'] += " "+args[pos+2]
            if key == "-e" or key == "--end":
                tokens['date_end'] = args[pos + 1]
                if pos+2 < len(args):
                    if args[pos + 2].find(":") >= 0:
                        tokens['date_end'] += " "+args[pos+2]
            if key == "-f":
                tokens['date_end'] = args[pos + 1]
                if pos+2 < len(args):
                    if args[pos + 2].find(":") >= 0:
                        tokens['date_end'] += " "+args[pos+2]
            if key == "-d" or key == "--delete":
                tokens['delete'] = 1
            if key == "-v" or key == "--verbose":
                tokens['verbose'] = 1
            if key == "-vv" or key == "--most-verbose":
                tokens['verbose'] = 2

        # -- get dates if not provided --
        if tokens['date_ini'] == "":
            params = [
                "SELECT MAX(fecha)",
                "ticker='"+tokens['ticker']+"'"
            ]
            tmp = db.select(params, "pricescurrhigh", "statsrt")
            tmpsecs = time.strptime(str(tmp[0]['MAX(fecha)'])+" 00:00:00", "%Y-%m-%d %H:%M:%S")
            secs = time.mktime(tmpsecs)
            secs += 86400
            tokens['date_ini'] = time.strftime("%Y-%m-%d", time.localtime(secs))
            tokens['secs_ini'] = secs
        else:
            tmpsecs = time.strptime(tokens['date_ini']+" 00:00:00", "%Y-%m-%d %H:%M:%S")
            secs = time.mktime(tmpsecs)
            tokens['secs_ini'] = secs

        if tokens['date_end'] == "":
            secsnow = int(time.time()) - 86400
            tokens['date_end'] = time.strftime("%Y-%m-%d", time.localtime(secsnow))
            tokens['secs_end'] = secsnow
        else:
            tmpsecs = time.strptime(tokens['date_end'] + " 00:00:00", "%Y-%m-%d %H:%M:%S")
            secs = time.mktime(tmpsecs)
            tokens['secs_end'] = secs

        return tokens

    # -- process pdate --
    def process_pdate(self, ticker: str, pdate: str) -> list:
        result = []

        # -- get current day --
        database = db.get_database(pdate)
        params = [
            "ticker='"+ticker+"'",
            "fecha='"+pdate+"'",
            "ORDER BY fecha"
        ]
        day_data = db.select(params, "quotes1", database)

        # -- get last day last price --
        database = db.get_database(day_data[0]['secs'])
        params = [
            "ticker='"+ticker+"'",
            "secs<"+str(day_data[0]['secs']),
            "ORDER BY `secs` DESC LIMIT 1 OFFSET 0"
        ]
        tmp = db.select(params, "quotes1", database)
        if len(tmp) == 0:
            last_val = day_data[0]['close']
        else:
            last_val = tmp[0]['close']

        result = self.day_loop(ticker, last_val, day_data)

        return result

    # -- process all day data --
    def day_loop(self, ticker: str, last_val: float, day_data: dict) -> list:
        # -- define variables --
        rows = []
        self.sum = 0
        last_price = sts.get_multiplier(ticker, day_data[0]['close'], 1)
        daymax = sts.get_multiplier(ticker, day_data[0]['daymax'], 1)

        # -- main loop --
        for item in range(0, len(day_data)):
            # -- assign normal variables --
            dbclose = sts.get_multiplier(ticker, day_data[item]['close'], 1)
            close = daymax - dbclose
            tmppct = (((daymax - last_val) * 100.00) / dbclose) * 100
            pct = int(round(tmppct, 0))
            tmppcttrend = (((daymax - dbclose) * 100.00) / dbclose) * 100
            pcttrend = int(round(tmppcttrend, 0))

            # -- assign max/min trend --
            if close != 0:
                daymax = day_data[item]['close']
                maxsecs = day_data[item]['secs']
                daymin = day_data[item]['close']
                minsecs = day_data[item]['secs']

                for n in range(item, len(day_data)):
                    if day_data[n]['close'] > daymax:
                        daymax = day_data[n]['close']
                        maxsecs = day_data[n]['secs']
                    if day_data[n]['close'] < daymin:
                        daymin = day_data[n]['close']
                        minsecs = day_data[n]['secs']

                maxtrend = daymax - day_data[item]['close']
                mintrend = day_data[item]['close'] - daymin

                tmp = {
                    'ticker': ticker,
                    'fecha': str(day_data[item]['fecha']),
                    'hora': str(day_data[item]['hora']),
                    'secs': sts.get_secs(str(day_data[item]['fecha'])+" "+str(day_data[item]['hora'])),
                    'daysecs': sts.get_day_secs(str(day_data[item]['fecha'])+" "+str(day_data[item]['hora'])),
                    'lastmax': close,
                    'trend': self.sum,
                    'maxtrend': maxtrend,
                    'mintrend': mintrend,
                    'pct': pct,
                    'pcttrend': pcttrend
                }
                rows.append(tmp)

            time.sleep(0.0001)

            last_price = sts.get_multiplier(ticker, day_data[item]['close'], 1)
            daymax = sts.get_multiplier(ticker, day_data[item]['daymax'], 1)

        return rows


# #########################################################################
# # MAIN
pp = ProcessPreCurrHigh()

# -- process arguments --
args = sys.argv
argums = pp.arguments(args)
print(argums)
db.debug_mode = argums['verbose']

# -- if no ticker then exit --
if argums['ticker'] == "":
    print("No ticker!")
    print("USE: "+sys.argv[0]+" -h for help")
    sys.exit()

# -- if delete --
if argums['delete'] == 1:
    params = ["ticker='"+argums['ticker']+"'"]
    db.delete(params, "pricescurrhigh")

# -- get data --
database = db.get_database(argums['secs_ini'])
print("Retrieving dates affected...")
params = [
    "SELECT DISTINCT(fecha)",
    "ticker='"+argums['ticker']+"'",
    "secs>='"+str(argums['secs_ini'])+"'",
    "secs<='"+str(argums['secs_end'])+"'",
    "ORDER BY fecha"
]
dates = db.select(params, "quotes1", database)

# -- dates loop --
for day in dates:
    print("Adding PRICECURRHIGH for "+argums['ticker']+" on "+str(day['fecha'])+"...")
    result = pp.process_pdate(argums['ticker'], str(day['fecha']))

    print("Deleting old day "+str(day['fecha'])+"...")
    params = [
        "ticker='"+argums['ticker']+"'",
        "fecha='"+str(day['fecha'])+"'"
    ]
    db.delete(params, "pricescurrhigh", "statsrt")

    print("Inserting new data for "+str(day['fecha'])+"...")
    db.row_insert(result, "pricescurrhigh", "statsrt")
    time.sleep(1)
