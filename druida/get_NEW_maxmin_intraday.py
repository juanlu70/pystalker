#!/usr/bin/env python3

import sys
import os
import time
import logging
import libstats
import libdb_mysql


sts = libstats.LibStats()
db = libdb_mysql.LibDBMysql()


class GetMaxMin:
    # -- constructor --
    def __init__(self):
        self.debug_mode = 1

        self.last_open = 0.00
        self.last_close = 0.00
        self.last_maximum = 0.00
        self.last_minimum = 0.00
        self.last_price = 0.00
        self.last_currhigh = 0.00
        self.last_currlow = 0.00
        self.data = []
        self.maxlevels = []
        self.minlevels = []
        self.recordmax = 0.00
        self.recordmin = 0.00

        self.sum = 0
        self.sub = 0

        return

    # -- function to get arguments --
    def arguments(self, args):
        tokens = {
            'ticker': "KR-XBTUSD",
            'date': time.strftime("%Y-%m-%d", time.localtime()),
            'trading': 0,
            'log_file': "",
            'verbose': 1
        }

        for item in range(0, len(args)):
            if args[item] == "-h" or args[item] == "--help":
                print(args[0]+" USE: ")
                print("-h or --help\tThis help.")
                print("-t or --ticker\tTicker (^IBEXF by default).")
                print("-d or --date\tDate for get the predicion (today date by default).")
                print("-g or --trading\tActivate continuous update (no trading by default).")
                print("-l or --log\tLog file name (log-[ticker]-[date].log by default).")
                print("-v or --verbose\tVerbose.")
                print("-vv or --most-verbose\tMost Verbose.")
                sys.exit()
            if args[item] == "-t" or args[item] == "--ticker":
                tokens['ticker'] = args[item + 1].upper()
            if args[item] == "-d" or args[item] == "--date":
                tokens['date'] = args[item + 1]
            if args[item] == "-g" or args[item] == "--trading":
                tokens['trading'] = 1
            if args[item] == "-l" or args[item] == "--log":
                tokens['log_file'] = args[item + 1].upper()
            if args[item] == "-v" or args[item] == "--verbose":
                tokens['verbose'] = 1
            if args[item] == "-vv" or args[item] == "--most-verbose":
                tokens['verbose'] = 2

        if tokens['log_file'] == "":
            tokens['log_file'] = "log-NEW-"+tokens['ticker']+"-"+tokens['date']+".log"

        return tokens

    # -- get real ticker --
    def get_real_ticker(self, ticker):
        newticker = ticker
        alterticker = ticker

        if ticker == "^FXEURO":
            newticker = "EURUSD"
            alterticker = ticker
        if ticker == "^GSPCMF":
            newticker = "SP500"
            alterticker = ticker
        if ticker == "^COMORO":
            newticker = "XAUUSD"
            alterticker = ticker

        return newticker, alterticker

    # -- get last close --
    def get_last_close(self, argums):
        last_close = 0.00
        todaysecs = sts.get_secs(argums['date']+" 00:00:00")
        table = "quotes1"

        database = db.get_database(data=argums['date'])
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"

        params = [
            "ticker='"+argums['ticker']+"'",
            "secs<'"+str(todaysecs)+"'",
            "ORDER BY secs DESC LIMIT 1 OFFSET 0"
        ]
        tmp = db.select(params, table, database)
        if len(tmp) > 0:
            if argums['ticker'] == "^FXEURO":
                tmp[0]['close'] = sts.get_original("EURUSD", argums['ticker'], tmp[0]['close'], 1)
            last_close = sts.get_multiplier(argums['ticker'], tmp[0]['close'], 1)

        return last_close

    # -- get last maximum --
    def get_last_maximum(self, argums):
        todaysecs = sts.get_secs(argums['date']+" 00:00:00")
        yesterday = time.strftime("%Y-%m-%d", time.localtime(todaysecs - 86400))
        table = "quotes1"

        database = db.get_database(argums['date'])
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"

        params = [
            "SELECT MAX(close)",
            "ticker='"+argums['ticker']+"'",
            # "secs<'"+str(todaysecs)+"'",
            "fecha='"+yesterday+"'",
            "ORDER BY secs DESC LIMIT 1 OFFSET 0"
        ]
        tmp = db.select(params, table, database)
        if tmp[0]['MAX(close)'] is None:
            if argums['ticker'] == "^FXEURO":
                tmp = [{'MAX(close)': sts.get_original("EURUSD", argums['ticker'], tmp[0]['close'], 1)}]
            print("TMP[0][max(close)]: "+str(tmp[0]['MAX(close)']))
            last_maximum = sts.get_multiplier(argums['ticker'], tmp[0]['MAX(close)'], 1)
        else:
            last_maximum = sts.get_multiplier(argums['ticker'], tmp[0]['MAX(close)'], 1)

        return last_maximum

    # -- get last minimum --
    def get_last_minimum(self, argums):
        # last_minimum = 0.00
        todaysecs = sts.get_secs(argums['date']+" 00:00:00")
        yesterday = time.strftime("%Y-%m-%d", time.localtime(todaysecs - 86400))
        table = "quotes1"

        database = db.get_database(argums['date'])
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"

        params = [
            "SELECT MIN(close)",
            "ticker='"+argums['ticker']+"'",
            # "secs<'"+str(todaysecs)+"'",
            "fecha='"+yesterday+"'",
            "ORDER BY secs DESC LIMIT 1 OFFSET 0"
        ]
        tmp = db.select(params, table, database)
        if tmp[0]['MIN(close)'] is None:
            if argums['ticker'] == "^FXEURO":
                tmp = [{'MIN(close)': sts.get_original("EURUSD", argums['ticker'], tmp[0]['close'], 1)}]
            last_minimum = sts.get_multiplier(argums['ticker'], tmp[0]['MIN(close)'], 1)
        else:
            last_minimum = sts.get_multiplier(argums['ticker'], tmp[0]['MIN(close)'], 1)

        return last_minimum

    # -- get last open --
    def get_last_open(self, argums):
        # last_open = 0.00
        todaysecs = sts.get_secs(argums['date']+" 00:00:00")
        yesterday = time.strftime("%Y-%m-%d", time.localtime(todaysecs - 86400))
        table = "quotes1"

        database = db.get_database(argums['date'])
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"

        params = [
            "SELECT open",
            "ticker='"+argums['ticker']+"'",
            # "secs<'"+str(todaysecs)+"'",
            "fecha='"+yesterday+"'",
            "ORDER BY secs DESC LIMIT 1 OFFSET 0"
        ]
        tmp = db.select(params, table, database)
        if tmp[0]['open'] is None:
            if argums['ticker'] == "^FXEURO":
                tmp = [{'open': sts.get_original("EURUSD", argums['ticker'], tmp[0]['open'], 1)}]
            last_open = sts.get_multiplier(argums['ticker'], tmp[0]['open'], 1)
        else:
            last_open = sts.get_multiplier(argums['ticker'], tmp[0]['open'], 1)

        return last_open

    # -- get day data --
    def get_day_data(self, argums):
        data = []

        database = db.get_database(data=argums['date'])
        table = "quotes1"
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"
            table = "quoteday"

        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "ORDER BY secs"
        ]
        tmp = db.select(params, table, database)
        if len(tmp) > 0:
            data.extend(tmp)

        return data

    # -- get PRICE matches on historical for one tick --
    def get_close_matches(self, argums, data, last_close):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)

        trend = close - last_close
        # pct = (((close - last_price) * 100.00) / last_close) * 100
        tmppcttrend = (((close - last_close) * 100.00) / last_close) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #    "ticker='"+argums['ticker']+"'",
        #    "daysecs="+str(daysecs),
        #    "fecha<'"+argums['date']+"'",
        #    "trend="+str(trend)
        # ]
        # matchesprice = db.select(params, "prices", "statsrt")
        matchesprice = []
        # if len(matchesprice) > 0:
        #    line = "---> CLOSE TREND MATCHES: "+str(len(matchesprice))
        #    logging.info(line)
        #    print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchespricepct = db.select(params, "prices", "statsrt")
        if len(matchespricepct) > 0:
            line = "---> CLOSE PCTTREND MATCHES: "+str(len(matchespricepct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchesprice)
        matches.extend(matchespricepct)

        return matches

    # -- get MAXIMUM matches on historical for one tick --
    def get_maximum_matches(self, argums, data, last_maximum):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)

        trend = close - last_maximum
        # pct = (((close - last_price) * 100.00) / last_maximum) * 100
        tmppcttrend = (((close - last_maximum) * 100.00) / last_maximum) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #     "ticker='"+argums['ticker']+"'",
        #     "daysecs="+str(daysecs),
        #     "fecha<'"+argums['date']+"'",
        #     "trend="+str(trend)
        # ]
        # matchesmax = db.select(params, "pricesmax", "statsrt")
        matchesmax = []

        # if len(matchesmax) > 0:
        #     line = "---> MAXIMUM TREND MATCHES: "+str(len(matchesmax))
        #     logging.info(line)
        #     print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchesmaxpct = db.select(params, "pricesmax", "statsrt")
        if len(matchesmaxpct) > 0:
            line = "---> MAXIMUM PCTTREND MATCHES: "+str(len(matchesmaxpct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchesmax)
        matches.extend(matchesmaxpct)

        return matches

    # -- get MINIMUM matches on historical for one tick --
    def get_minimum_matches(self, argums, data, last_minimum):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)

        trend = close - last_minimum
        # pct = (((close - last_price) * 100.00) / last_minimum) * 100
        tmppcttrend = (((close - last_minimum) * 100.00) / last_minimum) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #     "ticker='"+argums['ticker']+"'",
        #     "daysecs="+str(daysecs),
        #     "fecha<'"+argums['date']+"'",
        #     "trend="+str(trend)
        # ]
        # matchesmin = db.select(params, "pricesmin", "statsrt")
        matchesmin = []
        # if len(matchesmin) > 0:
        #     line = "---> MINIMUM TREND MATCHES: "+str(len(matchesmin))
        #     logging.info(line)
        #     print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchesminpct = db.select(params, "pricesmin", "statsrt")
        if len(matchesminpct) > 0:
            line = "---> MINIMUM PCTTREND MATCHES: "+str(len(matchesminpct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchesmin)
        matches.extend(matchesminpct)

        return matches

    # -- get OPEN matches on historical for one tick --
    def get_open_matches(self, argums, data, last_open):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)

        trend = close - last_open
        # pct = (((close - last_price) * 100.00) / last_open) * 100
        tmppcttrend = (((close - last_open) * 100.00) / last_open) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #     "ticker='"+argums['ticker']+"'",
        #     "daysecs="+str(daysecs),
        #     "fecha<'"+argums['date']+"'",
        #     "trend="+str(trend)
        # ]
        # matchesopen = db.select(params, "pricesopen", "statsrt")
        matchesopen = []
        # if len(matchesopen) > 0:
        #    line = "---> OPEN TREND MATCHES: "+str(len(matchesopen))
        #    logging.info(line)
        #    print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchesopenpct = db.select(params, "pricesopen", "statsrt")
        if len(matchesopenpct) > 0:
            line = "---> OPEN PCTTREND MATCHES: "+str(len(matchesopenpct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchesopen)
        matches.extend(matchesopenpct)

        return matches

    # -- get UP matches on historical for one tick --
    def get_up_matches(self, argums, data, last_open):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)
        trend = close - last_open
        if trend > 0:
            self.sum += 1

        # pct = (((close - last_price) * 100.00) / last_open) * 100
        tmppcttrend = (((close - last_open) * 100.00) / last_open) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #     "ticker='"+argums['ticker']+"'",
        #     "daysecs="+str(daysecs),
        #     "fecha<'"+argums['date']+"'",
        #     "trend="+str(self.sum)
        # ]
        # matchesup = db.select(params, "pricesup", "statsrt")
        matchesup = []
        # if len(matchesup) > 0:
        #    line = "---> UP TREND MATCHES: "+str(len(matchesup))
        #    logging.info(line)
        #    print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchesuppct = db.select(params, "pricesup", "statsrt")
        if len(matchesuppct) > 0:
            line = "---> UP PCTTREND MATCHES: "+str(len(matchesuppct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchesup)
        matches.extend(matchesuppct)

        return matches

    # -- get DOWN matches on historical for one tick --
    def get_dn_matches(self, argums, data, last_open):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)
        trend = close - last_open
        if trend < 0:
            self.sub += 1

        # pct = (((close - last_price) * 100.00) / last_open) * 100
        tmppcttrend = (((close - last_open) * 100.00) / last_open) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #      "ticker='"+argums['ticker']+"'",
        #      "daysecs="+str(daysecs),
        #      "fecha<'"+argums['date']+"'",
        #      "trend="+str(self.sum)
        # ]
        # matchesdn = db.select(params, "pricesdown", "statsrt")
        matchesdn = []
        # if len(matchesdn) > 0:
        #    line = "---> DN TREND MATCHES: "+str(len(matchesdn))
        #    logging.info(line)
        #    print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchesdnpct = db.select(params, "pricesdown", "statsrt")
        if len(matchesdnpct) > 0:
            line = "---> DN PCTTREND MATCHES: "+str(len(matchesdnpct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchesdn)
        matches.extend(matchesdnpct)

        return matches

    # -- get MAXIMUM matches on historical for one tick --
    def get_currhigh_matches(self, argums, data, curr_high):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)

        trend = curr_high - close
        # pct = (((curr_high - close) * 100.00) / curr_high) * 100
        tmppcttrend = (((curr_high - close) * 100.00) / curr_high) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #    "ticker='"+argums['ticker']+"'",
        #     "daysecs="+str(daysecs),
        #     "fecha<'"+argums['date']+"'",
        #     "trend="+str(trend)
        # ]
        # matchescurrhigh = db.select(params, "pricescurrhigh", "statsrt")
        matchescurrhigh = []
        # if len(matchescurrhigh) > 0:
        #     line = "---> CURRHIGH TREND MATCHES: "+str(len(matchescurrhigh))
        #     logging.info(line)
        #     print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchescurrhighpct = db.select(params, "pricescurrhigh", "statsrt")
        if len(matchescurrhighpct) > 0:
            line = "---> CURRHIGH PCTTREND MATCHES: "+str(len(matchescurrhighpct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchescurrhigh)
        matches.extend(matchescurrhighpct)

        return matches

    # -- get MAXIMUM matches on historical for one tick --
    def get_currdown_matches(self, argums, data, curr_down):
        matches = []
        fecha = str(data['fecha'])
        hora = str(data['hora'])

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])

        # -- get levels --
        dbclose = sts.get_original(ticker, ticker1, data['close'], 1)
        close = sts.get_multiplier(ticker, dbclose, 1)

        trend = close - curr_down
        # pct = (((close - curr_down) * 100.00) / curr_down) * 100
        tmppcttrend = (((close - curr_down) * 100.00) / curr_down) * 100
        pcttrend = int(tmppcttrend)

        daysecs = sts.get_day_secs(fecha+" "+hora)

        # params = [
        #     "ticker='"+argums['ticker']+"'",
        #     "daysecs="+str(daysecs),
        #     "fecha<'"+argums['date']+"'",
        #     "trend="+str(trend)
        # ]
        # db.debug_mode = 2
        # matchescurrdn = db.select(params, "pricescurrdown", "statsrt")
        matchescurrdn = []
        # if len(matchescurrdn) > 0:
        #     line = "---> CURRDOWN TREND MATCHES: "+str(len(matchescurrdn))
        #     logging.info(line)
        #     print(line)

        params = [
            "ticker='"+ticker+"'",
            "daysecs="+str(daysecs),
            "fecha<'"+argums['date']+"'",
            "pcttrend="+str(pcttrend),
        ]
        matchescurrdnpct = db.select(params, "pricescurrdown", "statsrt")
        if len(matchescurrdnpct) > 0:
            line = "---> CURRDOWN PCTTREND MATCHES: "+str(len(matchescurrdnpct))
            logging.info(line)
            print(line)

        # -- group matches --
        # matches.extend(matchescurrdn)
        matches.extend(matchescurrdnpct)

        return matches

    # -- get levels from matches --
    def get_levels(self, argums, matches, data, last_price):
        # db.debug_mode = 2
        maxlevel = last_price
        minlevel = last_price

        # -- get real ticker --
        ticker, ticker1 = self.get_real_ticker(argums['ticker'])
        close = sts.get_multiplier(ticker, data['close'], 1)

        high = {'level': 0.00, 'num': 0, 'highlow': 0}
        low = {'level': 0.00, 'num': 0, 'highlow': 0}

        # -- loop for result matches --
        for item in matches:
            params = [
                "SELECT MAX(trend), MIN(trend)",
                "ticker='"+item['ticker']+"'",
                "fecha='"+str(item['fecha'])+"'",
                "daysecs>="+str(item['daysecs'])
            ]
            tmp = db.select(params, "prices", "statsrt")

            maxday = tmp[0]['MAX(trend)']
            minday = tmp[0]['MIN(trend)']

            if maxday is not None:
                diffmax = maxday - item['trend']
                maxlevel = close + diffmax
            if minday is not None:
                diffmin = item['trend'] - minday
                minlevel = close - diffmin

            if maxday is None:
                maxlevel = 0
            if minday is None:
                minlevel = 0

            # line = "---> NEW MAX.LEVEL: "+str(sts.get_multiplier(data['ticker'], maxlevel, -1))+" - NEW MIN.LEVEL: "
            # +str(sts.get_multiplier(data['ticker'], minlevel, -1))
            # logging.info(line)
            # print(line)

            # -- update DB levels --
            self.update_levels(argums, maxlevel, 1, data['secs'])
            self.update_levels(argums, minlevel, -1, data['secs'])

            time.sleep(0.0001)

        db.debug_mode = 1
        # -- sort levels --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "level>"+str(close),
            "burned=0",
            "ORDER BY num ASC, secs ASC"
        ]
        self.maxlevels = db.select(params, "levels", "statsrt")
        if len(self.maxlevels) > 0:
            high = self.maxlevels[-1]
            high['level'] = sts.get_multiplier(data['ticker'], self.maxlevels[-1]['level'], -1)

        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "level<"+str(close),
            "burned=0",
            "ORDER BY num ASC, secs ASC"
        ]
        self.minlevels = db.select(params, "levels", "statsrt")
        if len(self.minlevels) > 0:
            low = self.minlevels[-1]
            low['level'] = sts.get_multiplier(data['ticker'], self.minlevels[-1]['level'], -1)

        return high, low

    # -- function to update levels --
    def update_levels(self, argums, level, maxmin, secs):
        # -- add or update levels --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "level="+str(level)
        ]
        tmp = db.select(params, "levels", "statsrt")
        if len(tmp) == 0:
            new_level = {
                'ticker': argums['ticker'],
                'fecha': argums['date'],
                'highlow': maxmin,
                'level': str(level),
                'num': 1,
                'secs': secs,
                'burned': 0
            }
            db.insert(new_level, "levels", "statsrt")
        else:
            tmp[0]['num'] += 1
            params1 = {
                'num': tmp[0]['num'],
                'secs': secs
            }
            params2 = ["id="+str(tmp[0]['id'])]
            db.update(params1, params2, "levels", "statsrt")

        return

    # -- function for update burnt levels --
    def update_burn_levels(self, argums, data, last_price):
        # -- get levels --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "burned=0"
        ]
        levels = db.select(params, "levels", "statsrt")

        # -- check levels --
        for i in levels:
            level_burnt = 0
            level = sts.get_multiplier(data['ticker'], i['level'], -1)

            # -- price touch levels --
            if last_price <= data['close']:
                if last_price <= level <= data['close']:
                    level_burnt = 1
            if last_price > data['close']:
                if last_price >= level >= data['close']:
                    level_burnt = 1

            # -- burn levels alive with more than 1 hour ago --
            hour_ago = data['secs'] - 3600
            if i['secs'] < hour_ago:
                level_burnt = 1

            if level_burnt == 1:
                params1 = {
                    'burned': 1,
                    'num': 0
                }
                params2 = ["id="+str(i['id'])]
                del i['id']
                db.update(params1, params2, "levels", "statsrt")

        return

    # -- get pairs --
    def get_pairs(self, argums, high, low, data, last_price):
        max_price = {'all': 0.00, 'allnum': 0, 'touched': 0.00, 'maxnum': 0.00, 'num': 0}
        min_price = {'all': 0.00, 'allnum': 0, 'touched': 0.00, 'maxnum': 0.00, 'num': 0}

        # -- check past pairs --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'"
        ]
        pairs = db.select(params, "pairs", "statsrt")

        for i in pairs:
            touched = 0
            curr_max_price = sts.get_multiplier(argums['ticker'], i['max_price'], -1)
            curr_min_price = sts.get_multiplier(argums['ticker'], i['min_price'], -1)

            if data['close'] >= last_price:
                if last_price <= curr_max_price <= data['close']:
                    touched = -1
                if last_price <= curr_min_price <= data['close']:
                    touched = -1
            if data['close'] < last_price:
                if data['close'] <= curr_max_price <= last_price:
                    touched = 1
                if data['close'] <= curr_min_price <= last_price:
                    touched = 1

            if touched == -1 or touched == 1:
                if i['first_mm'] == 0:
                    params1 = {
                        'first_mm': touched,
                        'op_secs': data['secs'],
                    }
                    params2 = ["id="+str(i['id'])]
                    db.update(params1, params2, "pairs", "statsrt")
                if i['first_mm'] == -1 and touched == 1:
                    params1 = {
                        'op_finish': 1,
                        'op_secs': data['secs'] - i['op_secs']
                    }
                    params2 = ["id="+str(i['id'])]
                    db.update(params1, params2, "pairs", "statsrt")

                if i['first_mm'] == 1 and touched == -1:
                    params1 = {
                        'op_finish': 1,
                        'op_secs': data['secs'] - i['op_secs']
                    }
                    params2 = ["id="+str(i['id'])]
                    db.update(params1, params2, "pairs", "statsrt")

        # -- add new pairs --
        high_level = sts.get_multiplier(argums['ticker'], high['level'], 1)
        low_level = sts.get_multiplier(argums['ticker'], low['level'], 1)

        if high_level != 0 and low_level != 0 and high['num'] > 1 and low['num'] > 1:
            params = [
                "ticker='"+argums['ticker']+"'",
                "fecha='"+argums['date']+"'",
                "max_price="+str(high_level),
                "min_price="+str(low_level)
            ]
            tmp = db.select(params, "pairs", "statsrt")
            if len(tmp) == 0:
                secs_now = int(time.time())
                hora = time.strftime("%H:%M:%S", time.localtime(secs_now))

                newpair = {
                    'ticker': argums['ticker'],
                    'fecha': argums['date'],
                    'hora': hora,
                    'secs': secs_now,
                    'max_price': high_level,
                    'max_num': high['num'],
                    'min_price': low_level,
                    'min_num': low['num'],
                    'duration': 1,
                    'first_mm': 0,
                    'op_finish': 0,
                    'op_secs': 0,
                    'points': high['level'] - low['level']
                }
                db.insert(newpair, "pairs", "statsrt")
            else:
                # -- add duration --
                params1 = {
                    'duration': tmp[0]['duration'] + 1,
                    'max_num': high['num'],
                    'min_num': low['num']
                }
                params2 = ["id="+str(tmp[0]['id'])]
                db.update(params1, params2, "pairs", "statsrt")

        # -- get most extreme max. pairs levels untouched (all) --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "duration>1",
            "op_finish=0"
        ]
        tmp = db.select(params, "pairs", "statsrt")
        if len(tmp) > 0:
            max_price['all'] = tmp[0]['max_price']
            max_price['allnum'] = tmp[0]['max_num']

            for item in tmp:
                if item['max_price'] > max_price['all']:
                    max_price['all'] = item['max_price']
                    max_price['allnum'] = item['max_num']

            max_price['all'] = sts.get_multiplier(argums['ticker'], max_price['all'], -1)

        # -- get most extreme min. pairs levels untouched (all) --
        params = [
            "SELECT MIN(min_price)",
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "duration>1",
            "op_finish=0"
        ]
        tmp = db.select(params, "pairs", "statsrt")
        if len(tmp) > 0:
            if tmp[0]['MIN(min_price)'] is not None:
                min_price['all'] = sts.get_multiplier(argums['ticker'], tmp[0]['MIN(min_price)'], -1)

        # -- get most extreme max. pairs levels touched (touched) --
        params = [
            "SELECT MAX(max_price)",
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "duration>1",
            "op_finish=0",
            "(first_mm=1 OR first_mm=-1)"
        ]
        tmp = db.select(params, "pairs", "statsrt")

        if len(tmp) > 0:
            if tmp[0]['MAX(max_price)'] is not None:
                max_price['touched'] = sts.get_multiplier(argums['ticker'], tmp[0]['MAX(max_price)'], -1)

        # -- get most extreme min. pairs levels touched (touched) --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "duration>1",
            "op_finish=0",
            "(first_mm=1 OR first_mm=-1)"
        ]
        tmp = db.select(params, "pairs", "statsrt")
        if len(tmp) > 0:
            min_price['all'] = tmp[0]['min_price']
            min_price['allnum'] = tmp[0]['min_num']

            for item in tmp:
                if item['min_price'] < min_price['all']:
                    min_price['all'] = item['min_price']
                    min_price['allnum'] = item['min_num']

            min_price['all'] = sts.get_multiplier(argums['ticker'], min_price['all'], -1)

        # -- get most extreme max. pairs levels by max num (maxnum) --
        params = [
            "ticker='"+argums['ticker']+"'",
            "fecha='"+argums['date']+"'",
            "duration>1",
            "op_finish=0"
        ]
        pairs = db.select(params, "pairs", "statsrt")

        if pairs is None:
            return max_price, min_price

        if len(pairs) == 0:
            return max_price, min_price

        sum_num = 0
        maxprice = 0.00
        maxnum = 0
        minprice = 0.00
        minnum = 0
        for item in pairs:
            sumpairs = item['max_num'] + item['min_num']
            if sumpairs > sum_num:
                sum_num = sumpairs
                maxprice = item['max_price']
                maxnum = item['max_num']
                minprice = item['min_price']
                minnum = item['min_num']

        max_price['maxnum'] = sts.get_multiplier(argums['ticker'], maxprice, -1)
        max_price['num'] = maxnum
        min_price['maxnum'] = sts.get_multiplier(argums['ticker'], minprice, -1)
        min_price['num'] = minnum

        return [max_price, min_price]


# ###########################################################################
# #  MAIN

gmm = GetMaxMin()

# -- process arguments --
args = sys.argv
argums = gmm.arguments(args)
print(argums)
db.debug_mode = argums['verbose']
data = []

# -- start logging --
if os.path.isfile(argums['log_file']):
    os.remove(argums['log_file'])
logging.basicConfig(filename=argums['log_file'], level=logging.INFO)

# -- get last close --
gmm.last_close = gmm.get_last_close(argums)

# -- get last maximum --
gmm.last_maximum = gmm.get_last_maximum(argums)

# -- get last minimum --
gmm.last_minimum = gmm.get_last_minimum(argums)

# -- get last open --
gmm.last_open = gmm.get_last_open(argums)

# -- get day data --
gmm.data = gmm.get_day_data(argums)

if gmm.last_close == 0.00:
    gmm.last_close = sts.get_multiplier(argums['ticker'], gmm.data[0]['close'], 1)
gmm.last_price = gmm.last_close

if gmm.last_maximum == 0.00:
    gmm.last_maximum = sts.get_multiplier(argums['ticker'], gmm.data[0]['close'], 1)
if gmm.last_minimum == 0.00:
    gmm.last_minimum = sts.get_multiplier(argums['ticker'], gmm.data[0]['close'], 1)
if gmm.last_open == 0.00:
    gmm.last_open = sts.get_multiplier(argums['ticker'], gmm.data[0]['open'], 1)
if gmm.last_currhigh == 0.00:
    gmm.last_currhigh = sts.get_multiplier(argums['ticker'], gmm.data[0]['daymax'], 1)
if gmm.last_currlow == 0.00:
    gmm.last_currlow = sts.get_multiplier(argums['ticker'], gmm.data[0]['daymin'], 1)

# -- get day data --
gmm.data = gmm.get_day_data(argums)

# -- delete old levels and pairs for today --
params = [
    "ticker='"+argums['ticker']+"'",
    "fecha='"+argums['date']+"'"
]
db.delete(params, "levels", "statsrt")
db.delete(params, "pairs", "statsrt")

# -- delete histo_levels_1D_3S for today --
params = [
    "ticker='"+argums['ticker']+"'",
    "fecha='"+argums['date']+"'"
]
db.delete(params, "histo_levels_1D_3S", "statsrt")

# -- loop to get max/min and graph of past data --
closes = []
dates = []
maxlevels = []
minlevels = []
oldmaxmin = {}
allmatches = 0

if len(gmm.data) > 0:
    for i in gmm.data:
        orig_ticker = argums['ticker']
        argums['ticker'] = gmm.get_real_ticker(argums['ticker'])[0]

        matches = gmm.get_close_matches(argums, i, gmm.last_close)
        matches.extend(gmm.get_maximum_matches(argums, i, gmm.last_maximum))
        matches.extend(gmm.get_minimum_matches(argums, i, gmm.last_minimum))
        matches.extend(gmm.get_open_matches(argums, i, gmm.last_open))
        matches.extend(gmm.get_up_matches(argums, i, gmm.last_open))
        matches.extend(gmm.get_dn_matches(argums, i, gmm.last_open))
        # matches.extend(gmm.get_currhigh_matches(argums, i, gmm.last_currhigh))
        # matches.extend(gmm.get_currdown_matches(argums, i, gmm.last_currlow))

        allmatches += len(matches)

        argums['ticker'] = orig_ticker
        high, low = gmm.get_levels(argums, matches, i, gmm.last_price)
        gmm.update_burn_levels(argums, i, gmm.last_price)
        [max_price, min_price] = gmm.get_pairs(argums, high, low, i, gmm.last_price)

        # -- get record levels and show results --
        strlevelhigh = "--- "
        if high['level'] != 0.00:
            strlevelhigh = str(high['level'])

        strlevellow = " ---"
        if low['level'] != 0.00:
            strlevellow = str(low['level'])

        strlevelshl = strlevelhigh+"-"+strlevellow+" ("+str(high['num'])+"-"+str(low['num'])+")"

        strfecha = str(i['fecha'])
        if len(strfecha) == 7:
            strfecha = "0"+strfecha

        strmaxminprice = "Matchs: "+str(allmatches)+"  "
        strmaxminprice += "Ext: "+str(max_price['all'])+"-"+str(min_price['all'])+" ("+str(max_price['allnum'])+"-" + \
                          str(min_price['allnum'])+")  "
        strmaxminprice += "Tou: "+str(max_price['touched'])+"-"+str(min_price['touched'])+"  "
        strmaxminprice += "Max: "+str(max_price['maxnum'])+"-"+str(min_price['maxnum']) + \
                          " ("+str(max_price['num'])+"-" + str(min_price['num'])+") (" + \
                          str(round(max_price['maxnum'] - min_price['maxnum']))+")  "
        strmaxminprice += "Cur: "+strlevelhigh+"-"+strlevellow+" ("+str(high['num'])+"-"+str(low['num'])+") (" + \
                          str(round(high['level'] - low['level'], 2))+")"

        line = argums['ticker']+" 1D "+strfecha+" "+str(i['hora'])+"  "+str(i['close'])+"  "+strmaxminprice
        logging.info(line)
        print(line)

        # -- if new values different from current max min levels then store it --
        current_maxmin = {
            'high': max_price['maxnum'],
            'numhigh': max_price['num'],
            'low': min_price['maxnum'],
            'numlow': min_price['num']
        }
        if current_maxmin != oldmaxmin:
            if current_maxmin['numhigh'] > 1 and current_maxmin['numlow'] > 1:
                histo = {
                    'ticker': argums['ticker'],
                    'fecha': i['fecha'],
                    'hora': i['hora'],
                    'secs': sts.get_secs(strfecha+" "+str(i['hora'])),
                    'high': max_price['maxnum'],
                    'numhigh': max_price['num'],
                    'low': min_price['maxnum'],
                    'numlow': min_price['num']
                }
                db.insert(histo, "histo_levels_1D_3S", "statsrt")

        # -- get old values for next loop --
        oldmaxmin = current_maxmin
        gmm.last_price = i['close']

        time.sleep(0.0001)

# -- real time prices and graph update --
if argums['trading'] == 1:
    line = "-----------------------------------------------"
    line += "Past data processed, now entering real time...."
    line += "-----------------------------------------------"
    logging.info(line)
    print(line)

    # -- get last id --
    if len(gmm.data) > 0:
        last_id = gmm.data[-1]['id']
    else:
        database = db.get_database(argums['date'])
        table = "quotes1"
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"
            table = "quoteday"

        params = [
            "SELECT MAX(id)",
            "ticker='"+argums['ticker']+"'"
        ]
        tmp = db.select(params, table, database)
        last_id = tmp[0]['MAX(id)']

    # -- loop for trading --
    while True:
        # -- get current data --
        database = db.get_database(argums['date'])
        table = "quotes1"
        if argums['date'] == time.strftime("%Y-%m-%d", time.localtime()):
            database = "bolsa"
            table = "quoteday"

        params = [
            "ticker='"+argums['ticker']+"'",
            "id>"+str(last_id)
        ]
        last_data = db.select(params, table, database)

        # -- make analysis --
        if len(last_data) > 0:
            for i in last_data:
                orig_ticker = argums['ticker']
                argums['ticker'] = gmm.get_real_ticker(argums['ticker'])[0]

                matches = gmm.get_close_matches(argums, i, gmm.last_close)
                matches.extend(gmm.get_maximum_matches(argums, i, gmm.last_maximum))
                matches.extend(gmm.get_minimum_matches(argums, i, gmm.last_minimum))
                matches.extend(gmm.get_open_matches(argums, i, gmm.last_open))
                matches.extend(gmm.get_up_matches(argums, i, gmm.last_open))
                matches.extend(gmm.get_dn_matches(argums, i, gmm.last_open))
                # matches.extend(gmm.get_currhigh_matches(argums, i, gmm.last_currhigh))
                # matches.extend(gmm.get_currdown_matches(argums, i, gmm.last_currlow))

                allmatches += len(matches)

                argums['ticker'] = orig_ticker
                high, low = gmm.get_levels(argums, matches, i, gmm.last_price)
                gmm.update_burn_levels(argums, i, gmm.last_price)
                [max_price, min_price] = gmm.get_pairs(argums, high, low, i, gmm.last_price)

                # -- show results --
                strlevelhigh = "--- "
                if high['level'] != 0.00:
                    strlevelhigh = str(high['level'])

                strlevellow = " ---"
                if low['level'] != 0.00:
                    strlevellow = str(low['level'])

                strfecha = str(i['fecha'])
                if len(strfecha) == 7:
                    strfecha = "0"+strfecha

                strmaxminprice = "Matchs: "+str(allmatches)+"  "
                strmaxminprice += "Ext: "+str(max_price['all'])+"-"+str(min_price['all'])+" (" + \
                                  str(max_price['allnum']) + "-"+str(min_price['allnum'])+")  "
                strmaxminprice += "Tou: "+str(max_price['touched'])+"-"+str(min_price['touched'])+"  "
                strmaxminprice += "Max: "+str(max_price['maxnum'])+"-"+str(min_price['maxnum'])+" (" + \
                                  str(max_price['num'])+"-"+str(min_price['num'])+")  (" + \
                                  str(round(max_price['maxnum'] - min_price['maxnum']))+")  "
                strmaxminprice += "Cur: "+strlevelhigh+"-"+strlevellow+" ("+str(high['num'])+"-"+str(low['num']) + \
                                  ") ("+str(round(high['level'] - low['level'], 2))+")"

                line = argums['ticker']+" 1D "+strfecha+" "+str(i['hora'])+"  "+str(i['close'])+"  "+strmaxminprice
                logging.info(line)
                print(line)

                # -- if new values different from current max min levels then store it --
                current_maxmin = {
                    'high': max_price['maxnum'],
                    'numhigh': max_price['num'],
                    'low': min_price['maxnum'],
                    'numlow': min_price['num']
                }
                if current_maxmin != oldmaxmin:
                    if current_maxmin['numhigh'] > 1 and current_maxmin['numlow'] > 1:
                        histo = {
                            'ticker': argums['ticker'],
                            'fecha': i['fecha'],
                            'hora': i['hora'],
                            'secs': sts.get_secs(strfecha+" "+str(i['hora'])),
                            'high': max_price['maxnum'],
                            'numhigh': max_price['num'],
                            'low': min_price['maxnum'],
                            'numlow': min_price['num']
                        }
                        db.insert(histo, "histo_levels_1D_3S", "statsrt")

                # -- get old values for next loop --
                oldmaxmin = current_maxmin
                gmm.last_price = i['close']

                time.sleep(0.0001)
            last_id = last_data[-1]['id']

        time.sleep(1)
