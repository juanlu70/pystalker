#!/usr/bin/env python3

import sys
import time
import libdb_mysql
import libstats


sts = libstats.LibStats()
db = libdb_mysql.LibDBMysql()


class ProcessPreOpens:
	# -- constructor --
	def __init__(self):
		self.debug_mode = 1

		return

	# -- function to get arguments --
	def arguments(self, args:dict, date=True) -> dict:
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
				print(args[0]+" USE: ")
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
						tokens['date_end'] += " "+args[i+2]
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
			tmp = db.select(params, "pricesopen", "statsrt")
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
			tmpsecs = time.strptime(tokens['date_end']+" 00:00:00", "%Y-%m-%d %H:%M:%S")
			secs = time.mktime(tmpsecs)
			tokens['secs_end'] = secs

		return tokens

	# -- process pdate --
	def process_pdate(self, ticker, pdate):
		result = []

		# -- get current day --
		database = db.get_database(pdate)
		params = [
			"ticker='"+ticker+"'",
			"fecha='"+pdate+"'"
		]
		day_data = db.select(params, "quotes1", database)

		# -- get last day maximum --
		last_date = time.strftime("%Y-%m-%d", time.localtime(day_data[0]['secs'] - 86400))
		database = db.get_database(day_data[0]['secs'])
		params = [
			"SELECT open",
			"ticker='"+ticker+"'",
			# "secs<"+str(day_data[0]['secs']),
			"fecha='"+last_date+"'",
			"ORDER BY `secs` LIMIT 1 OFFSET 0"
		]
		tmp = db.select(params, "quotes1", database)
		# for i in tmp:
		# 	print(i)
		# print("==============================")

		if len(tmp) > 0:
			if tmp[0]['open'] is None:
				open_val = day_data[0]['open']
			else:
				open_val = tmp[0]['open']

			result = self.day_loop(ticker, open_val, day_data)

		return result

	# -- process all day data --
	def day_loop(self, ticker, open_val, day_data):
		rows = []
		oldpct = 0.00
		open_val = sts.get_multiplier(ticker, open_val, 1)
		last_open = sts.get_multiplier(ticker, day_data[0]['open'], 1)

		# -- main loop --
		for i in range(0, len(day_data)):
			# -- assign normal variables --
			dbclose = sts.get_multiplier(ticker, day_data[i]['close'], 1)
			close = dbclose - last_open
			trend = dbclose - open_val
			tmppct = (((dbclose - open_val) * 100.00) / dbclose) * 100
			pct = int(round(tmppct, 0))
			tmppcttrend = (((dbclose - open_val) * 100.00) / dbclose) * 100
			pcttrend = int(round(tmppcttrend, 0))

			# -- assign max/min trend --
			if close != 0:
				daymax = day_data[i]['close']
				maxsecs = day_data[i]['secs']
				daymin = day_data[i]['close']
				minsecs = day_data[i]['secs']

				for n in range(i, len(day_data)):
					if day_data[n]['close'] > daymax:
						daymax = day_data[n]['close']
						maxsecs = day_data[n]['secs']
					if day_data[n]['close'] < daymin:
						daymin = day_data[n]['close']
						minsecs = day_data[n]['secs']

				maxtrend = daymax - day_data[i]['close']
				mintrend = day_data[i]['close'] - daymin

				tmp = {
					'ticker': ticker,
					'fecha': str(day_data[i]['fecha']),
					'hora': str(day_data[i]['hora']),
					'secs': sts.get_secs(str(day_data[i]['fecha'])+" "+str(day_data[i]['hora'])),
					'daysecs': sts.get_day_secs(str(day_data[i]['fecha'])+" "+str(day_data[i]['hora'])),
					'lastopen': close,
					'trend': trend,
					'maxtrend': maxtrend,
					'mintrend': mintrend,
					'pct': pct,
					'pcttrend': pcttrend
				}
				rows.append(tmp)

			time.sleep(0.0001)

			last_open = sts.get_multiplier(ticker, day_data[i]['close'], 1)

		return rows


# #########################################################################
# # MAIN

pp = ProcessPreOpens()

# -- process arguments --
args = sys.argv
argums = pp.arguments(args)
# print(argums)
db.debug_mode = argums['verbose']
new_tickers_count = 0

# -- if no ticker then exit --
if argums['ticker'] == "":
	print("No ticker!")
	print("USE: "+sys.argv[0]+" -h for help")
	sys.exit()

# -- if delete --
if argums['delete'] == 1:
	params = ["ticker='"+argums['ticker']+"'"]
	db.delete(params, "pricesopen")

# -- get dates --
database = db.get_database(argums['secs_ini'])
params = [
	"SELECT DISTINCT(fecha)",
	"ticker='"+argums['ticker']+"'",
	"secs>='"+str(argums['secs_ini'])+"'",
	"secs<='"+str(argums['secs_end'])+"'",
	"ORDER BY fecha"
]
dates = db.select(params, "quotes1", database)

# -- dates loop --
for i in dates:
	print("Adding OPENS precalculation for "+argums['ticker']+" on "+str(i['fecha'])+"...")

	result = pp.process_pdate(argums['ticker'], str(i['fecha']))

	if len(result) > 0:
		params = [
			"ticker='"+argums['ticker']+"'",
			"fecha='"+str(i['fecha'])+"'"
		]
		db.debug_mode = 2
		db.delete(params, "pricesopen", "statsrt")
		db.debug_mode = argums['verbose']

		db.row_insert(result, "pricesopen", "statsrt")
		time.sleep(1)
