version = "1.5.4.55"
# First time for each user you need to use the below url with apikey and authorize manually in the browser
# https://kite.trade/connect/login?api_key=your_api_key

# Todo:
#TODO Expiry strike strategy - option buy nifty @ 20 , sensex @ 50 , target 50% @3x 30% @ 4x 20% 5x. 
#TODO Check API subscription expiry date of RajPaid app at https://developers.kite.trade/apps and ensure its extended before expiry 16-Oct-2026
#TODO Reentry\restructure  orders after squareoff or when premium goes down
# Need to check and update or cancel existing order before placing squareoff order

#TODO 1800 qty limit for orders to be checked before placing orders. If qty>1800 then place multiple orders of 1800 qty each.
# steep decay zone (last 30 days)
# 
# If dow (day of week) is 5,1,2 and MTM is below -1% then no order to be placed that day and wait for next day
# carry_till_expiry_price ? Do we really need this setting? What is the tradeoff?
# Autoupdate latest version from github using wget and rawurl of this script from github 

# 1.4.8 Used sell_quantity as total quantity to calculate profit target amount so that full profit booking is not done 
# 1.4.9 initial qty feature to be put apart from base qty
# 1.5.0 Adjust orders on expiry procedure added
# 1.5.1 fixed book_profit_eod to pickup -ve quantities to squareoff first. excluded kite_users in the variable print loop as it prints passwords
# 1.5.2 fixed issue with expiry date which falls on holidays; Shutdown VM on exchange holidays
# 1.5.3 Futures trading implementation in progress                  <<<<<<<<>>>>>>>>>
# 1.5.3.1 Adjust orders multiplier factor based on risk profile H/M/L; user specific initial lot size implemented
# 1.5.3.2 Immediate market opening orders 
# 1.5.4 Restricted Level 1 market orders only for risk profile H and M 
# 1.5.4.9w Added Bull Call Spread strategy to be triggered on Monday only
# 1.5.4.27w Implemented premarket orders
# 1.5.4.31w Autoupdate feature implemented in autoupdate.py script
# 1.5.4.38w Profit and loss booking function changes

#TODO Bear Call Spread implementation 
#TODO ----- GAMMA BLASTTTTTTTTTTTTTTTTT ----------------
# The core logic behind the indicator involves identifying unusually large candles within this time frame. 
# It compares the size of the current candle to the average size of the previous five candles. 
# If the current candle is at least twice as large and shows clear direction (bullish or bearish), the script flags it as a potential gamma blast. 

# Script to be scheduled at 9:07 AM IST
#TODO Can run premarket advance and decline check to find the market sentiment
# Breadth Ratio (Advance / Decline)
# 2.0 = strong bullish
# 1.0 = balanced
# < 0.5 = bearish breadth
# Track breadth ratio every 3 mins and print  

import pyotp
import time
import datetime
import os
import sys
import json
import configparser
import pandas as pd
import requests
from kiteconnect import KiteConnect , KiteTicker
import concurrent.futures
from collections import deque


# ---- For API Based login -----------------
LOGINURL = "https://kite.zerodha.com/api/login"
TWOFAURL = "https://kite.zerodha.com/api/twofa"

# Persistat file For Algo Position Management 
ALGO_TRADINGSYMBOLS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "log", "algo_tradingsymbols.json")


# For Logging and send messages to Telegram
def iLog(strMsg,sendTeleMsg=False,publishToChannel=False):
    print(f"{datetime.datetime.now()}|{strMsg}",flush=True)
    if sendTeleMsg :
        try:
            requests.get("https://api.telegram.org/"+strBotToken+"/sendMessage?chat_id="+strChatID+"&text="+strMsg)
        except:
            iLog("Telegram message failed."+strMsg)

    if publishToChannel and channel_id:
        try:
            # strLogText = f"[{ORDER_TAG}]{strLogText}"
            requests.get("https://api.telegram.org/"+strBotToken+"/sendMessage?chat_id="+channel_id+"&text="+strMsg)
        except:
            iLog("Telegram channel publish failed."+strMsg)

def login_zerodha(user_id, password, totp, api_key, secret, tokpath):

    
    try:
        session = requests.Session()
        session_post = session.post(LOGINURL, data={
            "user_id": user_id, "password": password}).json()
        # iLog(f"{session_post=}")
        if (
            session_post and
            isinstance(session_post, dict) and
            session_post['data'].get('request_id', False)
        ):
            request_id = session_post["data"]["request_id"]
            # iLog(f"{request_id=}")
        else:
            raise ValueError("Request id not found")
        
    except ValueError as ve:
        iLog(f"ValueError: {ve}")
        # sys.exit(1)  # Exit with a non-zero status code to indicate an error
        return None
    except requests.RequestException as re:
        iLog(f"RequestException: {re}")
        # sys.exit(1)
        return None  # Return None to indicate failure in login
    except Exception as e:
        # Handle other unexpected exceptions
        iLog(f"An unexpected error occurred: {e}")
        # sys.exit(1)
        return None  # Return None to indicate failure in login

    try:
        # Generate a TOTP token
        totp = pyotp.TOTP(totp)
        twofa = totp.now()

        # Prepare the data for the 2FA request
        data = {
            "user_id": user_id,
            "request_id": request_id,
            "twofa_value": twofa
        }

        # Perform the 2FA request
        response = session.post(TWOFAURL, data=data)
        response.raise_for_status()  # Raise an exception for HTTP errors

        # Get the request token from the redirect URL
        # First time for each user you need to use the below url with apikey and authorize manually in the browser
        # https://kite.trade/connect/login?api_key=your_api_key
        session_get = session.get(f"https://kite.trade/connect/login?api_key={api_key}")
        session_get.raise_for_status()  # Raise an exception for HTTP errors

        split_url = session_get.url.split("request_token=")
        if len(split_url) >= 2:
            request_token = split_url[1].split("&")[0]
            # iLog(f"{request_token=}")
        else:
            raise ValueError("Request token not found in the URL. Check if the user needs to be authorized manually in the browser using the URL: https://kite.trade/connect/login?api_key=your_api_key")

    except requests.RequestException as re:
        # Handle network-related errors, including HTTP errors
        iLog(f"RequestException: {re}")
        sys.exit(1)
    # except pyotp.utils.OtpError as otp_error:
    #     # Handle TOTP generation errors
    #     iLog(f"TOTP Generation Error: {otp_error}")
    #     sys.exit(1)
    except ValueError as value_error:
        # Handle the case where the request token is not found
        iLog(f"ValueError: {value_error}")
        # sys.exit(1)
        return None
    except Exception as e:
        # Handle other unexpected exceptions
        iLog(f"An unexpected error occurred: {e}")
        # sys.exit(1)
        return None

    try:
        kite = KiteConnect(api_key=api_key)
        data = kite.generate_session(request_token, api_secret=secret)
        # iLog(f"{data=}")
        if (
            data and
            isinstance(data, dict) and
            data.get('access_token', False)
        ):
            # iLog(f"{data['access_token']}")
            # with open(tokpath, 'w') as tok:
            #     tok.write(data['access_token'])
            return kite
        else:
            raise ValueError(f"Unable to generate session: {str(data)}")
    except Exception as e:
        # Handle any unexpected exceptions
        iLog(f"when generating session: {e}")
        # sys.exit(1)
        return None  # Return None to indicate failure in generating session
# -- For API Based Login -----------------



########################################################
#        Declare Functions
########################################################

def get_pivot_points(instrument_token):
    ''' Returns Pivot points dictionary for a given instrument token using previous day values
    '''
    # from_date = datetime.date.today()-datetime.timedelta(days=5)
    # to_date = datetime.date.today()-datetime.timedelta(days=1)
    try:
        # Return last row of the dataframe as dictionary
        # kite_temp = kite_users[0]["kite_object"]

        # Historical data can be fetched using KiteExt only if needed
        # dict_ohlc =  pd.DataFrame(kite_temp.historical_data(instrument_token,from_date,to_date,'day')).iloc[-1].to_dict()
        # dict_ohlc =  pd.DataFrame(kite.historical_data(instrument_token,from_date,to_date,'day')).iloc[-1].to_dict()

        dict_ohlc =  kite.quote(instrument_token)[instrument_token]['ohlc']

        # Calculate Pivot Points and update the dictionary
        last_high = dict_ohlc["high"]
        last_low = dict_ohlc["low"]
        last_close = dict_ohlc["close"]

        range = last_high - last_low
        dict_ohlc["pp"] = pp = round((last_high + last_low + last_close)/3)
        dict_ohlc["r1"] = r1 = round((2 * pp) - last_low)
        dict_ohlc["r2"] = r2 = round(pp + range)
        dict_ohlc["r3"] = r3 = round(pp + 2 * range)
        dict_ohlc["r4"] = r4 = r3 + (r3 - r2)   # ???? For r4 Check if we need to divide / 2 and then round
        dict_ohlc["s1"] = s1 = round((2 * pp) - last_high)
        dict_ohlc["s2"] = s2 = round(pp - (r1 - s1))
        dict_ohlc["s3"] = s3 = round(pp - 2 * (last_high - last_low))

        iLog(f"get_pivot_points(): Pivot Points for {instrument_token} :  {s3}(s3) {s2}(s2) {s1}(s1) {pp}(pp) {r1}(r1) {r2}(r2) {r3}(r3) {r4}(r4)")
        
        dict_ohlc["instrument_token"] = instrument_token

        return dict_ohlc

    except Exception as ex:
        iLog(f"get_pivot_points(): Unable to fetch pivot points for token {instrument_token}. Error : {ex}")
        return {}


def get_options_NSE(risk_profile):
    '''
    Returns the call and put option as dict objects (dict_nifty_ce, dict_nifty_pe) 
    '''
    # global dict_nifty_ce, dict_nifty_pe

    
    iLog(f"get_options_NSE():")

    # Get ltp for the list of filtered CE/PE strikes 
    # print("lst_nifty_opt:\n{lst_nifty_opt}")
    
    dict_nifty_opt_ltp = kite.ltp(lst_nifty_opt)

    # Convert the option ltp dict to dataframe for filtering option
    df_nifty_opt = pd.DataFrame.from_dict(dict_nifty_opt_ltp,orient='index')

    df_nifty_opt['type']= df_nifty_opt.index.str[-2:]               # Create type column
    df_nifty_opt['tradingsymbol'] = df_nifty_opt.index.str[4:]      # Create tradingsymbol column

    # print("df_nifty_opt:=\n{df_nifty_opt}")

    nifty_strike_selection_cap,_,_,_,_,_= get_nifty_ltp_values(risk_profile)
    # Map selection cap values for clarity
    ce_cap_price = float(nifty_strike_selection_cap[0])
    # ce_cap_qty = int(nifty_strike_selection_cap[1])
    pe_cap_price = float(nifty_strike_selection_cap[2])
    # pe_cap_qty = int(nifty_strike_selection_cap[3])

    iLog(f"get_options_NSE(): risk_profile={risk_profile}, nifty_strike_selection_cap={nifty_strike_selection_cap}")

    # Check if we can use Dask to parallelize the operations
    # If no instrument token passed then get default options for both CE and PE
    # Get the CE/PE instrument data(instrument_token,last_price,type,symbol) where last_price is maximum but less than equal to option max price limit (e.g <=200)
    df_nifty_opt_ce = df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price==df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price<=ce_cap_price)].last_price.max())]
    df_nifty_opt_pe = df_nifty_opt[(df_nifty_opt.type=='PE') & (df_nifty_opt.last_price==df_nifty_opt[(df_nifty_opt.type=='PE') & (df_nifty_opt.last_price<=pe_cap_price)].last_price.max())]

    if  df_nifty_opt_ce.empty:
        iLog(f"get_options_NSE(): No CE option found for the given risk profile {risk_profile} and strike selection cap {ce_cap_price}")
        df_nifty_opt_ce = df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price==df_nifty_opt[(df_nifty_opt.type=='CE')].last_price.min())]
    
    if  df_nifty_opt_pe.empty:
        iLog(f"get_options_NSE(): No PE option found for the given risk profile {risk_profile} and strike selection cap {pe_cap_price}")
        df_nifty_opt_pe = df_nifty_opt[(df_nifty_opt.type=='PE') & (df_nifty_opt.last_price==df_nifty_opt[(df_nifty_opt.type=='PE')].last_price.min())]
    


    ce_record = df_nifty_opt_ce.iloc[0]
    pe_record = df_nifty_opt_pe.iloc[0]

    iLog(f"get_options_NSE(): Call selected is : {ce_record['tradingsymbol']}, last_price = {ce_record['last_price']}")
    iLog(f"get_options_NSE(): Put  selected is : {pe_record['tradingsymbol']}, last_price = {pe_record['last_price']}")

    ce_token = str(ce_record.name)
    pe_token = str(pe_record.name)
    ltp_map = kite.ltp([ce_token, pe_token])

    dict_nifty_ce = {
        "instrument_token": ce_token, # ce_record['instrument_token']
        "last_price": float(ltp_map[ce_token]['last_price']),
        "tradingsymbol": ce_record['tradingsymbol'],
        "type": "CE",
        "exchange": "NFO",
    }

    dict_nifty_pe = {
        "instrument_token": pe_token, # pe_record['instrument_token']
        "last_price": float(ltp_map[pe_token]['last_price']),
        "tradingsymbol": pe_record['tradingsymbol'],
        "type": "PE",
        "exchange": "NFO",
    }

    return dict_nifty_ce, dict_nifty_pe


def get_options_BSE(risk_profile):
    '''
    Returns the call and put option as dict objects (dict_sensex_ce, dict_sensex_pe) 
    '''
    # global dict_sensex_ce, dict_sensex_pe

    
    iLog(f"get_options_BSE():")

  
    dict_sensex_opt_ltp = kite.ltp(lst_sensex_opt)

    # Convert the option ltp dict to dataframe for filtering option
    df_sensex_opt = pd.DataFrame.from_dict(dict_sensex_opt_ltp,orient='index')

    df_sensex_opt['type']= df_sensex_opt.index.str[-2:]               # Create type column
    df_sensex_opt['tradingsymbol'] = df_sensex_opt.index.str[4:]      # Create tradingsymbol column

    # print("df_sensex_opt:=\n{df_sensex_opt}")

    sensex_ce_max_price_limit,sensex_pe_max_price_limit,_,_,_,_,_= get_sensex_ltp_values(risk_profile)

    iLog(f"get_options_BSE(): risk_profile={risk_profile}, sensex_ce_max_price_limit={sensex_ce_max_price_limit}, sensex_pe_max_price_limit={sensex_pe_max_price_limit}")


    # Check if we can use Dask to parallelize the operations
    # Get the CE/PE instrument data(instrument_token,last_price,type,symbol) where last_price is maximum but less than equal to option max price limit (e.g <=200)
    df_sensex_opt_ce = df_sensex_opt[(df_sensex_opt.type=='CE') & (df_sensex_opt.last_price==df_sensex_opt[(df_sensex_opt.type=='CE') & (df_sensex_opt.last_price<=float(sensex_ce_max_price_limit[0]))].last_price.max())]
    df_sensex_opt_pe = df_sensex_opt[(df_sensex_opt.type=='PE') & (df_sensex_opt.last_price==df_sensex_opt[(df_sensex_opt.type=='PE') & (df_sensex_opt.last_price<=float(sensex_pe_max_price_limit[0]))].last_price.max())]

    ce_record = df_sensex_opt_ce.iloc[0]
    pe_record = df_sensex_opt_pe.iloc[0]

    iLog(f"get_options_BSE(): Call selected is : {ce_record['tradingsymbol']}, last_price = {ce_record['last_price']}")
    iLog(f"get_options_BSE(): Put  selected is : {pe_record['tradingsymbol']}, last_price = {pe_record['last_price']}")

    ce_token = str(ce_record.name)
    pe_token = str(pe_record.name)
    ltp_map = kite.ltp([ce_token, pe_token])

    dict_sensex_ce = {
        "instrument_token": ce_token,
        "last_price": float(ltp_map[ce_token]['last_price']),
        "tradingsymbol": ce_record['tradingsymbol'],
        "type": "CE",
        "exchange": "BFO",
    }

    dict_sensex_pe = {
        "instrument_token": pe_token,
        "last_price": float(ltp_map[pe_token]['last_price']),
        "tradingsymbol": pe_record['tradingsymbol'],
        "type": "PE",
        "exchange": "BFO",
    }

    return dict_sensex_ce, dict_sensex_pe


def place_option_orders(kiteuser,flgMeanReversion=False,flgPlaceSelectedOptionOrder=False):
    ''' Place call orders and targets based on pivots/levels if no order exists
    flgMeanReversion is set to True in case of loss in existing position and need to average out.
    flgPlaceSelectedOptionOrder is set to True in case of orders for existing instrument needs to be placed and get_Options() is already run for that instrument.
    '''

    iLog(f"[{kiteuser['userid_masked']}]| place_call_orders(): Orders will be placed based on the option_sell_type={option_sell_type}")

        
    # Get open orders
    df_orders = pd.DataFrame(kiteuser["kite_object"].orders())
    
    
    if df_orders.empty:
        # This can be BUY orders, so check in the else part if no sell orders place 
        # Place immediate Strangle order, both CE and PE Pivot orders if order is empty 
        # Price is ltp-5 so that its executed as market order
        # ======================
        # Place CE and PEmarket order and also pivot levels orders
        # ======================
        iLog(f"[{kiteuser['userid_masked']}]| place_call_orders(): No existing orders found")
        if option_sell_type=='CE' or option_sell_type=='BOTH': 
            # 1. Place Market order
            # place_order(kiteuser,dict_nifty_ce["tradingsymbol"], nifty_opt_base_lot * nifty_opt_per_lot_qty, float(dict_nifty_ce["last_price"] - 5 ))
            # Market order not required. Start the ord_sizing_lvls_reg from 0 instead

            # 2. Place orders based on pivot levels
            place_option_orders_CEPE(kiteuser,flgMeanReversion,dict_nifty_ce)
        
        if option_sell_type=='PE' or option_sell_type=='BOTH':
            # 1. Place Market order
            # place_order(kiteuser,dict_nifty_pe["tradingsymbol"], nifty_opt_base_lot * nifty_opt_per_lot_qty, float(dict_nifty_pe["last_price"] - 5 ))
            # Market order not required. Start the ord_sizing_lvls_reg from 0 instead

            # 2. Place orders based on pivot levels
            place_option_orders_CEPE(kiteuser,flgMeanReversion,dict_nifty_pe)

    else:
        if flgPlaceSelectedOptionOrder:
            tradingsymbol = dict_nifty_opt_selected["tradingsymbol"]
            if sum((df_orders.status=='OPEN') & (df_orders.transaction_type=='SELL') & (df_orders.tradingsymbol==tradingsymbol)) > 0:
                iLog(f"[{kiteuser['userid_masked']}]| place_call_orders(): Existing order found for the selected option {tradingsymbol}, NO order will be placed.")
                return

            else: 
                # Place orders for selected option
                place_option_orders_CEPE(kiteuser,flgMeanReversion,dict_nifty_opt_selected) 
        else:
            # Check existing orders for CE as well as PE and place orders accordingly
            # There can be BUY orders as well
            # Place CE orders if no existing orders are there
            if option_sell_type=='CE' or option_sell_type=='BOTH': 
                tradingsymbol = dict_nifty_ce["tradingsymbol"]
                if sum((df_orders.status=='OPEN') & (df_orders.transaction_type=='SELL') & (df_orders.tradingsymbol==tradingsymbol)) > 0:
                    iLog(f"[{kiteuser['userid_masked']}]| Open CE Orders found for {tradingsymbol}. No CE orders will be placed.")
                    # iLog(df_orders)
                else:
                    # Place Call orders
                    place_option_orders_CEPE(kiteuser,flgMeanReversion,dict_nifty_ce)


            if option_sell_type=='PE' or option_sell_type=='BOTH': 
                # Place PE orders if no existing orders are there
                tradingsymbol = dict_nifty_pe["tradingsymbol"]
                if sum((df_orders.status=='OPEN') & (df_orders.transaction_type=='SELL') & (df_orders.tradingsymbol==tradingsymbol)) > 0:
                    iLog(f"[{kiteuser['userid_masked']}]| Open PE Orders found for {tradingsymbol}. No PE orders will be placed.")
                else:
                    # Place Put orders
                    place_option_orders_CEPE(kiteuser,flgMeanReversion,dict_nifty_pe)


def place_option_orders_CEPE(kiteuser,flgMeanReversion,dict_opt):
    '''
    Called from place_option_orders(). All arguments are mandatory.
    This procedure is used for putting regular or mean reversion (position sizing) orders based on pivot levels 
    '''
    # iLog(f"[{kiteuser['userid_masked']}]| place_option_orders_CEPE(): flgMeanReversion = {flgMeanReversion} dict_opt = {dict_opt}")
    iLog(f"[{kiteuser['userid_masked']}]| place_option_orders_CEPE():")    

    last_price = dict_opt["last_price"]
    tradingsymbol = dict_opt["tradingsymbol"]
    qty = kiteuser['nifty_opt_base_lot'] * nifty_opt_per_lot_qty


    # level 0 = immediate resistance level, level 1 = Next resistance level and so on  
    if flgMeanReversion :
        #Put orders for mean reversion for existing positions while addding new positions 
        # rng = (dict_nifty_ce["r2"] - dict_nifty_ce["r1"])/2
        if dict_opt["s2"] <= last_price < dict_opt["s1"] :
            # S/R to Level Mapping: s1=0, pp=1, r1=2, r2=3, r3=4, r4=5
            # place_order(kiteuser,tradingsymbol,qty,float(dict_opt["s1"]))
            
            if 1 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[1],float(dict_opt["pp"]))
            if 2 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[2],float(dict_opt["r1"]))
            if 3 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[3],float(dict_opt["r2"]))
            if 4 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[4],float(dict_opt["r3"]))
            if 5 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[5],float(dict_opt["r4"]))

        elif dict_opt["s1"] <= last_price < dict_opt["pp"] :
            # S/R to Level Mapping: pp=0, r1=1, r2=2, r3=3, r4=4
            # place_order(kiteuser,tradingsymbol,qty,float(dict_opt["pp"]))
            if 1 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[1],float(dict_opt["r1"]))
            if 2 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[2],float(dict_opt["r2"]))
            if 3 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[3],float(dict_opt["r3"]))
            if 4 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[4],float(dict_opt["r4"]))
            if 5 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[5],float(dict_opt["r4"]) + ( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )

        elif dict_opt["pp"] <= last_price < dict_opt["r1"] :
            # S/R to Level Mapping: r1=0, r2=1, r3=2, r4=3
            # place_order(kiteuser,tradingsymbol,qty,float(dict_opt["r1"]))
            if 1 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[1],float(dict_opt["r2"]))
            if 2 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[2],float(dict_opt["r3"]))
            if 3 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[3],float(dict_opt["r4"]))
            if 4 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[4],float(dict_opt["r4"]) + ( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )
            if 5 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[5],float(dict_opt["r4"]) + 2*( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )

        elif dict_opt["r1"] <= last_price < dict_opt["r2"] :
            # S/R to Level Mapping: r2=0, r3=1, r4=2
            # place_order(kiteuser,tradingsymbol,qty,float(dict_opt["r2"]))
            if 1 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[1],float(dict_opt["r3"]))
            if 2 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[2],float(dict_opt["r4"]))
            if 3 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[3],float(dict_opt["r4"]) + ( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )
            if 4 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[4],float(dict_opt["r4"]) + 2*( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )
            if 5 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[5],float(dict_opt["r4"]) + 3*( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )

        elif dict_opt["r2"] <= last_price < dict_opt["r3"] :
            # S/R to Level Mapping: r3=0, r4=1
            # place_order(kiteuser,tradingsymbol,qty,float(dict_opt["r3"]))
            if 1 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[1],float(dict_opt["r4"]))
            if 2 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[2],float(dict_opt["r4"]) + ( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )
            if 3 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[3],float(dict_opt["r4"]) + 2*( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )
            if 4 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[4],float(dict_opt["r4"]) + 3*( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )
            if 5 in lst_ord_lvl_mr: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_mr[5],float(dict_opt["r4"]) + 4*( float(dict_opt["r4"]) - float(dict_opt["r3"]) ) )

        else:
            iLog(f"[{kiteuser['userid_masked']}]| place_option_orders_CEPE(): flgMeanReversion=True, Unable to find pivots and place order for {tradingsymbol}")

    else:
        # Regular orders for fresh positions or new position for next strike for mean reversion
        if dict_opt["s3"] <= last_price < dict_opt["s2"] : 
            if 0 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[0],float(dict_opt["s2"]))
            if 1 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[1],float(dict_opt["s1"]))
            if 2 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[2],float(dict_opt["pp"]))
            if 3 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[3],float(dict_opt["r1"]))
            if 4 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[4],float(dict_opt["r2"]))
            if 5 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[5],float(dict_opt["r3"]))
        
        if dict_opt["s2"] <= last_price < dict_opt["s1"] :
            if 0 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[0],float(dict_opt["s1"]))
            if 1 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[1],float(dict_opt["pp"]))
            if 2 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[2],float(dict_opt["r1"]))
            if 3 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[3],float(dict_opt["r2"]))
            if 4 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[4],float(dict_opt["r3"]))
            if 5 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[5],float(dict_opt["r4"]))

        elif dict_opt["s1"] <= last_price < dict_opt["pp"] :
            if 0 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[0],float(dict_opt["pp"]))
            if 1 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[1],float(dict_opt["r1"]))
            if 2 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[2],float(dict_opt["r2"]))
            if 3 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[3],float(dict_opt["r3"]))
            if 4 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[4],float(dict_opt["r4"]))

        elif dict_opt["pp"] <= last_price < dict_opt["r1"] :
            if 0 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[0],float(dict_opt["r1"]))
            if 1 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[1],float(dict_opt["r2"]))
            if 2 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[2],float(dict_opt["r3"]))
            if 3 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[3],float(dict_opt["r4"]))

        elif dict_opt["r1"] <= last_price < dict_opt["r2"] :
            if 0 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[0],float(dict_opt["r2"]))
            if 1 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[1],float(dict_opt["r3"]))
            if 2 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[2],float(dict_opt["r4"]))

        elif dict_opt["r2"] <= last_price < dict_opt["r3"] :
            if 0 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[0],float(dict_opt["r3"]))
            if 1 in lst_ord_lvl_reg: place_order(kiteuser,tradingsymbol,qty*lst_qty_multiplier_reg[1],float(dict_opt["r4"]))

        else:
            iLog(f"[{kiteuser['userid_masked']}]| place_option_orders_CEPE(): flgMeanReversion=False, Unable to find pivots and place order for {tradingsymbol}")


def get_nifty_ltp_values(risk_profile):
    if risk_profile == 'H':
        nifty_strike_selection_cap = nifty_risk_H_strike_selection_cap
        nifty_ltp1_lst = nifty_risk_H_ltp1_lst
        nifty_ltp2_lst = nifty_risk_H_ltp2_lst
        nifty_ltp3_lst = nifty_risk_H_ltp3_lst
        nifty_ltp4_lst = nifty_risk_H_ltp4_lst
        nifty_ltp5_lst = nifty_risk_H_ltp5_lst
    elif risk_profile == 'M':
        nifty_strike_selection_cap = nifty_risk_M_strike_selection_cap
        nifty_ltp1_lst = nifty_risk_M_ltp1_lst
        nifty_ltp2_lst = nifty_risk_M_ltp2_lst
        nifty_ltp3_lst = nifty_risk_M_ltp3_lst
        nifty_ltp4_lst = nifty_risk_M_ltp4_lst
        nifty_ltp5_lst = nifty_risk_M_ltp5_lst
    else:
        if risk_profile != 'L':
            iLog(f"get_nifty_ltp_values(): Invalid risk_profile {risk_profile}. Setting to Low")
        
        nifty_strike_selection_cap = nifty_risk_L_strike_selection_cap
        nifty_ltp1_lst = nifty_risk_L_ltp1_lst
        nifty_ltp2_lst = nifty_risk_L_ltp2_lst
        nifty_ltp3_lst = nifty_risk_L_ltp3_lst
        nifty_ltp4_lst = nifty_risk_L_ltp4_lst
        nifty_ltp5_lst = nifty_risk_L_ltp5_lst

    return nifty_strike_selection_cap, nifty_ltp1_lst, nifty_ltp2_lst, nifty_ltp3_lst, nifty_ltp4_lst, nifty_ltp5_lst    


def place_NSE_option_orders_fixed(kiteuser,ce_pe_both='BOTH'):
    '''
    This is Strategy1. Dependency on get_options_NSE() to get the dict_nifty_ce and dict_nifty_pe; get_options need optimisations
    Place fixed orders for CE/PE 
    '''

    strMsgPrefix = f"[{kiteuser['userid_masked']}]| place_NSE_option_orders_fixed(): "

    iLog(strMsgPrefix)
    
    
    base_qty = int(kiteuser['nifty_opt_base_lot']) * nifty_opt_per_lot_qty
    # initial_qty = int(kiteuser['nifty_opt_initial_lot']) * nifty_opt_per_lot_qty

    risk_profile = kiteuser['risk_profile']
    
    iLog(strMsgPrefix + f"risk_profile={risk_profile}, base_qty={base_qty}") 

    nifty_strike_selection_cap, nifty_ltp1_lst, nifty_ltp2_lst, nifty_ltp3_lst, nifty_ltp4_lst, nifty_ltp5_lst = get_nifty_ltp_values(risk_profile)   
    # Map selection cap values for clarity within this function
    ce_cap_price = float(nifty_strike_selection_cap[0])
    ce_cap_qty = int(nifty_strike_selection_cap[1]) * int(kiteuser['nifty_opt_initial_lot']) * nifty_opt_per_lot_qty
    pe_cap_price = float(nifty_strike_selection_cap[2])
    pe_cap_qty = int(nifty_strike_selection_cap[3]) * int(kiteuser['nifty_opt_initial_lot']) * nifty_opt_per_lot_qty

    iLog(strMsgPrefix + f"ce_cap_price={ce_cap_price}, ce_cap_qty={ce_cap_qty}, pe_cap_price={pe_cap_price}, pe_cap_qty={pe_cap_qty}")

    # Get nifty options for the risk profile
    dict_nifty_ce, dict_nifty_pe = get_options_NSE(risk_profile) 

    df_pos = get_positions(kiteuser,'NFO')


    # Check if there are long Calls and long puts (For Margin purposes)
    long_calls_count = df_pos[(df_pos['tradingsymbol'].str.startswith("NIFTY")) & (df_pos['tradingsymbol'].str.endswith("CE")) & (df_pos['quantity'] > 0)].shape[0] 
     
    long_puts_count = df_pos[(df_pos['tradingsymbol'].str.startswith("NIFTY")) & (df_pos['tradingsymbol'].str.endswith("PE")) & (df_pos['quantity'] > 0)].shape[0]  

    
    # Filter call options: tradingsymbol starts with 'NIFTY' and ends with 'CE'
    call_options_count = df_pos[df_pos['tradingsymbol'].str.startswith("NIFTY") & df_pos['tradingsymbol'].str.endswith("CE")].shape[0]

    # Filter put options: tradingsymbol starts with 'NIFTY' and ends with 'PE'
    put_options_count = df_pos[df_pos['tradingsymbol'].str.startswith("NIFTY") & df_pos['tradingsymbol'].str.endswith("PE")].shape[0]

    iLog(strMsgPrefix + f"Existing Call options count={call_options_count}, Put options count={put_options_count}, Long Calls count={long_calls_count}, Long Puts count={long_puts_count}")

    # If Existing positions found, place orders for existing positions which are for the currently selected CE/PE only
    if call_options_count+put_options_count > 0:
        df_pos = df_pos[df_pos.tradingsymbol.str.endswith(('CE','PE'), na=False) & (df_pos['quantity'].abs() > 0)]

        # For Existing CE positions
        if dict_nifty_ce["tradingsymbol"] in df_pos.tradingsymbol.values:
            if float(dict_nifty_ce["last_price"]) <= ce_cap_price : # 15.0:
                place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp1_lst[1]), float(nifty_ltp1_lst[0]))   # 30
                # Place order only if qty > 0
                if int(nifty_ltp2_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
                if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90
            
            elif float(dict_nifty_ce["last_price"]) > ce_cap_price and float(dict_nifty_ce["last_price"]) <= float(nifty_ltp1_lst[0]):  # 30
                if int(nifty_ltp2_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
                if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90
                if int(nifty_ltp4_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp4_lst[1]), float(nifty_ltp4_lst[0]))   # 120

            elif float(dict_nifty_ce["last_price"]) > float(nifty_ltp1_lst[0]) and float(dict_nifty_ce["last_price"]) <= float(nifty_ltp2_lst[0]):  # 60
                if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90
                if int(nifty_ltp4_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp4_lst[1]), float(nifty_ltp4_lst[0]))   # 90
                if int(nifty_ltp5_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp5_lst[1]), float(nifty_ltp5_lst[0]))   # 90
        
        # For New CE positions
        else:
            if curr_expiry_date == datetime.date.today():
                # On expiry day, place market order for CE if risk profile is not Low. For Low risk profile, no market order and start placing orders from level 1 (30% qty at 30% target) instead of level 0 (30% qty at 30% target) to avoid order getting executed at higher price due to volatility on expiry day
                if risk_profile != 'L': 
                    if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                        place_order(kiteuser, dict_nifty_ce["tradingsymbol"], ce_cap_qty, 0.0)  # nifty_opt_per_lot_qty * int(nifty_strike_selection_cap[1])  # round(dict_nifty_ce["last_price"] - 5.0,1)
            else:
                if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                    place_order(kiteuser, dict_nifty_ce["tradingsymbol"], ce_cap_qty, 0.0)  # CE Market Order
                
            
            if int(nifty_ltp1_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp1_lst[1]), float(nifty_ltp1_lst[0]))   # 30
            if int(nifty_ltp2_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
            if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90

        
        # For Existing PE positions
        if dict_nifty_pe["tradingsymbol"] in df_pos.tradingsymbol.values:
            if float(dict_nifty_pe["last_price"]) <= pe_cap_price :
                if int(nifty_ltp1_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp1_lst[1]), float(nifty_ltp1_lst[0]))   # 30
                if int(nifty_ltp2_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
                if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90
            
            elif float(dict_nifty_pe["last_price"]) > pe_cap_price and float(dict_nifty_pe["last_price"]) <= float(nifty_ltp1_lst[0]):  # 30
                if int(nifty_ltp2_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
                if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90
                if int(nifty_ltp4_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp4_lst[1]), float(nifty_ltp4_lst[0]))   # 120
                
            elif float(dict_nifty_pe["last_price"]) > float(nifty_ltp1_lst[0]) and float(dict_nifty_pe["last_price"]) <= float(nifty_ltp2_lst[0]):  # 60
                if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90
                if int(nifty_ltp4_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp4_lst[1]), float(nifty_ltp4_lst[0]))   # 120
                if int(nifty_ltp5_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp5_lst[1]), float(nifty_ltp5_lst[0]))   # 150
        
        # For New PE positions
        else:
            if curr_expiry_date == datetime.date.today():
                if risk_profile != 'L': 
                    if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                        place_order(kiteuser, dict_nifty_pe["tradingsymbol"], pe_cap_qty, 0.0)  # round(dict_nifty_pe["last_price"] - 5.0,1)
            else:
                if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                    place_order(kiteuser, dict_nifty_pe["tradingsymbol"], pe_cap_qty, 0.0)

            if int(nifty_ltp1_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp1_lst[1]), float(nifty_ltp1_lst[0]))   # 30
            if int(nifty_ltp2_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
            if int(nifty_ltp3_lst[1])>0 : place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90


        # orders for existing options 
        for opt in df_pos.itertuples():
            if opt.tradingsymbol==dict_nifty_ce["tradingsymbol"] or opt.tradingsymbol==dict_nifty_pe["tradingsymbol"]:
                continue  # Already placed above
            else:
                # Placing orders for other existing options which are not the current CE/PE selected
                iLog(strMsgPrefix + f"Placing orders for existing option {opt.tradingsymbol} with last_price={opt.last_price}")
                # Determine if option is CE or PE to select correct indices
                if "CE" in opt.tradingsymbol:
                    price_idx, qty_idx = 0, 1
                elif "PE" in opt.tradingsymbol:
                    price_idx, qty_idx = 2, 3
                else:
                    price_idx, qty_idx = 0, 1
                
                # Get last price of the option
                if float(opt.last_price ) <= float(nifty_ltp1_lst[price_idx]):
                    if int(nifty_ltp2_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp2_lst[qty_idx]), float(nifty_ltp2_lst[price_idx]))   # 60
                    if int(nifty_ltp3_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp3_lst[qty_idx]), float(nifty_ltp3_lst[price_idx]))   # 90
                    if int(nifty_ltp4_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp4_lst[qty_idx]), float(nifty_ltp4_lst[price_idx]))   # 120
                
                elif float(opt.last_price ) > float(nifty_ltp1_lst[price_idx]) and float(opt.last_price ) <= float(nifty_ltp2_lst[price_idx]):
                    if int(nifty_ltp3_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp3_lst[qty_idx]), float(nifty_ltp3_lst[price_idx]))   # 90
                    if int(nifty_ltp4_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp4_lst[qty_idx]), float(nifty_ltp4_lst[price_idx]))   # 120
                    if int(nifty_ltp5_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp5_lst[qty_idx]), float(nifty_ltp5_lst[price_idx]))   # 150   

                elif float(opt.last_price ) > float(nifty_ltp2_lst[price_idx]) and float(opt.last_price ) <= float(nifty_ltp3_lst[price_idx]):
                    if int(nifty_ltp4_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp4_lst[qty_idx]), float(nifty_ltp4_lst[price_idx]))   # 120
                    if int(nifty_ltp5_lst[qty_idx])>0 : place_order(kiteuser, opt.tradingsymbol, base_qty * int(nifty_ltp5_lst[qty_idx]), float(nifty_ltp5_lst[price_idx]))   # 150

    # If no existing positions found, place new orders for the currently selected CE/PE only
    else:    
        #CE/PE order 0
        if curr_expiry_date == datetime.date.today():
            if risk_profile != 'L':
                if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                    place_order(kiteuser, dict_nifty_ce["tradingsymbol"], ce_cap_qty, 0.0)  # round(dict_nifty_ce["last_price"] - 5.0,1)
                if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                    place_order(kiteuser, dict_nifty_pe["tradingsymbol"], pe_cap_qty, 0.0)  # round(dict_nifty_pe["last_price"] - 5.0,1)
        else:
            if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                place_order(kiteuser, dict_nifty_ce["tradingsymbol"], ce_cap_qty, 0.0) # CE Market Order
            if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                place_order(kiteuser, dict_nifty_pe["tradingsymbol"], pe_cap_qty, 0.0)  # PE Market Order
       

        # CE Order 1,2,3
        min_price = dict_nifty_ce['last_price'] + 15.0 # This is to avoid placing orders at lower price in case of ce price is already higher than the cap price due to volatility on expiry day
        if float(nifty_ltp1_lst[0]) > min_price:  
            place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp1_lst[1]), float(nifty_ltp1_lst[0]))   # 30
        if float(nifty_ltp2_lst[0]) > min_price:
            place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp2_lst[1]), float(nifty_ltp2_lst[0]))   # 60
        if float(nifty_ltp3_lst[0]) > min_price:
            place_order(kiteuser, dict_nifty_ce["tradingsymbol"], base_qty * int(nifty_ltp3_lst[1]), float(nifty_ltp3_lst[0]))   # 90

        # PE Order 1,2,3
        min_price = dict_nifty_pe['last_price'] + 15.0 # This is to avoid placing orders at lower price in case of pe price is already higher than the cap price due to volatility on expiry day
        if float(nifty_ltp1_lst[2]) > min_price: 
            place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp1_lst[3]), float(nifty_ltp1_lst[2]))   # 10
        if float(nifty_ltp2_lst[2]) > min_price:
            place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp2_lst[3]), float(nifty_ltp2_lst[2]))   # 20
        if float(nifty_ltp3_lst[2]) > min_price:
            place_order(kiteuser, dict_nifty_pe["tradingsymbol"], base_qty * int(nifty_ltp3_lst[3]), float(nifty_ltp3_lst[2]))   # 30


def get_sensex_ltp_values(risk_profile):
    if risk_profile == 'H':
        sensex_ce_max_price_limit = sensex_ce_max_price_limit_risk_H
        sensex_pe_max_price_limit = sensex_pe_max_price_limit_risk_H
        sensex_ltp1_lst = sensex_risk_H_ltp1_lst
        sensex_ltp2_lst = sensex_risk_H_ltp2_lst
        sensex_ltp3_lst = sensex_risk_H_ltp3_lst
        sensex_ltp4_lst = sensex_risk_H_ltp4_lst
        sensex_ltp5_lst = sensex_risk_H_ltp5_lst
    elif risk_profile == 'M':
        sensex_ce_max_price_limit = sensex_ce_max_price_limit_risk_M
        sensex_pe_max_price_limit = sensex_pe_max_price_limit_risk_M
        sensex_ltp1_lst = sensex_risk_M_ltp1_lst
        sensex_ltp2_lst = sensex_risk_M_ltp2_lst
        sensex_ltp3_lst = sensex_risk_M_ltp3_lst
        sensex_ltp4_lst = sensex_risk_M_ltp4_lst
        sensex_ltp5_lst = sensex_risk_M_ltp5_lst
    else:
        if risk_profile != 'L':
            iLog(f"get_sensex_ltp_values(): Invalid risk_profile {risk_profile}. Setting to Low")
        
        sensex_ce_max_price_limit = sensex_ce_max_price_limit_risk_L
        sensex_pe_max_price_limit = sensex_pe_max_price_limit_risk_L
        sensex_ltp1_lst = sensex_risk_L_ltp1_lst
        sensex_ltp2_lst = sensex_risk_L_ltp2_lst
        sensex_ltp3_lst = sensex_risk_L_ltp3_lst
        sensex_ltp4_lst = sensex_risk_L_ltp4_lst
        sensex_ltp5_lst = sensex_risk_L_ltp5_lst

    return sensex_ce_max_price_limit, sensex_pe_max_price_limit, sensex_ltp1_lst, sensex_ltp2_lst, sensex_ltp3_lst, sensex_ltp4_lst, sensex_ltp5_lst


def place_BSE_option_orders_fixed(kiteuser,ce_pe_both='BOTH'):
    '''
    Dependency on get_options_BSE() to get the dict_sensex_ce and dict_sensex_pe; get_options need optimisations
    Place fixed orders for CE/PE 
    '''

    strMsgPrefix = f"[{kiteuser['userid_masked']}]| place_BSE_option_orders_fixed(): "

    iLog(strMsgPrefix)

    base_qty = int(kiteuser['sensex_opt_base_lot']) * sensex_opt_per_lot_qty
    initial_qty = int(kiteuser['sensex_opt_initial_lot']) * sensex_opt_per_lot_qty

    risk_profile = kiteuser['risk_profile']
    
    iLog(strMsgPrefix + f"risk_profile={risk_profile}, sensex_opt_base_lot={kiteuser['sensex_opt_base_lot']}, base_qty={base_qty}, initial_qty={initial_qty}")

    sensex_ce_max_price_limit, sensex_pe_max_price_limit, sensex_ltp1_lst, sensex_ltp2_lst, sensex_ltp3_lst, sensex_ltp4_lst, sensex_ltp5_lst = get_sensex_ltp_values(risk_profile) 

    # Get sensex options for the risk profile
    dict_sensex_ce, dict_sensex_pe = get_options_BSE(risk_profile)       

    df_pos = get_positions(kiteuser,'BFO')

    # Filter call options: tradingsymbol starts with 'SENSEX' and ends with 'CE'
    call_options_count = df_pos[df_pos['tradingsymbol'].str.startswith("SENSEX") & df_pos['tradingsymbol'].str.endswith("CE")].shape[0]

    # Filter put options: tradingsymbol starts with 'SENSEX' and ends with 'PE'
    put_options_count = df_pos[df_pos['tradingsymbol'].str.startswith("SENSEX") & df_pos['tradingsymbol'].str.endswith("PE")].shape[0]


    # For existing positions
    if call_options_count+put_options_count > 0:
        # Existing positions found, place orders for existing positions
        iLog(strMsgPrefix + f"Existing Call options count={call_options_count}, Put options count={put_options_count}")

        # df_pos =  df_pos[df_pos.tradingsymbol.str.endswith(('CE','PE'),na=False)]

        df_pos = df_pos[df_pos.tradingsymbol.str.endswith(('CE','PE'), na=False) & (df_pos['quantity'].abs() > 0)]

        if dict_sensex_ce["tradingsymbol"] in df_pos.tradingsymbol.values:
            if float(dict_sensex_ce["last_price"]) <= float(sensex_ce_max_price_limit[0]) :    #30.0
                place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp1_lst[1]), float(sensex_ltp1_lst[0]), exchange='BFO')    # 50.0,1
                if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')    # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')    # 150.0,2
            
            elif float(dict_sensex_ce["last_price"]) > float(sensex_ce_max_price_limit[0]) and float(dict_sensex_ce["last_price"]) <= float(sensex_ltp1_lst[0]):    # 50.0,1
                if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1
                if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]), exchange='BFO')   # 200.0,1

            elif float(dict_sensex_ce["last_price"]) > float(sensex_ltp1_lst[0]) and float(dict_sensex_ce["last_price"]) <= float(sensex_ltp2_lst[0]):    # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1
                if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]), exchange='BFO')   # 200.0,1
                if int(sensex_ltp5_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp5_lst[1]), float(sensex_ltp5_lst[0]), exchange='BFO')   # 250.0,1
        else:
                # if curr_expiry_date_BFO != datetime.date.today(): place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty, float(sensex_ltp1_lst[0]), exchange='BFO')   # 50.0,1
                if curr_expiry_date_BFO == datetime.date.today():
                    if risk_profile != 'L': 
                        if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                            place_order(kiteuser, dict_sensex_ce["tradingsymbol"], initial_qty, 0.0,exchange='BFO')
                else:
                    if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                        place_order(kiteuser, dict_sensex_ce["tradingsymbol"], initial_qty, 0.0,exchange='BFO')

                if int(sensex_ltp1_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp1_lst[1]), float(sensex_ltp1_lst[0]), exchange='BFO')
                if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1

        if dict_sensex_pe["tradingsymbol"] in df_pos.tradingsymbol.values:
            if float(dict_sensex_pe["last_price"]) <= float(sensex_pe_max_price_limit[0]) :   # 30.0
                if int(sensex_ltp1_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp1_lst[1]), float(sensex_ltp1_lst[0]), exchange='BFO')   # 50.0,1
                if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1
            
            elif float(dict_sensex_pe["last_price"]) > float(sensex_pe_max_price_limit[0]) and float(dict_sensex_pe["last_price"]) <= float(sensex_ltp1_lst[0]):   # 50.0,1
                if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1
                if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]), exchange='BFO')   # 200.0,1
                
            elif float(dict_sensex_pe["last_price"]) > float(sensex_ltp1_lst[0]) and float(dict_sensex_pe["last_price"]) <= float(sensex_ltp2_lst[0]):  # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]),exchange='BFO')    # 150.0,1
                if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]),exchange='BFO')    # 200.0,1
                if int(sensex_ltp5_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp5_lst[1]), float(sensex_ltp5_lst[0]),exchange='BFO')    # 250.0,1
        else:
                # if curr_expiry_date_BFO != datetime.date.today(): place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty, float(sensex_ltp1_lst[0]), exchange='BFO')   # 50.0,1
                if curr_expiry_date_BFO == datetime.date.today():
                    if risk_profile != 'L': 
                        if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                            place_order(kiteuser, dict_sensex_pe["tradingsymbol"], initial_qty, 0.0,exchange='BFO')
                else:
                    if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                        place_order(kiteuser, dict_sensex_pe["tradingsymbol"], initial_qty, 0.0,exchange='BFO')

                if int(sensex_ltp1_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp1_lst[1]), float(sensex_ltp1_lst[0]), exchange='BFO')   # 50.0,1
                if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 100.0,1
                if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1



        # orders for existing options 
        for opt in df_pos.itertuples():
            if opt.tradingsymbol==dict_sensex_ce["tradingsymbol"] or opt.tradingsymbol==dict_sensex_pe["tradingsymbol"]:
                continue  # Already placed above
            else:
                # Placing orders for other existing options
                iLog(strMsgPrefix + f"Placing orders for existing option {opt.tradingsymbol} with last_price={opt.last_price}")
                # Get last price of the option
                if float(opt.last_price ) <= float(sensex_ltp1_lst[0]):
                    if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 60
                    if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 90
                    if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]), exchange='BFO')   # 120
                
                elif float(opt.last_price ) > float(sensex_ltp1_lst[0]) and float(opt.last_price ) <= float(sensex_ltp2_lst[0]):
                    if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 90
                    if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]), exchange='BFO')   # 120
                    if int(sensex_ltp5_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp5_lst[1]), float(sensex_ltp5_lst[0]), exchange='BFO')   # 150   

                elif float(opt.last_price ) > float(sensex_ltp2_lst[0]) and float(opt.last_price ) <= float(sensex_ltp3_lst[0]):
                    if int(sensex_ltp4_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp4_lst[1]), float(sensex_ltp4_lst[0]), exchange='BFO')   # 120
                    if int(sensex_ltp5_lst[1]) > 0: place_order(kiteuser, opt.tradingsymbol, base_qty * int(sensex_ltp5_lst[1]), float(sensex_ltp5_lst[0]), exchange='BFO')   # 150


    # For new positions
    else:    

        if curr_expiry_date_BFO == datetime.date.today():
            # CE Market Order
            if risk_profile != 'L': 
                if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                    place_order(kiteuser, dict_sensex_ce["tradingsymbol"], initial_qty, 0.0,exchange='BFO')
            
            # PE Market Order
            if risk_profile != 'L': 
                if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                    place_order(kiteuser, dict_sensex_pe["tradingsymbol"], initial_qty, 0.0,exchange='BFO')

        else:
            if ce_pe_both == 'CE' or ce_pe_both == 'BOTH':
                place_order(kiteuser, dict_sensex_ce["tradingsymbol"], initial_qty, 0.0,exchange='BFO') # CE Market Order
            if ce_pe_both == 'PE' or ce_pe_both == 'BOTH':
                place_order(kiteuser, dict_sensex_pe["tradingsymbol"], initial_qty, 0.0,exchange='BFO') # PE Market Order

        # CE Order 2,3,4
        if int(sensex_ltp1_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp1_lst[1]), float(sensex_ltp1_lst[0]), exchange='BFO')   # 50.0,1
        if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')   # 100.0,1
        if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_ce["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')   # 150.0,1

        # PE Order 2,3,4
        if int(sensex_ltp1_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp1_lst[1]), float(sensex_ltp1_lst[0]), exchange='BFO')    # 50.0,1
        if int(sensex_ltp2_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp2_lst[1]), float(sensex_ltp2_lst[0]), exchange='BFO')    # 100.0,1
        if int(sensex_ltp3_lst[1]) > 0: place_order(kiteuser, dict_sensex_pe["tradingsymbol"], base_qty * int(sensex_ltp3_lst[1]), float(sensex_ltp3_lst[0]), exchange='BFO')    # 150.0,1


# -- Start of ALGO position management
# Used in functions book_profit_perc() and  place_order() 
def init_algo_tradingsymbols(kiteuser):
    '''Initializes and returns the set of tradingsymbols opened by the algo for a user.'''
    if "algo_tradingsymbols" not in kiteuser or not isinstance(kiteuser["algo_tradingsymbols"], set):
        kiteuser["algo_tradingsymbols"] = set()
    return kiteuser["algo_tradingsymbols"]


def load_algo_tradingsymbols(kiteuser):
    '''Loads the persisted tradingsymbols for the user from the JSON file.'''
    symbols = init_algo_tradingsymbols(kiteuser)
    user_key = str(kiteuser.get("userid", "unknown"))

    try:
        if os.path.exists(ALGO_TRADINGSYMBOLS_FILE):
            with open(ALGO_TRADINGSYMBOLS_FILE, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, dict):
                stored = payload.get(user_key, [])
                if isinstance(stored, list):
                    symbols.update(str(item).strip() for item in stored if str(item).strip())
    except Exception as exc:
        iLog(f"[{kiteuser.get('userid_masked', 'unknown')}]| load_algo_tradingsymbols(): Unable to read persisted symbols. {exc}")

    return symbols


def persist_algo_tradingsymbols(kiteuser):
    '''Persists the user's tracked symbols into a JSON file so they survive a restart.'''
    symbols = init_algo_tradingsymbols(kiteuser)
    user_key = str(kiteuser.get("userid", "unknown"))

    os.makedirs(os.path.dirname(ALGO_TRADINGSYMBOLS_FILE), exist_ok=True)

    try:
        payload = {}
        if os.path.exists(ALGO_TRADINGSYMBOLS_FILE):
            with open(ALGO_TRADINGSYMBOLS_FILE, "r", encoding="utf-8") as f:
                existing = json.load(f)
            if isinstance(existing, dict):
                payload = existing

        payload[user_key] = sorted({str(item).strip() for item in symbols if str(item).strip()})

        with open(ALGO_TRADINGSYMBOLS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, sort_keys=True)
    except Exception as exc:
        iLog(f"[{kiteuser.get('userid_masked', 'unknown')}]| persist_algo_tradingsymbols(): Unable to persist symbols. {exc}")


def add_algo_tradingsymbol(kiteuser, tradingsymbol):
    '''Tracks a symbol as one where this algo has already placed an order.'''
    if not tradingsymbol:
        return False

    symbols = init_algo_tradingsymbols(kiteuser)
    value = str(tradingsymbol).strip()
    if not value:
        return False

    symbols.add(value)
    persist_algo_tradingsymbols(kiteuser)
    return True


def algo_position(kiteuser, tradingsymbol):
    '''Returns True if the symbol is tracked as an algo-opened position for the user.'''
    if not tradingsymbol:
        return False
    return str(tradingsymbol).strip() in init_algo_tradingsymbols(kiteuser)


def sync_algo_tradingsymbols(kiteuser, df_pos=None):
    '''Keeps only symbols that are currently active algo positions and removes stale entries.'

    Important: this function must never add symbols from existing positions, because those may be manual.
    It only reconciles the tracked set by removing entries that are no longer present in live positions.
    '''
    symbols = init_algo_tradingsymbols(kiteuser)

    if df_pos is None:
        df_pos = get_positions(kiteuser)

    live_symbols = set()
    if df_pos is not None and not df_pos.empty:
        for _, row in df_pos.iterrows():
            tradingsymbol = str(row.get("tradingsymbol", "")).strip()
            qty = row.get("quantity", 0)
            if tradingsymbol and abs(int(qty)) > 0:
                live_symbols.add(tradingsymbol)

    # Remove stale entries from the tracking set. Do not add anything from existing positions.
    stale_symbols = {ts for ts in symbols if ts not in live_symbols}
    symbols.difference_update(stale_symbols)

    persist_algo_tradingsymbols(kiteuser)
    return symbols


def backup_algo_tradingsymbols_snapshot():
    '''Creates a timestamped backup of the algo tracking JSON at end-of-day without shutil.'''
    if not os.path.exists(ALGO_TRADINGSYMBOLS_FILE):
        return None

    try:
        stamp = datetime.datetime.now().strftime("%Y%m%d")
        backup_path = os.path.join(os.path.dirname(ALGO_TRADINGSYMBOLS_FILE), f"algo_tradingsymbols_{stamp}.json")

        with open(ALGO_TRADINGSYMBOLS_FILE, "r", encoding="utf-8") as src:
            payload = src.read()

        with open(backup_path, "w", encoding="utf-8") as dst:
            dst.write(payload)

        iLog(f"backup_algo_tradingsymbols_snapshot(): copied algo tracking file to {backup_path}")
        return backup_path
    except Exception as exc:
        iLog(f"backup_algo_tradingsymbols_snapshot(): failed to create backup. {exc}")
        return None


# -- End of ALGO position management

def place_order(kiteuser,tradingsymbol,qty,limit_price=0.0,transaction_type="SELL",order_type="LIMIT",tag="kite_options_sell",exchange="NFO",market_protection=-1,variety="regular"):
    

    kite_obj = kiteuser["kite_object"]

    # Skip placing orders with zero or negative quantity
    try:
        if int(qty) <= 0:
            iLog(f"[{kiteuser['userid_masked']}]| place_order(): Skipping order because quantity is <= 0 (qty={qty})", True)
            return None
    except Exception:
        # if qty cannot be interpreted as int, proceed and let place_order handle errors
        pass

    if limit_price == 0.0 : order_type = "MARKET"

    # Track symbols opened by the algo so profit-booking logic can filter only algo positions.
    if tag == "kite_options_sell" and tradingsymbol:
        add_algo_tradingsymbol(kiteuser, tradingsymbol)
    

    # Place orders for all users
    if kiteuser['virtual_trade']:
        iLog(f"[{kiteuser['userid_masked']}]| place_order(): Placing virtual order : tradingsymbol={tradingsymbol}, qty={qty}, limit_price={limit_price}, transaction_type={transaction_type}",True )
        return 
    else:
        iLog(f"[{kiteuser['userid_masked']}]| place_order(): Placing order : variety={variety}, tradingsymbol={tradingsymbol}, qty={qty}, limit_price={limit_price}, transaction_type={transaction_type}",True)
    
    # If not virtual trade, execute order on exchange
    # kite_obj.EXCHANGE_NFO
    try:
        order_id = kite_obj.place_order(variety=variety,
                            exchange=exchange,
                            tradingsymbol=tradingsymbol,
                            transaction_type=transaction_type,
                            quantity=qty,
                            product="NRML",
                            order_type=order_type,
                            price=limit_price,
                            validity="DAY",
                            tag=tag,
                            market_protection=market_protection) 

        iLog(f"[{kiteuser['userid_masked']}]| place_order(): Order Placed. order_id={order_id}",True)
        return order_id
    
    except Exception as e:
        iLog(f"[{kiteuser['userid_masked']}]| place_order(): Error placing order. {e}",True)
        return False


def book_profit(kiteuser):
    '''
    Checks the existing positions and books profit or loss based on the user settings. Only algo positions are considered for profit booking.
    '''
    # This is purely position management function to book profit or loss
    # For each users do the following:
    # 1. Check and print\log existing positions if any
    # 2. If no positions - This is taken care in the strategy functions for placing orders. 
    # 3. If existing positions Check P&L and book profit or loss accordingly

    strMsgSuffix = f"[{kiteuser['userid_masked']}]| book_profit(): " 
    iLog(strMsgSuffix + f"auto_profit_booking={kiteuser['auto_profit_booking']}")

    mtm = 0

    # Check MTM price with the actual on portal
    df_pos = get_positions(kiteuser)
    # iLog(f"df_pos={df_pos}")

    # if no positions exit funciton
    if df_pos.quantity.abs().max()<=1: return

    # Print existing positions in log
    for opt in df_pos.itertuples():
        iLog(strMsgSuffix + f"Current Position : tradingsymbol={opt.tradingsymbol} opt.quantity={opt.quantity} opt.ltp={opt.ltp} opt.mtm={opt.mtm} opt.profit_target_amt={opt.profit_target_amt} opt.loss_limit_amt={opt.loss_limit_amt} opt.realised={opt.realised}")



    # position/quantity will be applicable for each symbol
    if int(time.time())%180 == 0 :  # Wait for 3 mins to print into log
        # Check if profit/loss target achieved
        try:
            kite_margin = kiteuser["kite_object"].margins()["equity"]["utilised"]["debits"] # Check if open order margins are also included
        except Exception as e:
            iLog(strMsgSuffix + f"Error getting margin utilised from kite. {e}")
            kite_margin = -1

        net_margin_utilised = sum(abs(df_pos.quantity/nifty_opt_per_lot_qty)*nifty_avg_margin_req_per_lot) 
        profit_target = round(net_margin_utilised * (kiteuser['profit_target_perc']/100))
        mtm = round(sum(df_pos.mtm),2)

        strMsg = strMsgSuffix + f" Overall mtm={mtm} profit_target={profit_target} net_margin_utilised={net_margin_utilised} kite_margin={kite_margin}" 
        iLog(strMsg,True)

    # check global auto profit booking flag
    if auto_profit_booking_global == 0:
        iLog(strMsgSuffix+"Auto Profit booking disabled globally !")
        return


    # Book profit if auto_profit_booking is enabled and any of the position has achieved the profit target
    if kiteuser['auto_profit_booking'] == 1 :
        df_pos = df_pos[df_pos.quantity.abs()>0]  # Consider only open positions for profit booking
        if kiteuser['profit_booking_type']=="PIVOT":
            # book profit based on pivot points
            pass
        else:
            book_profit_perc(kiteuser,df_pos)
    else:
        iLog(strMsgSuffix+" Auto Profit booking disabled !")
    

def get_positions(kiteuser,exchange='BOTH'):
    '''Returns dataframe columns (m2m,quantity) with net values for all '''
    iLog(f"[{kiteuser['userid_masked']}]| get_positions():")

    # Calculae mtm manually as the m2m is 2-3 mins delayed in kite as per public
    try:
        # return pd.DataFrame(kite.positions().get('net'))[['m2m','quantity']].sum()
        dict_positions = kiteuser["kite_object"].positions()["net"]
        # print(f"dict_positions:\n {dict_positions}")
        if len(dict_positions)>0:

            # pd.DataFrame(dict_positions).to_csv(f"{kiteuser['userid_masked']}_{datetime.date.today().strftime('%Y%m%d')}_positions.csv", index=False)  # For debugging, can be removed later

            df_pos = pd.DataFrame(dict_positions)[['tradingsymbol', 'exchange', 'instrument_token','quantity','sell_quantity','sell_value','buy_value','last_price','multiplier','average_price','realised']]

            if exchange != 'BOTH':
                df_pos = df_pos[df_pos.exchange==exchange]


            # Get only the options and not equity or other instruments
            if df_pos.empty:
                return pd.DataFrame([[0,0,'NoPositionFound',0]],columns=['quantity','mtm','tradingsymbol','realised']) 
            else:
                # Get latest ltp
                # df_pos["ltp"]=[val['last_price'] for keys, val in kite.ltp(df_pos.instrument_token).items()]
                # dict_ltp = {value['instrument_token']:value['last_price'] for key, value in kite.ltp(df_pos.instrument_token).items()}
                df_pos["ltp"]=df_pos.instrument_token.map({value['instrument_token']:value['last_price'] for key, value in kite.ltp(df_pos.instrument_token).items()})

                df_pos["expiry"] = df_pos.instrument_token.map(dict_token_expiry)
                # df_pos["mtm"] = ( df_pos.sell_value - df_pos.buy_value ) + (df_pos.quantity * df_pos.last_price * df_pos.multiplier)
                df_pos["mtm"] = ( df_pos.sell_value - df_pos.buy_value ) + (df_pos.quantity * df_pos.ltp * df_pos.multiplier)
                df_pos["base_lot"] = df_pos["exchange"].str.strip().map({"NFO": nifty_opt_per_lot_qty , "BFO": sensex_opt_per_lot_qty})
                df_pos["profit_target_amt"] = ((abs(df_pos["sell_quantity"] / df_pos["base_lot"]) * nifty_avg_margin_req_per_lot) * (kiteuser["profit_target_perc"] / 100))
                df_pos["loss_limit_amt"] = ((abs(df_pos["sell_quantity"] / df_pos["base_lot"]) * nifty_avg_margin_req_per_lot) * (kiteuser["loss_limit_perc"] / 100))
                # df_pos["profit_target_amt"] = (abs(df_pos.sell_quantity/50)*nifty_avg_margin_req_per_lot) * (kiteuser["profit_target_perc"]/100)    # used sell_quantity insted of quantity to captue net profit target
                return df_pos[['tradingsymbol','instrument_token','quantity','sell_quantity','mtm','profit_target_amt','loss_limit_amt','ltp','expiry','exchange','average_price','base_lot','last_price','realised']]


            # for pos in dict_positions:
            #     mtm = mtm + ( float(pos["sell_value"]) - float(pos["buy_value"]) ) + ( float(pos["quantity"]) * float(pos["last_price"]) * float(pos["multiplier"]))
            #     qty = qty + int(pos["quantity"])
            #     iLog(f"Kite m2m={pos['m2m']}")
            #     iLog(f"Calculated(ts,mtm,qty) = {pos['tradingsymbol']}, {mtm}, {qty}")

            # return pd.DataFrame([[mtm,qty]],columns = ['m2m', 'quantity'])
        else:
            # Return zero as quantity if there are no position
            return pd.DataFrame([[0,0,'NoPositionFound',0]],columns=['quantity','mtm','tradingsymbol','realised']) 

    except Exception as ex:
        iLog(f"[{kiteuser['userid_masked']}]| Unable to fetch positions dataframe. Error : {ex}")
        return pd.DataFrame([[-1,0,'Error',0]],columns=['quantity','mtm','tradingsymbol','realised'])   # Return empty dataframe


def strategy1():
    '''
    Place far CE and PE fixed orders for BSE/NSE options based on the day of week
    '''
    
    iLog(f"strategy1(): Far OTM Strangle, dow={dow}")


    _, nifty_change_points = get_nifty_price_change()
    
    ce_pe_both = "BOTH"
    # -- For Gap up scenarios
    if nifty_change_points> 0 and nifty_change_points<=100:  
        ce_pe_both = "BOTH"
    elif nifty_change_points >100:
        ce_pe_both = "CE"
    
    # -- For Gap down scenarios
    elif nifty_change_points< 0 and nifty_change_points>=-100:
        ce_pe_both = "BOTH" 
    elif nifty_change_points <-100:
        ce_pe_both = "PE"   

    # Check day of week
    if str(dow) in nifty_trade_days :  # Wednesday / Thursday
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(kite_users)) as executor:
            futures = {executor.submit(place_NSE_option_orders_fixed, kiteuser, ce_pe_both): kiteuser for kiteuser in kite_users}
            for future in concurrent.futures.as_completed(futures):
                kiteuser = futures[future]
                try:
                    future.result()
                except Exception as e:
                    iLog(f"[{kiteuser['userid_masked']}]| Exception '{e}' occured while processing place_NSE_option_orders_fixed(kiteuser) in parallel.", True)

    if str(dow) in sensex_trade_days:  # Monday, Tuesday
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(kite_users)) as executor:
            futures = {executor.submit(place_BSE_option_orders_fixed, kiteuser, ce_pe_both): kiteuser for kiteuser in kite_users}
            for future in concurrent.futures.as_completed(futures):
                kiteuser = futures[future]
                try:
                    future.result()
                except Exception as e:
                    iLog(f"[{kiteuser['userid_masked']}]| Exception '{e}' occured while processing place_BSE_option_orders_fixed(kiteuser) in parallel.", True)


# Check if we need to set SL for this strategy
def place_NSE_call_spread_wrapper():
    # Day of activation taken care in the main loop

    global df_nifty_opt_ce_long, df_nifty_opt_ce_short

    # Get the long and short call instruments
    dict_nifty_opt_ltp = kite.ltp(lst_nifty_opt)

    # Convert the option ltp dict to dataframe for filtering option
    df_nifty_opt = pd.DataFrame.from_dict(dict_nifty_opt_ltp,orient='index')

    df_nifty_opt['type']= df_nifty_opt.index.str[-2:]               # Create type column
    df_nifty_opt['tradingsymbol'] = df_nifty_opt.index.str[4:]      # Create tradingsymbol column


    df_nifty_opt_ce_long = df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price==df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price<=nifty_call_sprd_long_price)].last_price.max())]
    df_nifty_opt_ce_short = df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price==df_nifty_opt[(df_nifty_opt.type=='CE') & (df_nifty_opt.last_price<=nifty_call_sprd_short_price)].last_price.max())]
    
    
    iLog(f"place_NSE_call_spread_wrapper(): Long Call selected is : {df_nifty_opt_ce_long.iloc[0,3]}, last_price = {df_nifty_opt_ce_long.iloc[0,1]}")
    iLog(f"place_NSE_call_spread_wrapper(): Short Call selected is : {df_nifty_opt_ce_short.iloc[0,3]}, last_price = {df_nifty_opt_ce_short.iloc[0,1]}")

        # "tradingsymbol": df_nifty_opt_ce_long.iloc[0,3],
        # "last_price": df_nifty_opt_ce_long.iloc[0,1]

    
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(kite_users)) as executor:
        futures = {executor.submit(place_NSE_call_spread, kiteuser): kiteuser for kiteuser in kite_users}
        for future in concurrent.futures.as_completed(futures):
            kiteuser = futures[future]
            try:
                future.result()
            except Exception as e:
                iLog(f"[{kiteuser['userid_masked']}]| Exception '{e}' occured while processing place_NSE_call_spread(kiteuser) in parallel.", True)


def place_NSE_call_spread(kiteuser):
    strMsgPrefix = f"[{kiteuser['userid_masked']}]| place_NSE_call_spread(): "

    iLog(strMsgPrefix)

    base_qty = int(kiteuser['nifty_opt_base_lot']) * nifty_opt_per_lot_qty
    initial_qty = int(kiteuser['nifty_opt_initial_lot']) * nifty_opt_per_lot_qty

    iLog(strMsgPrefix + f"base_qty={base_qty}, initial_qty={initial_qty}") 

    qty = 2 * nifty_opt_per_lot_qty # Need to be parameterized
    # Place base orders
    place_order(kiteuser, df_nifty_opt_ce_long.iloc[0,3], qty*2 , 0.0, "BUY")    # Buy Far Call
    place_order(kiteuser, df_nifty_opt_ce_short.iloc[0,3], qty , 0.0 )   # Sell Near Call

    place_order(kiteuser, df_nifty_opt_ce_short.iloc[0,3], qty , 30.0 )   # Sell Near Call


def book_profit_perc(kiteuser,df_pos):
    '''
    Books profit based on the profit booking percentage settings. Takes position dataframe as the mandatory parameter.
    Called only when auto_profit_booking is enabled and profit_booking_type is not PIVOT
    Assumes that df_pos is filtered for only open positions 
    '''

    strMsgSuffix = f"[{kiteuser['userid_masked']}]| book_profit_perc():"
    
    # # Initialize dict if not present
    # if "partial_profit_booked_symbols" not in kiteuser:
    #     kiteuser["partial_profit_booked_symbols"] = {}
    
    iLog(strMsgSuffix + f" booked_symbols = {list(kiteuser['partial_profit_booked_symbols'].keys())}") 
    
    for opt in df_pos.itertuples():
        tradingsymbol = opt.tradingsymbol
        
        # Skip if the position is not created by algo
        if not algo_position(kiteuser, tradingsymbol):
            iLog(strMsgSuffix + f" {tradingsymbol} is not an algo position, skipping")
            continue

        # Skip if already booked for this symbol
        if tradingsymbol in kiteuser["partial_profit_booked_symbols"]:
            iLog(strMsgSuffix + f" {tradingsymbol} already booked, skipping")
            continue
            


        # Get the partial profit booking quantity
        raw_qty = abs(opt.quantity) * (kiteuser["profit_booking_qty_perc"]/100)
        raw_qty_50percent = abs(opt.quantity) * 0.5

        if opt.exchange == 'BFO':
            per_lot_qty = sensex_opt_per_lot_qty
        else:
            per_lot_qty = nifty_opt_per_lot_qty
        
        partial_qty = int(raw_qty // per_lot_qty) * per_lot_qty
        raw_qty_50percent = int(raw_qty_50percent // per_lot_qty) * per_lot_qty

        # Ensure minimum 1 lot if position exists
        if partial_qty == 0 and abs(opt.quantity) >= per_lot_qty:
            partial_qty = per_lot_qty

        if raw_qty_50percent == 0 and abs(opt.quantity) >= per_lot_qty:
            raw_qty_50percent = per_lot_qty


        # iLog(strMsgSuffix + f" exchange={opt.exchange} tradingsymbol={tradingsymbol} opt.quantity={opt.quantity} partial_qty={partial_qty} opt.ltp={opt.ltp} carry_till_expiry_price={carry_till_expiry_price} opt.mtm={opt.mtm} opt.profit_target_amt={opt.profit_target_amt} opt.loss_limit_amt={opt.loss_limit_amt}")
        
        # Profit Booking - partial profit booking
        if (tradingsymbol[-2:] in ('CE','PE')) and (opt.quantity < 0):
            if opt.mtm > opt.profit_target_amt:
                iLog(strMsgSuffix + f" Placing Profit Booking Squareoff order for tradingsymbol={tradingsymbol}, partial_qty={partial_qty}",True)
                if place_order(kiteuser,tradingsymbol=tradingsymbol,qty=partial_qty,limit_price=0.0,transaction_type=kite.TRANSACTION_TYPE_BUY,tag="PartialBooking",exchange=opt.exchange):
                    iLog(strMsgSuffix + f" Marked {tradingsymbol} as partial profit booked")
                    kiteuser["partial_profit_booked_symbols"][tradingsymbol] = 1
            
            # Loss Booking
            elif abs(opt.mtm) > opt.loss_limit_amt:
                
                # For current expiry book full loss, for other expiry book 50% loss
                if opt.expiry == datetime.date.today():
                    qty = raw_qty
                else:
                    qty = raw_qty_50percent

                if opt.quantity > 0 :
                    transaction_type = kite.TRANSACTION_TYPE_SELL
                else:
                    transaction_type = kite.TRANSACTION_TYPE_BUY

                iLog(strMsgSuffix + f" Placing Loss Booking Squareoff order for tradingsymbol={tradingsymbol}, qty={qty}",True)
                if place_order(kiteuser, tradingsymbol=tradingsymbol, qty=qty, limit_price=0.0, transaction_type=transaction_type, tag="LossBooking", exchange=opt.exchange):
                    iLog(strMsgSuffix + f" Marked {tradingsymbol} as partial loss booked")
                    kiteuser["partial_profit_booked_symbols"][tradingsymbol] = 1


def book_profit_eod(kiteuser):
    '''
    Books full profit at EOD if the scrip MTM is positive/>100 or expiry
    '''
    strMsgSuffix = f"[{kiteuser['userid_masked']}]| book_profit_eod():"
    iLog(strMsgSuffix) 

    df_pos = get_positions(kiteuser)
    
    df_pos =  df_pos[df_pos.tradingsymbol.str.endswith(('CE','PE'),na=False)]

    df_pos.sort_values(by="quantity", inplace=True)

    if df_pos.empty:
        iLog(strMsgSuffix + " No positions found to book profit at EOD")
        return
    else: 
        if max(abs(df_pos.quantity))>1:
            for opt in df_pos.itertuples():
                if abs(opt.quantity)>0:
                    tradingsymbol = opt.tradingsymbol
                    qty = int(opt.quantity)
                    iLog(strMsgSuffix + f" exchange={opt.exchange} tradingsymbol={tradingsymbol} qty={qty} opt.ltp={opt.ltp} expiry={opt.expiry} carry_till_expiry_price={carry_till_expiry_price} opt.mtm={opt.mtm} opt.profit_target_amt={opt.profit_target_amt}")
                    # Check if expiry is today then force squareoff
                    
                    if opt.expiry == datetime.date.today(): # Replaced exipry_date with todays date
                        # Force squareoff
                        iLog(strMsgSuffix + f" **************** Force Squareoff order for tradingsymbol={tradingsymbol} as expiry today ****************",True)
                        if qty > 0 :
                            transaction_type = kite.TRANSACTION_TYPE_SELL
                            
                        else:
                            transaction_type = kite.TRANSACTION_TYPE_BUY

                        qty = abs(qty)

                        # place_order(kiteuser, tradingsymbol=tradingsymbol, qty=qty, transaction_type=transaction_type, order_type=kite.ORDER_TYPE_MARKET)
                        # Changed to limit order
                        # Need to check and update or cancel existing order
                        place_order(kiteuser, tradingsymbol=tradingsymbol, qty=qty, limit_price=0.0, transaction_type=transaction_type,tag="EODSquareoff",exchange=opt.exchange)
                    
                    else:
                        # Squareoff only if MTM > profit target
                        if (tradingsymbol[-2:] in ('CE','PE')) and (opt.quantity < 0) and (opt.mtm > opt.profit_target_amt) :
                            iLog(strMsgSuffix + f" Execution Commented: Placing Squareoff order for tradingsymbol={tradingsymbol}",True)
                            # place_order(kiteuser,tradingsymbol=tradingsymbol,qty=qty*-1, transaction_type=kite.TRANSACTION_TYPE_BUY, order_type=kite.ORDER_TYPE_MARKET)
                            # Changed to limit order
                            # place_order(kiteuser,tradingsymbol=tradingsymbol,qty=qty*-1,limit_price=round(opt.ltp + 5), transaction_type=kite.TRANSACTION_TYPE_BUY)


def get_realtime_config():
    ''''
    Set the realtime configuration parmeters after each minute or so
    '''
    global option_sell_type, stratgy1_entry_time, stratgy2_entry_time, kill_switch, auto_profit_booking_global

    strmsgSuffix = "[ROOT99]| get_realtime_config():"

    iLog(strmsgSuffix) 
    cfg.read(INI_FILE)

    option_sell_type = cfg.get("realtime", "option_sell_type")
    stratgy1_entry_time = int(cfg.get("realtime", "stratgy1_entry_time"))
    stratgy2_entry_time = int(cfg.get("realtime", "stratgy2_entry_time"))
    kill_switch = int(cfg.get("realtime", "kill_switch"))  # If 1 exit the program
    auto_profit_booking_global = int(cfg.get("realtime", "auto_profit_booking_global"))
    if kill_switch == 1:
        iLog(f"{strmsgSuffix} Found Kill switch set to 1 in .ini file. Program to be Aborted.",True,True)
        # Reset the kill switch to 0 in the .ini file
        cfg.set("realtime","kill_switch","0")
        try:
            with open(INI_FILE, 'w') as configfile:
                cfg.write(configfile)
                configfile.close()
        except Exception as e:
            iLog(f"{strmsgSuffix} Error updating kill_switch to 0 in the .ini file. {e}",True,True)

        iLog(f"{strmsgSuffix} Kill switch reset to 0. Exiting the program.",True,True)
        sys.exit(0)


def get_pcr():
    ''' TODO: Gets the current put call ratio for deciding market direction
    '''
    pass


def delete_old_log_files(log_dir="./log", days=30):
    """
    Deletes log files older than 'days' days from the specified log_dir.
    """
    now = time.time()
    cutoff = now - (days * 86400)
    deleted = 0

    if not os.path.exists(log_dir):
        return

    for filename in os.listdir(log_dir):
        file_path = os.path.join(log_dir, filename)
        if os.path.isfile(file_path):
            if filename.endswith('.log'):
                if os.path.getmtime(file_path) < cutoff:
                    try:
                        os.remove(file_path)
                        deleted += 1
                    except Exception as e:
                        iLog(f"Could not delete {file_path}: {e}")

    iLog(strmsgSuffix + f"delete_old_log_files() : Deleted {deleted} log files older than {days} days from {log_dir}")


def nth_weekday_of_current_month(n, weekday):
    """
    Find the nth occurrence of a given weekday in the current month.
    
    Parameters:
        n (int): occurrence (e.g., 1=first, 2=second, 4=fourth, etc.)
        weekday (int): 1=Monday, 2=Tuesday, ..., 7=Sunday
    Usage:
    print("4th Monday:", nth_weekday_of_current_month(4, 1))   # Monday = 1
    print("2nd Friday:", nth_weekday_of_current_month(2, 5))  # Friday = 5
    
    """
    today = datetime.date.today()
    year, month = today.year, today.month

    # First day of the month
    first_day = datetime.date(year, month, 1)

    # Find the first given weekday in the month
    days_to_weekday = (weekday - first_day.isoweekday() + 7) % 7
    first_given_weekday = first_day + datetime.timedelta(days=days_to_weekday)

    # Add (n-1) weeks to get nth weekday
    nth_weekday = first_given_weekday + datetime.timedelta(weeks=n-1)

    # Ensure it's still within the same month
    if nth_weekday.month != month:
        return None  # nth weekday doesn't exist in this month

    return nth_weekday


def adjust_orders():
    '''
    Adjust orders based on the current market price and pivot points
    '''
    strmsgSuffix = "adjust_orders():"
    iLog(strmsgSuffix)

    for kiteuser in kite_users:

        strmsgSuffix = f"[{kiteuser['userid_masked']}]|" + " adjust_orders(): "

        if kiteuser["auto_adjust_orders"] == 0: 
            iLog(strmsgSuffix + "Auto adjust orders disabled in .ini file. Skipping...")
            continue

        kite_obj = kiteuser["kite_object"]
        df_orders = pd.DataFrame(kite_obj.orders())

        iLog(strmsgSuffix + f"Total orders fetched: {df_orders}") 

        if df_orders.empty:
            iLog(strmsgSuffix + "No orders found!")
            continue

        # Keep only open SELL limit option orders (CE/PE)
        df_open = df_orders[ (df_orders['status'] == 'OPEN') & (df_orders['transaction_type'] == 'SELL') &
            (df_orders['order_type'] == 'LIMIT') & (df_orders['tradingsymbol'].str.endswith(('CE', 'PE')))  ]

        if df_open.empty:
            iLog(strmsgSuffix + "No open sell option orders found!")
            continue
        
        df_open = df_open.reset_index(drop=True)

        iLog(strmsgSuffix + f"Found open orders:\n {df_open.to_string(max_rows=20, max_cols=35)}")    # {len(df_open)}

        if  kiteuser["risk_profile"] == "H":
            multiplier_factor = adjust_orders_multiplier_factor_risk_H      # For risk_profile = H -> 1, M ->2, L ->3
        elif kiteuser["risk_profile"] == "M":
            multiplier_factor = adjust_orders_multiplier_factor_risk_M       # For risk_profile = H -> 1, M ->2, L ->3
        else:
            multiplier_factor = adjust_orders_multiplier_factor_risk_L       # For risk_profile = H -> 1, M ->2, L ->3

        # Group by contract (tradingsymbol)
        for tradingsymbol, df_contract in df_open.groupby('tradingsymbol'):
            lowest_price = df_contract['price'].min()
            exchange = df_contract['exchange'].iloc[0] # Get exchange from the first row

            try:
                ltp = kite.ltp([f"{exchange}:{tradingsymbol}"])[f"{exchange}:{tradingsymbol}"]['last_price']
            except Exception as e:
                iLog(strmsgSuffix + f"Failed to fetch LTP for {tradingsymbol}. {e}")
                continue

            print(f"{exchange}:{tradingsymbol}: LTP={ltp}, lowest_price={lowest_price}")
            
            if ltp<4:
                iLog(strmsgSuffix + f"{tradingsymbol}: LTP {ltp} is less than 4. Cancelling all the sell orders...Commented",True)
                # for idx, row in df_contract.iterrows():
                #     try:
                #         kite_obj.cancel_order(variety=kite_obj.VARIETY_REGULAR, order_id=row['order_id'])
                #         iLog(strmsgSuffix + f"{tradingsymbol}: Cancelled order {row['order_id']} as LTP {ltp} < 4")
                #     except Exception as e:
                #         iLog(strmsgSuffix + f"{tradingsymbol}: Failed to cancel order {row['order_id']}. {e}",True)
                continue
            
            elif lowest_price > (ltp*5) :
                iLog(strmsgSuffix + f"{tradingsymbol}: Lowest order price {lowest_price} is 5x greater than LTP {ltp} ,  Adjusting orders...")

                # Assign new prices: 3x, 5x, 7x ... lowest_price
                prev_price = round(ltp*multiplier_factor)   # multiplier_factor=3 for risk_profile=L
                row_num = 1 # external row counter used as the idx was not proper after groupby of tradingsymbol
                for idx, row in df_contract.iterrows():
                    if row_num == 1:
                        new_price = prev_price
                    else:
                        new_price = prev_price * 1.5 * row_num
                    
                    # multiplier = 3 + (multiplier_factor * (idx))   # For multiplier_factor = 2 -> 3, 5, 7, 9...
                    # # new_price = round(ltp * multiplier, 1)
                    # new_price = ((ltp * multiplier)//10)*10
                    old_price = row['price']
                    iLog(strmsgSuffix + f"row_num={row_num}, idx={idx}, multiplier_factor={multiplier_factor}, prev_price={prev_price}, old_price={old_price}, new_price={new_price} qty={row['quantity']}")
                    
                    if new_price < old_price: 
                        try:
                            kite_obj.modify_order(variety=kite_obj.VARIETY_REGULAR,order_id=row['order_id'], price=new_price, quantity=abs(row['quantity']))
                            
                            iLog(strmsgSuffix + f"{tradingsymbol}: Modified order {row['order_id']} -> new price {new_price}")
                        
                        except Exception as e:
                            iLog(strmsgSuffix + f"{tradingsymbol}: Failed to modify order {row['order_id']}. {e}")
                    else:
                        iLog(strmsgSuffix + f"{tradingsymbol}: New price is greater than old price. No modification done.")
                    
                    row_num += 1
            else:
                iLog(strmsgSuffix + f"{tradingsymbol}: LTP {ltp} is within range, lowest order price is {lowest_price}. No action.")


def shutdown_oracle_vm():
    import oci

    config = oci.config.from_file()

    # Create a Compute Client
    compute_client = oci.core.ComputeClient(config)

    # Specify your instance OCID
    instance_id = "ocid1.instance.oc1.ap-mumbai-1.anrg6ljrm7hai7ac6fqoxa3eeghdw3dskz6hshfreulm6wmcll3mspws2ygq"

    # Shutdown (Soft Stop) the instance
    try:
        response = compute_client.instance_action(instance_id, "SOFTSTOP")
        time.sleep(2)
        iLog(f"VM Shutdown request sent. Current state:{response.data.lifecycle_state}",True,True )

    except Exception as e:
        iLog(f"Error occurred while trying to shutdown the instance:{str(e)}",True,True)      


def get_nifty_price_change():
    # Check this in premarket hours
    # To find nifty open range to decide market bias (Long,Short,Neutral)
    # Returns the last price and points change from previous close
    strMsgSuffix = "get_nifty_price_change():"
    iLog(strMsgSuffix)

    nifty_olhc = kite.ohlc("NSE:NIFTY 50")
    last_price = round(nifty_olhc["NSE:NIFTY 50"]["last_price"])
    close = round(nifty_olhc["NSE:NIFTY 50"]["ohlc"]["close"])
    # perc_change = round(((last_price - close)/close)*100,2)

    iLog(strMsgSuffix+ f" Nifty last_price={last_price} previous_close={close} change_points={last_price - close} ")
    return last_price, round(last_price - close)


def buy_sell_futures_old():
    '''
    Swing trading in futures for the far month expiry (Near, Mid, Far month).

    
    Buy far month when below conditions are met:
    1. Nifty has fallen more than 0.75% from previous close (Parameterise) - Generic condition for all users
    2. There are no existing futures positions - User specific
    3. For existing future positions, difference between the Avg Buy Price and LTP is more than 500 points (Parameterise) - User specific
    
    Sell on expiry day or one day before or LTP is 500 points greater than Avg Buy Price (Parameterise)  
        
    '''
    strMsgSuffix = "buy_sell_futures():"
    iLog(strMsgSuffix)

    nifty_ltp, nifty_change_points = get_nifty_price_change()
    iLog(strMsgSuffix + f" Nifty LTP {nifty_ltp} , nifty_change_points {nifty_change_points} % ")


    if nifty_fut_trade_BUY_SELL_NONE not in ('BUY','SELL'):
        iLog(strMsgSuffix + f" nifty_fut_trade_BUY_SELL_NONE is set to {nifty_fut_trade_BUY_SELL_NONE}. Skipping buy/sell futures logic...")
        return
    
    far_tradingsymbol = df_nifty_futs.iloc[2]['tradingsymbol']

    if nifty_change_points > nifty_fut_trade_chng_pts: # -0.70:

        for kiteuser in kite_users:
            strMsgSuffix = f"[{kiteuser['userid_masked']}]| buy_sell_futures():"

            if kiteuser['trade_futures'] == 0:
                iLog(strMsgSuffix + f" Futures trading is disabled for the current user. Skipping...")
                continue


            df_pos = get_positions(kiteuser)
            
            df_pos =  df_pos[df_pos.tradingsymbol.str.endswith(('FUT'),na=False)]

            if df_pos.empty:
                iLog(strMsgSuffix + f" No Futures positions found. Placing new order for {df_nifty_futs.iloc[1]['tradingsymbol']} if gap is greater than 100 points")
                
                place_order(kite_users[0], tradingsymbol=far_tradingsymbol, qty=75, transaction_type=kite.TRANSACTION_TYPE_BUY)

            else:    
                # Check for multiple futures positions near mid month and far month
                # Squareoff if 150 pts gain
                # Get Avg buy price and LTP difference

                if df_pos.shape[0] == 1:
                    fut = df_pos.iloc[0]
                    price_diff = nifty_ltp - fut.average_price
                    iLog(strMsgSuffix + f" exchange={fut.exchange} tradingsymbol={fut.tradingsymbol} qty={fut.qty} average_price={fut.average_price} nifty_ltp={nifty_ltp} price_diff={price_diff}")


                    # Square off position if profit booking point target is met
                    if abs(price_diff) >= nifty_fut_trade_exit_pts:
                        transaction_type = kite.TRANSACTION_TYPE_SELL if fut.qty > 0 else kite.TRANSACTION_TYPE_BUY
                        iLog(strMsgSuffix + f" Placing Futures Squareoff order for tradingsymbol={fut.tradingsymbol}",True)
                        place_order(kiteuser, tradingsymbol=fut.tradingsymbol, qty=abs(fut.qty), transaction_type=transaction_type)

                    elif price_diff < nifty_fut_trade_entry_pts:
                        iLog(strMsgSuffix + f" NIfty has fallen {price_diff} below the average buying points {nifty_fut_trade_entry_pts}. Additional future buy order to be placed for averaging the position.")
                        place_order(kiteuser, tradingsymbol=fut.tradingsymbol, qty=75, transaction_type=kite.TRANSACTION_TYPE_BUY)
                
                elif df_pos.shape[0] > 1:
                    iLog(strMsgSuffix + f" Multiple Futures positions found. Men at Work!!!")


def buy_sell_futures():
    """
    Generic Long/Short Future Strategy for far month Nifty.

    BUY Strategy:
        - Enter long when Nifty has fallen X%
        - Average when price drops more than Y pts
        - Exit when profit >= Z pts

    SELL Strategy:
        - Enter short when Nifty has risen X%
        - Average when price rises more than Y pts
        - Exit when profit >= Z pts
    """

    strMsgSuffix = "buy_sell_futures():"
    iLog(strMsgSuffix)

    nifty_ltp, nifty_change_points = get_nifty_price_change()
    iLog(strMsgSuffix + f" Nifty LTP {nifty_ltp}, nifty_change_points {nifty_change_points}% ")

    # ====================================================================================
    # Check strategy direction (BUY or SELL)
    # ====================================================================================
    if nifty_fut_trade_BUY_SELL_NONE not in ('BUY', 'SELL'):
        iLog(strMsgSuffix + f" nifty_fut_trade_BUY_SELL_NONE={nifty_fut_trade_BUY_SELL_NONE}. Skipping futures logic.")
        return

    strategy_direction = nifty_fut_trade_BUY_SELL_NONE  # BUY → Long strategy, SELL → Short strategy
    entry_side  = kite.TRANSACTION_TYPE_BUY  if strategy_direction == 'BUY'  else kite.TRANSACTION_TYPE_SELL
    exit_side   = kite.TRANSACTION_TYPE_SELL if strategy_direction == 'BUY'  else kite.TRANSACTION_TYPE_BUY

    far_tradingsymbol = df_nifty_futs.iloc[2]['tradingsymbol']

    # ====================================================================================
    # Strategy Entry Trigger based on Nifty % change
    # For BUY strategy → Nifty must fall X%
    # For SELL strategy → Nifty must rise X%
    # ====================================================================================
    entry_trigger = nifty_change_points > nifty_fut_trade_chng_pts if strategy_direction == 'BUY' else nifty_change_points < -nifty_fut_trade_chng_pts

    if not entry_trigger:
        return

    for kiteuser in kite_users:
        msg = f"[{kiteuser['userid_masked']}]| buy_sell_futures():"

        if kiteuser['trade_futures'] == 0:
            iLog(msg + " Futures trading disabled for this user.")
            continue

        df_pos = get_positions(kiteuser)
        df_pos = df_pos[df_pos.tradingsymbol.str.endswith(('FUT'), na=False)]

        # ====================================================================================
        # CASE 1 — NO EXISTING FUTURES POSITION → ENTER LONG/SHORT BASED ON STRATEGY
        # ====================================================================================
        if df_pos.empty:
            iLog(msg + f" No futures position found. Entering new {strategy_direction} position: {far_tradingsymbol}")
            place_order(
                kiteuser,
                tradingsymbol=far_tradingsymbol,
                qty=75,
                transaction_type=entry_side
            )
            continue

        # ====================================================================================
        # CASE 2 — EXISTING SINGLE FUTURES POSITION
        # ====================================================================================
        if df_pos.shape[0] == 1:

            fut = df_pos.iloc[0]
            avg_price = fut.average_price
            qty = fut.qty
            price_diff = nifty_ltp - avg_price  # Positive = LTP above avg, Negative = LTP below avg

            iLog(msg + f" {fut.tradingsymbol} qty={qty} avg={avg_price} ltp={nifty_ltp} diff={price_diff}")

            # ----------------------------------------------------------------------
            # PROFIT BOOKING — generic for long OR short
            # Long profit → price_diff > exit_pts
            # Short profit → price_diff < -exit_pts
            # Generic rule → abs(price_diff) >= exit_pts
            # ----------------------------------------------------------------------
            if abs(price_diff) >= nifty_fut_trade_exit_pts:
                closing_side = kite.TRANSACTION_TYPE_SELL if qty > 0 else kite.TRANSACTION_TYPE_BUY

                iLog(msg + f" Profit target hit. Squaring off {fut.tradingsymbol}")
                place_order(
                    kiteuser,
                    tradingsymbol=fut.tradingsymbol,
                    qty=abs(qty),
                    transaction_type=closing_side
                )
                continue

            # ----------------------------------------------------------------------
            # AVERAGING LOGIC (GENERIC)
            #
            # LONG strategy average if:
            #       LTP < avg_price - entry_pts   → price_diff <= -entry_pts
            #
            # SHORT strategy average if:
            #       LTP > avg_price + entry_pts   → price_diff >= entry_pts
            # ----------------------------------------------------------------------
            if strategy_direction == 'BUY':     # Long averaging
                avg_condition = price_diff <= -nifty_fut_trade_entry_pts
            else:                               # Short averaging
                avg_condition = price_diff >= nifty_fut_trade_entry_pts

            if avg_condition:
                iLog(msg + f" Averaging triggered. Adding 1 lot to {strategy_direction} position.")
                place_order(
                    kiteuser,
                    tradingsymbol=fut.tradingsymbol,
                    qty=75,
                    transaction_type=entry_side
                )


def premarket_orders(kiteuser,ts_ce,ts_pe,ltp_ce1,ltp_pe1,ce_pe_both):
    '''
    Place orders at market open based on the settings in the .ini file.
    Note: Only ITM orders are allowed within the first 1 min 
    '''
    strMsgSuffix = "premarket_orders():"
    iLog(strMsgSuffix)

    if ce_pe_both == "CE" or ce_pe_both == "BOTH":
        place_order(kiteuser, ts_ce, kiteuser['mkt_opn_orders_nifty_ce_lot']*nifty_opt_per_lot_qty,ltp_ce1,variety="amo")
        place_order(kiteuser, ts_ce, kiteuser['mkt_opn_orders_nifty_ce2_lot']*nifty_opt_per_lot_qty,round(ltp_ce1*2),variety="amo")
    
    if ce_pe_both == "PE" or ce_pe_both == "BOTH":
        place_order(kiteuser, ts_pe, kiteuser['mkt_opn_orders_nifty_pe_lot']*nifty_opt_per_lot_qty,ltp_pe1,variety="amo")
        place_order(kiteuser, ts_pe, kiteuser['mkt_opn_orders_nifty_pe2_lot']*nifty_opt_per_lot_qty,round(ltp_pe1*2),variety="amo")





    # if (abs(nifty_change_points) < 50):
    #     #PE and CE Sell

    #     place_order(kiteuser, ts_ce, kiteuser['mkt_opn_orders_nifty_ce_lot']*nifty_opt_per_lot_qty)
    #     place_order(kiteuser, ts_pe, kiteuser['mkt_opn_orders_nifty_pe_lot']*nifty_opt_per_lot_qty)

    #     place_order(kiteuser, ts_ce, kiteuser['mkt_opn_orders_nifty_ce2_lot']*nifty_opt_per_lot_qty,round(ltp_ce)+70)
    #     place_order(kiteuser, ts_pe, kiteuser['mkt_opn_orders_nifty_pe2_lot']*nifty_opt_per_lot_qty,round(ltp_pe)+70)


    # elif abs(nifty_change_points) > mkt_opn_orders_gap_points:
    #     if mkt_opn_ord_opt_typ_CE_PE_BOTH == "BOTH":
    #         # Call Sell - OTM 100
    #         if nifty_change_points > 0:
    #             place_order(kiteuser, ts_ce, kiteuser['mkt_opn_orders_nifty_ce3_lot']*nifty_opt_per_lot_qty)
    #         else:
    #             # Put Sell - OTM 50
    #             place_order(kiteuser, ts_pe, kiteuser['mkt_opn_orders_nifty_pe3_lot']*nifty_opt_per_lot_qty)
        
    #     elif mkt_opn_ord_opt_typ_CE_PE_BOTH == "CE":
    #         # Call Sell - OTM 100
    #         place_order(kiteuser, ts_ce, kiteuser['mkt_opn_orders_nifty_ce3_lot']*nifty_opt_per_lot_qty)
        
    #     elif mkt_opn_ord_opt_typ_CE_PE_BOTH == "PE":
    #         # Put Sell - OTM 50
    #         place_order(kiteuser, ts_pe, kiteuser['mkt_opn_orders_nifty_pe3_lot']*nifty_opt_per_lot_qty)
        
    #     else:
    #         iLog(strMsgSuffix + f" Invalid setting for mkt_opn_ord_opt_typ_CE_PE_BOTH: {mkt_opn_ord_opt_typ_CE_PE_BOTH}. Expected values: BOTH, CE, PE. No orders placed.",True)
    

def on_connect(ws, response):
    '''on connect callback'''
    global flg_websocket_started
    strMsgSuffix = "[ROOT99]| on_connect():"
    iLog(strMsgSuffix + f" Subscribing to tokens: {lst_gamma_tokens}")
    # Subscribe to the tokens
    ws.subscribe(lst_gamma_tokens)
    ws.set_mode(ws.MODE_FULL, lst_gamma_tokens)
    flg_websocket_started = 1


def on_ticks(ws, ticks):
    '''on ticks callback'''
    strMsgSuffix = "[ROOT99]| on_ticks():"
    
    if flg_websocket_started == 0:
        iLog(strMsgSuffix + " Websocket not started yet. Ignoring ticks...")
        return
    
    for t in ticks:
        if t["instrument_token"] == SPOT_TOKEN:
            latest_ticks["spot"] = t
        elif t["instrument_token"] == gamma_atm_call_token:
            latest_ticks["call"] = t
        elif t["instrument_token"] == gamma_atm_put_token:
            latest_ticks["put"] = t
    

def start_websocket():
    global kws
    kws = KiteTicker(kite.api_key, kite.access_token)
    kws.on_ticks = on_ticks
    kws.on_connect = on_connect
    iLog("[ROOT99]| Starting Websocket...",True)
    kws.connect(threaded=True)


def delta(samples, key):
    return samples[-1][key] - samples[-2][key]


def acceleration(samples, key):
    d1 = samples[-1][key] - samples[-2][key]
    d2 = samples[-2][key] - samples[-3][key]
    return d1 - d2


def gamma_entry(call_samples, put_samples, spot_samples):
    strmsgSuffix = "[ROOT99]| gamma_entry():"
    if len(call_samples) < 3 or len(put_samples) < 3 or len(spot_samples) < 2:
        return None

    spot_move = spot_samples[-1]["ltp"] - spot_samples[-2]["ltp"]

    call_oi_d  = delta(call_samples, "oi")
    call_vol_d = delta(call_samples, "volume")
    call_px_d  = delta(call_samples, "ltp")
    call_oi_a  = acceleration(call_samples, "oi")

    put_oi_d  = delta(put_samples, "oi")

    iLog(strmsgSuffix + f"spot_move, call_px_d, call_oi_d, call_vol_d, call_oi_a, {spot_move}, {call_px_d}, {call_oi_d}, {call_vol_d}, {call_oi_a} ")


    # ---- CALL GAMMA ----
    if (
        spot_move > 30 and
        call_px_d > 0 and
        call_oi_d > 50000 and
        call_vol_d > 20000 and
        call_oi_a > 0 and
        put_oi_d < 20000
    ):
        return "CALL"


    # ---- PUT GAMMA ----
    
    put_vol_d = delta(put_samples, "volume")
    put_px_d  = delta(put_samples, "ltp")
    put_oi_a  = acceleration(put_samples, "oi")


    iLog(strmsgSuffix + f"spot_move, put_px_d, put_oi_d, put_vol_d, put_oi_a, {spot_move}, {put_px_d}, {put_oi_d}, {put_vol_d}, {put_oi_a}")
    
    if (
        spot_move < -30 and
        put_px_d > 0 and
        put_oi_d > 50000 and
        put_vol_d > 20000 and
        put_oi_a > 0 and
        call_oi_d < 20000
    ):
        return "PUT"

    return None


def gamma_exit(samples):
    oi_d = delta(samples, "oi")
    oi_a = acceleration(samples, "oi")
    px_d = delta(samples, "ltp")

    if oi_d < -30000:
        return "OI_COLLAPSE"

    if oi_a < 0:
        return "HEDGE_EXHAUSTED"

    if px_d <= 0:
        return "PRICE_STALL"

    return None


def check_gamma_blast(nifty_sensex):
    '''
    Check for gamma blast conditions and place orders accordingly
    '''
    global trade_taken, trade_side,lst_gamma_tokens, SPOT_TOKEN, gamma_atm_call_token, gamma_atm_put_token, spot_samples, call_samples, put_samples, df_gamma_ce, df_gamma_pe
    
      
    strmsgSuffix = "[ROOT99]| check_gamma_blast():"
    iLog(strmsgSuffix)

    if flg_websocket_started == 0:
        trade_taken = False
        trade_side = None
        iLog(strmsgSuffix + f"Starting Gamma Blast Detection Websocket for {nifty_sensex}",True)
        #Get Nifty/Sensex and ATM option tokens


        if nifty_sensex == "NIFTY":
            SPOT_TOKEN = 256265 # Nifty Spot token 
            index_atm = round(int( kite.ltp(instruments)[instruments[0]]["last_price"] ),-2)
            df_gamma_ce = df[ (df.strike==index_atm) & (df.instrument_type=='CE') ]
            df_gamma_pe = df[ (df.strike==index_atm) & (df.instrument_type=='PE') ]
        
        else:
            SPOT_TOKEN = 265 # Sensex Spot token
            index_atm = round(int( kite.ltp(instruments)[instruments[2]]["last_price"] ),-2)
            df_gamma_ce = df_BFO[ (df_BFO.strike==index_atm) & (df_BFO.instrument_type=='CE') ]
            df_gamma_pe = df_BFO[ (df_BFO.strike==index_atm) & (df_BFO.instrument_type=='PE') ]
            
        pd.set_option('display.max_columns', None)
        iLog(strmsgSuffix + f"index_atm={index_atm} df_gamma_ce={df_gamma_ce} df_gamma_pe={df_gamma_pe}")
        pd.reset_option('display.max_columns')

        gamma_atm_call_token = int(df_gamma_ce.iloc[0,0])
        gamma_atm_put_token = int(df_gamma_pe.iloc[0,0])
        lst_gamma_tokens = [SPOT_TOKEN, gamma_atm_call_token, gamma_atm_put_token]

        # Start websocket for gamma blast detection
        start_websocket()
    else:
        # Check for gamma blast detected and take trade if not already taken
        if not all(latest_ticks.values()):
            return
            

        # ---- APPEND DATA EVERY 10 SECONDS ----
        spot_samples.append({"ltp": latest_ticks["spot"]["last_price"]})

        call_samples.append({
            "ltp": latest_ticks["call"]["last_price"],
            "oi": latest_ticks["call"]["oi"],
            "volume": latest_ticks["call"]["volume_traded"]
        })

        put_samples.append({
            "ltp": latest_ticks["put"]["last_price"],
            "oi": latest_ticks["put"]["oi"],
            "volume": latest_ticks["put"]["volume_traded"]
        })

        if not trade_taken:
            signal = gamma_entry(call_samples, put_samples, spot_samples)
            iLog(strmsgSuffix + f"Gamma Entry Signal: {signal}")
            if signal == "CALL":
                iLog("Gamma Blast CALL detected : " + df_gamma_ce.iloc[0,2])
                #buy_call()
            elif signal == "PUT":
                iLog("Gamma Blast PUT detected : " + df_gamma_pe.iloc[0,2])
                # buy_put()

        else:
            exit_reason = gamma_exit(call_samples if trade_side == "CALL" else put_samples)
            if exit_reason:
                iLog(exit_reason)


def expiry_spike_strategy(nifty_sensex):
    '''
    Strategy to catch the expiry day spike in Nifty/Sensex options after 2.30 PM on expiry day and place orders accordingly:
    There can be 2 approaches to this strategy:
    1. Buy CE/PE and set SL at 50% of the buying price and target 50% at 6x, and rest at 9x
    2. Sell CE/PE at 6x and 9x
    '''
    strMsgSuffix = f"[ROOT99]| expiry_spike_strategy():"
    iLog(strMsgSuffix ) 
    
    
    if nifty_sensex == "NIFTY":
        dict_opt_ltp = kite.ltp(lst_nifty_opt)
        exchange = "NFO"
        ltp = expiry_spike_strategy_nifty_ltp # 25
        qty = nifty_opt_per_lot_qty

    else:
        dict_opt_ltp = kite.ltp(lst_sensex_opt)
        exchange = "BFO"
        ltp = expiry_spike_strategy_sensex_ltp # 50
        qty = sensex_opt_per_lot_qty

        
    qty = qty*2 # Prameterise this in .ini file for risk profile H,M,L


    df_opt = pd.DataFrame.from_dict(dict_opt_ltp,orient='index')

    df_opt['type']= df_opt.index.str[-2:]

    # Filter options which are below Rs 5 and get the one with the highest LTP among them for CE and PE separately
    df_opt_ce = df_opt[(df_opt.type=='CE') & (df_opt.last_price==df_opt[(df_opt.type=='CE') & (df_opt.last_price<=ltp)].last_price.max())]
    df_opt_pe = df_opt[(df_opt.type=='PE') & (df_opt.last_price==df_opt[(df_opt.type=='PE') & (df_opt.last_price<=ltp)].last_price.max())]
    
    pd.set_option('display.max_columns', None)
    iLog(strMsgSuffix + f"Options filtered for expiry spike strategy: CE :\n{df_opt_ce}\n PE :\n{df_opt_pe}")
    pd.reset_option('display.max_columns')


    # Sell approach
    for kiteuser in kite_users:
        if kiteuser['expiry_spike_strategy_enabled']==1:
            iLog(strMsgSuffix + f"Placing Expiry Spike Strategy orders for user {kiteuser['userid_masked']}")
            # Place orders for the selected options
            if not df_opt_ce.empty:
                # Place 3x sell order
                place_order(kiteuser, df_opt_ce.iloc[0].name, qty, ltp*expiry_spike_strategy_tgt_multiplier1, exchange=exchange) 

                # Place 6x sell order with 2x qty
                if expiry_spike_strategy_tgt_multiplier2 > 0:
                    place_order(kiteuser, df_opt_ce.iloc[0].name, qty*2, ltp*expiry_spike_strategy_tgt_multiplier2, exchange=exchange) 

                # Place 9x sell order with 3x qty
                if expiry_spike_strategy_tgt_multiplier3 > 0:
                    place_order(kiteuser, df_opt_ce.iloc[0].name, qty*3, ltp*expiry_spike_strategy_tgt_multiplier3, exchange=exchange) 

                # # Place Main order
                # place_order(kiteuser, df_opt_ce.iloc[0].name, qty , 0.0, "BUY",exchange=exchange) 


            if not df_opt_pe.empty:
                # Place 3x sell order
                place_order(kiteuser, df_opt_pe.iloc[0].name, qty, ltp*expiry_spike_strategy_tgt_multiplier1, exchange=exchange) 

                # Place 6x sell order with 2x qty
                if expiry_spike_strategy_tgt_multiplier2 > 0:
                    place_order(kiteuser, df_opt_pe.iloc[0].name, qty*2, ltp*expiry_spike_strategy_tgt_multiplier2, exchange=exchange) 

                # Place 9x sell order with 3x qty
                if expiry_spike_strategy_tgt_multiplier3 > 0:
                    place_order(kiteuser, df_opt_pe.iloc[0].name, qty*3, ltp*expiry_spike_strategy_tgt_multiplier3, exchange=exchange) 


  
def calculate_realised_pnl(positions):
    total_realised_pnl = 0.0
    results = []

    for pos in positions:
        # Day trade data
        day_buy_qty    = pos.get("day_buy_quantity", 0)
        day_sell_qty   = pos.get("day_sell_quantity", 0)
        day_buy_value  = pos.get("day_buy_value", 0.0)
        day_sell_value = pos.get("day_sell_value", 0.0)
        
        # Position at start of day
        overnight_qty  = pos.get("overnight_quantity", 0)

        # Historical/Total data to derive opening average
        total_buy_qty   = pos.get("buy_quantity", 0)
        total_sell_qty  = pos.get("sell_quantity", 0)
        total_buy_value = pos.get("buy_value", 0.0)
        total_sell_value= pos.get("sell_value", 0.0)

        # Calculate day averages
        day_buy_avg  = day_buy_value  / day_buy_qty  if day_buy_qty  else 0.0
        day_sell_avg = day_sell_value / day_sell_qty if day_sell_qty else 0.0

        overnight_avg    = 0.0
        carry_closed_qty = 0
        carry_realised   = 0.0
        
        # 1. Handle Carry-forward closing
        if overnight_qty < 0:  # Overnight Short
            # Calculate average price at which the short was built
            carry_sell_qty   = total_sell_qty - day_sell_qty
            carry_sell_value = total_sell_value - day_sell_value
            overnight_avg    = carry_sell_value / carry_sell_qty if carry_sell_qty else 0.0
            
            # FIFO: First buys cover the overnight short
            carry_closed_qty = min(day_buy_qty, abs(overnight_qty))
            carry_realised   = carry_closed_qty * (overnight_avg - day_buy_avg)
            
            # Quantities remaining for intraday matching
            remaining_buy_qty  = max(0, day_buy_qty - carry_closed_qty)
            remaining_sell_qty = day_sell_qty

        elif overnight_qty > 0:  # Overnight Long
            # Calculate average price at which the long was built
            carry_buy_qty   = total_buy_qty - day_buy_qty
            carry_buy_value = total_buy_value - day_buy_value
            overnight_avg   = carry_buy_value / carry_buy_qty if carry_buy_qty else 0.0
            
            # FIFO: First sells unwind the overnight long
            carry_closed_qty = min(day_sell_qty, overnight_qty)
            carry_realised   = carry_closed_qty * (day_sell_avg - overnight_avg)
            
            # Quantities remaining for intraday matching
            remaining_buy_qty  = day_buy_qty
            remaining_sell_qty = max(0, day_sell_qty - carry_closed_qty)
            
        else:  # No overnight position
            remaining_buy_qty  = day_buy_qty
            remaining_sell_qty = day_sell_qty

        # 2. Handle Intraday matching
        # Match remaining buys and sells after carry-forward is handled
        intraday_closed_qty = min(remaining_buy_qty, remaining_sell_qty)
        intraday_realised   = intraday_closed_qty * (day_sell_avg - day_buy_avg) if intraday_closed_qty else 0.0

        realised_pnl = carry_realised + intraday_realised
        total_realised_pnl += realised_pnl

        if realised_pnl != 0.0:
            results.append({
                "tradingsymbol":       pos["tradingsymbol"],
                "overnight_qty":       overnight_qty,
                "overnight_avg":       round(overnight_avg, 2),
                "carry_closed_qty":    carry_closed_qty,
                "intraday_closed_qty": intraday_closed_qty,
                "carry_realised":      round(carry_realised, 2),
                "intraday_realised":   round(intraday_realised, 2),
                "realised_pnl":        round(realised_pnl, 2),
            })

    return round(total_realised_pnl, 2)



######## Strategy 1: Sell both CE and PE @<=15
# No SL, only Mean reversion(averaging) to be applied for leg with -ve MTM

# Mean reversion for leg with -ve MTM
# -----------------------------------
# Get the Average price of the option
# place 2 orders 150% and 200% each. e.g of avg price is 100, place orders 150 and 200
# keep qty 2 times and 3times respectively 


######## Strategy 2: Sell CE at pivot resistance points , R2(qty=baselot) , R3(qty=baselot*2), R3(qty=baselot*3)




# If log folder is not present create it
if not os.path.exists("./log") : os.makedirs("./log")


########################################################
#        Initialise Variables/parameters
########################################################
# Read parameters and settings from the .ini file
INI_FILE = __file__[:-3]+".ini"
cfg = configparser.ConfigParser()
cfg.read(INI_FILE)


log_to_file = int(cfg.get("tokens", "log_to_file"))
# Initialise logging and set console and error target as log file
LOG_FILE = r"./log/tradelog_" + datetime.datetime.now().strftime("%Y%m%d") +".log"
if log_to_file: sys.stdout = sys.stderr = open(LOG_FILE, "a") # use flush=True parameter in print statement if values are not seen in log file

strChatID = cfg.get("tokens", "chat_id")
strBotToken = cfg.get("tokens", "bot_token")    #Bot include "bot" prefix in the token
channel_id = cfg.get("tokens", "channel_id").strip()  
strmsgSuffix = "[ROOT99]| "

# Kept the below line here as telegram bot token is read from the .ini file in the above line 
iLog(strmsgSuffix + f"====== Starting Algo ({version}) ====== @ {datetime.datetime.now()}",True,True)
iLog(strmsgSuffix + f"Logging to file :{LOG_FILE}",True)

exchange_holiday_dates = cfg.get("info", "exchange_holiday_dates").split(",") # List of holidays in the format 'YYYY-MM-DD'
if datetime.date.today().strftime("%Y-%m-%d") in exchange_holiday_dates:
    iLog(strmsgSuffix + f"Today {datetime.date.today().strftime('%Y-%m-%d')} is exchange holiday. Initiating VM shutdown and exiting the program.",True,True)
    shutdown_oracle_vm()
    sys.exit(0)

# Nifty LTP and Lot Values for risk_profile High
# Get LTP and Lot values as list
nifty_risk_H_strike_selection_cap = cfg.get("info", "nifty_risk_H_strike_selection_cap").split(",") #15.0,2,10.0,1
nifty_risk_H_ltp1_lst = cfg.get("info", "nifty_risk_H_ltp1").split(",") # 30.0 , 1
nifty_risk_H_ltp2_lst = cfg.get("info", "nifty_risk_H_ltp2").split(",") # 60.0 , 1
nifty_risk_H_ltp3_lst = cfg.get("info", "nifty_risk_H_ltp3").split(",") # 90.0 , 2
nifty_risk_H_ltp4_lst = cfg.get("info", "nifty_risk_H_ltp4").split(",")  # 120.0 , 2
nifty_risk_H_ltp5_lst = cfg.get("info", "nifty_risk_H_ltp5").split(",")  # 150.0 , 2

# Nifty LTP and Lot Values for risk_profile Medium
nifty_risk_M_strike_selection_cap = cfg.get("info", "nifty_risk_M_strike_selection_cap").split(",") #15.0,2,10.0,1
nifty_risk_M_ltp1_lst = cfg.get("info", "nifty_risk_M_ltp1").split(",") # 30.0 , 1
nifty_risk_M_ltp2_lst = cfg.get("info", "nifty_risk_M_ltp2").split(",") # 60.0 , 1
nifty_risk_M_ltp3_lst = cfg.get("info", "nifty_risk_M_ltp3").split(",") # 90.0 , 2
nifty_risk_M_ltp4_lst = cfg.get("info", "nifty_risk_M_ltp4").split(",")  # 120.0 , 2
nifty_risk_M_ltp5_lst = cfg.get("info", "nifty_risk_M_ltp5").split(",")  # 150.0 , 2

# Nifty LTP and Lot Values for risk_profile Low, zero qty means no trading in that leg
nifty_risk_L_strike_selection_cap = cfg.get("info", "nifty_risk_L_strike_selection_cap").split(",") #15.0,2,10.0,1
# Config values are in the format CE Ltp, CE Qty, PE Ltp, PE Qty (30.0 , 1, 10.0 , 1 )
nifty_risk_L_ltp1_lst = cfg.get("info", "nifty_risk_L_ltp1").split(",") # 30.0 , 1, 10.0 , 1 
nifty_risk_L_ltp2_lst = cfg.get("info", "nifty_risk_L_ltp2").split(",") # 60.0 , 1, 30.0 , 1
nifty_risk_L_ltp3_lst = cfg.get("info", "nifty_risk_L_ltp3").split(",") # 90.0 , 2, 60.0 , 1
nifty_risk_L_ltp4_lst = cfg.get("info", "nifty_risk_L_ltp4").split(",")  # 120.0 , 2, 90.0 , 2
nifty_risk_L_ltp5_lst = cfg.get("info", "nifty_risk_L_ltp5").split(",")  # 150.0 , 2, 120.0 , 2

# sensex LTP and Lot Values for risk_profile High
sensex_ce_max_price_limit_risk_H = cfg.get("info", "sensex_ce_max_price_limit_risk_H").split(",") # 15
sensex_pe_max_price_limit_risk_H = cfg.get("info", "sensex_pe_max_price_limit_risk_H").split(",") # 15

sensex_risk_H_ltp1_lst = cfg.get("info", "sensex_risk_H_ltp1").split(",") # 30.0 , 1
sensex_risk_H_ltp2_lst = cfg.get("info", "sensex_risk_H_ltp2").split(",") # 60.0 , 1
sensex_risk_H_ltp3_lst = cfg.get("info", "sensex_risk_H_ltp3").split(",") # 90.0 , 2    
sensex_risk_H_ltp4_lst = cfg.get("info", "sensex_risk_H_ltp4").split(",") # 120.0 , 2
sensex_risk_H_ltp5_lst = cfg.get("info", "sensex_risk_H_ltp5").split(",") # 150.0 , 2

# sensex LTP and Lot Values for risk_profile Medium
sensex_ce_max_price_limit_risk_M = cfg.get("info", "sensex_ce_max_price_limit_risk_M").split(",") # 15
sensex_pe_max_price_limit_risk_M = cfg.get("info", "sensex_pe_max_price_limit_risk_M").split(",") # 15
sensex_risk_M_ltp1_lst = cfg.get("info", "sensex_risk_M_ltp1").split(",") # 30.0 , 1
sensex_risk_M_ltp2_lst = cfg.get("info", "sensex_risk_M_ltp2").split(",") # 60.0 , 1    
sensex_risk_M_ltp3_lst = cfg.get("info", "sensex_risk_M_ltp3").split(",") # 90.0 , 2
sensex_risk_M_ltp4_lst = cfg.get("info", "sensex_risk_M_ltp4").split(",") # 120.0 , 2
sensex_risk_M_ltp5_lst = cfg.get("info", "sensex_risk_M_ltp5").split(",") # 150.0 , 2

# sensex LTP and Lot Values for risk_profile Low   
sensex_ce_max_price_limit_risk_L = cfg.get("info", "sensex_ce_max_price_limit_risk_L").split(",") # 15
sensex_pe_max_price_limit_risk_L = cfg.get("info", "sensex_pe_max_price_limit_risk_L").split(",") # 15

sensex_risk_L_ltp1_lst = cfg.get("info", "sensex_risk_L_ltp1").split(",") # 30.0 , 1
sensex_risk_L_ltp2_lst = cfg.get("info", "sensex_risk_L_ltp2").split(",") # 60.0 , 1
sensex_risk_L_ltp3_lst = cfg.get("info", "sensex_risk_L_ltp3").split(",") # 90.0 , 2
sensex_risk_L_ltp4_lst = cfg.get("info", "sensex_risk_L_ltp4").split(",") # 120.0 , 2
sensex_risk_L_ltp5_lst = cfg.get("info", "sensex_risk_L_ltp5").split(",") # 150.0 , 2


# Time interval in seconds. Order processing happens after every interval seconds
interval_seconds = int(cfg.get("info", "interval_seconds"))   # 30

# List of days in number for which next week expiry needs to be selected, else use current week expiry
next_week_expiry_days = list(map(int,cfg.get("info", "next_week_expiry_days").split(",")))

# Get lot qty 
nifty_opt_per_lot_qty = int(cfg.get("info", "nifty_opt_per_lot_qty"))   # 65
sensex_opt_per_lot_qty = int(cfg.get("info", "sensex_opt_per_lot_qty"))

nifty_avg_margin_req_per_lot = int(cfg.get("info", "nifty_avg_margin_req_per_lot"))

# carry_till_expiry_price Might need a dict for all days of week settings
carry_till_expiry_price = float(cfg.get("info", "carry_till_expiry_price"))  # 20

# stratgy2_enabled = int(cfg.get("info", "stratgy2_enabled"))

###### Realtime Config Parameters for the first time  #################
# replicate the below in get_realtime_config()
option_sell_type = cfg.get("realtime", "option_sell_type")
stratgy1_entry_time = int(cfg.get("realtime", "stratgy1_entry_time"))
stratgy2_entry_time = int(cfg.get("realtime", "stratgy2_entry_time"))
kill_switch = int(cfg.get("realtime", "kill_switch"))  # If 1 exit the program
auto_profit_booking_global = int(cfg.get("realtime", "auto_profit_booking_global"))
#############################################################################

# profit_booking_qty_perc = int(cfg.get("info", "profit_booking_qty_perc"))  
eod_process_time = int(cfg.get("info", "eod_process_time")) # Time at which the eod process needs to run. Usually final profit/loss booking(in case of expiry)

delete_old_log_files_dow = int(cfg.get("info", "delete_old_log_files_dow")) # Day of week on which old log files need to be deleted. 0=Monday, 1=Tuesday, 2=Wednesday, 3=Thursday, 4=Friday, 5=Saturday, 6=Sunday
delete_old_log_files_days = int(cfg.get("info", "delete_old_log_files_days")) # Number of days after which the log files need to be deleted. Default is 30 days

book_profit_eod_processed = 0

nifty_expiry_dow = int(cfg.get("info", "nifty_expiry_dow")) # 4  # Currently Tuesday
sensex_expiry_dow = int(cfg.get("info", "sensex_expiry_dow")) # 4  # Usually Thursday

nifty_trade_days = cfg.get("info", "nifty_trade_days").split(",")
sensex_trade_days = cfg.get("info", "sensex_trade_days").split(",")

adjust_orders_multiplier_factor_risk_H = int(cfg.get("info", "adjust_orders_multiplier_factor_risk_H"))
adjust_orders_multiplier_factor_risk_M = int(cfg.get("info", "adjust_orders_multiplier_factor_risk_M"))
adjust_orders_multiplier_factor_risk_L = int(cfg.get("info", "adjust_orders_multiplier_factor_risk_L"))

nifty_fut_trade_BUY_SELL_NONE = cfg.get("info", "nifty_fut_trade_BUY_SELL_NONE")  # BUY / SELL / NONE
nifty_fut_trade_chng_pts = float(cfg.get("info", "nifty_fut_trade_chng_pts"))  # 150
nifty_fut_trade_entry_pts = int(cfg.get("info", "nifty_fut_trade_entry_pts"))  # for sell 300 , for buy 500
nifty_fut_trade_exit_pts = int(cfg.get("info", "nifty_fut_trade_exit_pts"))  # 600

mkt_opn_orders_enabled_global = int(cfg.get("info", "mkt_opn_orders_enabled_global"))  # 0/1
mkt_opn_orders_days = cfg.get("info", "mkt_opn_orders_days").split(",")  # 0,1,2,3,4
mkt_opn_orders_gap_points = int(cfg.get("info", "mkt_opn_orders_gap_points"))  # 50 points
# nifty_non_expiry_trade_days = cfg.get("info", "nifty_non_expiry_trade_days").split(",")
mkt_opn_ord_opt_typ_CE_PE_BOTH = cfg.get("info", "mkt_opn_ord_opt_typ_CE_PE_BOTH")  # CE / PE / BOTH

mkt_opn_ord_nifty_ce_offset = int(cfg.get("info", "mkt_opn_ord_nifty_ce_offset"))  # Offset in number of strikes from ATM for placing market open orders
mkt_opn_ord_nifty_pe_offset = int(cfg.get("info", "mkt_opn_ord_nifty_pe_offset"))  # Offset in number of strikes from ATM for placing market open orders

nifty_call_sprd_long_price = float(cfg.get("info", "nifty_call_sprd_long_price")) #2.0
nifty_call_sprd_short_price = float(cfg.get("info", "nifty_call_sprd_short_price")) #16.0

# For call spread strategy
nifty_call_sprd_dow = cfg.get("info", "nifty_call_sprd_dow").split(",")
df_nifty_opt_ce_long = None
df_nifty_opt_ce_short = None

# -- Gamma blast
gamma_blast_enabled = int(cfg.get("info", "gamma_blast_enabled"))   # 0/1
gamma_start_time = int(cfg.get("info", "gamma_start_time"))   # 1425

expiry_spike_strategy_enabled_global = int(cfg.get("info", "expiry_spike_strategy_enabled_global"))   # 0/1
expiry_spike_strategy_time = int(cfg.get("info", "expiry_spike_strategy_time"))   # 1430
expiry_spike_strategy_nifty_ltp = int(cfg.get("info", "expiry_spike_strategy_nifty_ltp"))   # 25
expiry_spike_strategy_sensex_ltp = int(cfg.get("info", "expiry_spike_strategy_sensex_ltp"))   # 50

expiry_spike_strategy_tgt_multiplier1 = int(cfg.get("info", "expiry_spike_strategy_tgt_multiplier1"))  # 3 
expiry_spike_strategy_tgt_multiplier2 = int(cfg.get("info", "expiry_spike_strategy_tgt_multiplier2"))  # 6
expiry_spike_strategy_tgt_multiplier3 = int(cfg.get("info", "expiry_spike_strategy_tgt_multiplier3"))  # 9



premarket_ord_time = int(cfg.get("info", "premarket_ord_time"))   # 90649

SPOT_TOKEN = 0      # Nifty or Sensex spot token
gamma_atm_call_token = 0
gamma_atm_put_token = 0
flg_websocket_started = 0
flg_gamma_blast_detected = 0
flg_gamma_blast_trade_taken = 0
# lock = threading.Lock()
spot_samples = deque(maxlen=5)
call_samples = deque(maxlen=5)
put_samples  = deque(maxlen=5)
latest_ticks = {"spot": None,"call": None,"put": None}

# Advances, declines and breadth ratio
breadth_ratio = 0.0


# Login and get kite objects for multiple users 
# ---------------------------------------------
# Manually authorise first time this url for each user f"https://kite.trade/connect/login?api_key={api_key}"
kite_users = []     # List of users who can place orders (Dependent Family Members)
kite_users_all = [] # List of all users, ususally for monitoring and reporting (including root user and non-trading users)
for section in cfg.sections():
    user={}

    if section[0:5]=='user-':

        user['userid'] = cfg.get(section, "userid")
        user['userid_masked'] = user['userid'][:-3] + "***"
        user['password'] = cfg.get(section, "password")
        user['totp_key'] = cfg.get(section, "totp_key")
        user['api_key'] = cfg.get(section, "api_key")
        user['api_secret']  = cfg.get(section, "api_secret")
        user['profit_booking_type'] = cfg.get(section, "profit_booking_type")   # PERCENT | PIVOT
        user['profit_target_perc'] = float(cfg.get(section, "profit_target_perc"))
        user['loss_limit_perc'] = float(cfg.get(section, "loss_limit_perc"))
        user['profit_booking_qty_perc'] = int(cfg.get(section, "profit_booking_qty_perc"))
        user['virtual_trade'] = int(cfg.get(section, "virtual_trade"))
        user['nifty_opt_base_lot'] = int(cfg.get(section, "nifty_opt_base_lot"))
        user['bank_opt_base_lot'] = int(cfg.get(section, "bank_opt_base_lot"))
        user['auto_profit_booking'] = int(cfg.get(section, "auto_profit_booking"))
        user['sensex_opt_base_lot'] = int(cfg.get(section, "sensex_opt_base_lot"))
        user['risk_profile'] = cfg.get(section, "risk_profile")   # H | M | L
        user['auto_adjust_orders'] = int(cfg.get(section, "auto_adjust_orders"))
        user['nifty_opt_initial_lot'] = int(cfg.get(section, "nifty_opt_initial_lot"))
        user['sensex_opt_initial_lot'] = int(cfg.get(section, "sensex_opt_initial_lot"))
        user['mkt_opn_orders_enabled'] = int(cfg.get(section, "mkt_opn_orders_enabled"))    # 0/1
        user['mkt_opn_orders_nifty_ce_lot'] = int(cfg.get(section, "mkt_opn_orders_nifty_ce_lot")) 
        user['mkt_opn_orders_nifty_pe_lot'] = int(cfg.get(section, "mkt_opn_orders_nifty_pe_lot"))
        user['mkt_opn_orders_nifty_ce2_lot'] = int(cfg.get(section, "mkt_opn_orders_nifty_ce2_lot"))
        user['mkt_opn_orders_nifty_pe2_lot'] = int(cfg.get(section, "mkt_opn_orders_nifty_pe2_lot"))
        user['mkt_opn_orders_nifty_ce3_lot'] = int(cfg.get(section, "mkt_opn_orders_nifty_ce3_lot"))
        user['mkt_opn_orders_nifty_pe3_lot'] = int(cfg.get(section, "mkt_opn_orders_nifty_pe3_lot"))
        user['trade_futures'] = int(cfg.get(section, "trade_futures"))   # 0/1
        user['nifty_call_sprd_enabled'] = int(cfg.get(section, "nifty_call_sprd_enabled"))   # 0/1
        user['expiry_spike_strategy_enabled'] = int(cfg.get(section, "expiry_spike_strategy_enabled"))   # 0/1
        user['place_orders'] = int(cfg.get(section, "place_orders"))
        user["partial_profit_booked_symbols"]={}    # Initialise dict to track partial profit booking per symbol
        user['trail_sl_enabled'] = int(cfg.get(section, "trail_sl_enabled"))   # 0/1
        user['algo_tradingsymbols'] = load_algo_tradingsymbols(user)    # Load previously persisted algo symbols

        if  cfg.get(section, "root") == 'Y':
            # This part takes care of creating the root kite object which has the API access enabled
            
            try:

                kite = login_zerodha(user['userid'] , user['password'], user['totp_key'], user['api_key'], user['api_secret'], "tokpath.txt")

                if not kite:
                    raise Exception("Login failed, kite object not created.")
                else:
                    iLog(strmsgSuffix + f"Root {user['userid_masked']} User Logged in successfully.",True)

                if cfg.get(section, "active")=='Y': #Root user may not be active in trading
                    user["kite_object"] = kite
                    user["algo_tradingsymbols"] = load_algo_tradingsymbols(user)
                    sync_algo_tradingsymbols(user)
                    kite_users_all.append(user)
                    if user['place_orders'] == 1:
                        kite_users.append(user)
                        iLog(strmsgSuffix + f"Root User {user['userid_masked']} is active in Trading and will place orders.",True)


            except Exception as e:
                iLog(strmsgSuffix + f"Unable to login root user. Pls check credentials. {e}",True)
        
        
        elif  cfg.get(section, "active")=='Y':

            try:
                user["kite_object"] = login_zerodha(user['userid'] , user['password'], user['totp_key'], user['api_key'], user['api_secret'], "tokpath.txt")

                iLog(strmsgSuffix + f"[{user['userid_masked'] }] User Logged in successfully.",True)

                user["algo_tradingsymbols"] = load_algo_tradingsymbols(user)
                sync_algo_tradingsymbols(user)

                kite_users_all.append(user)

                if user['place_orders'] == 1:
                    kite_users.append(user)
                    iLog(strmsgSuffix + f"User {user['userid_masked']} is active in Trading and Orders will be placed.",True)

                

            except Exception as e:
                iLog(strmsgSuffix + f"[{user['userid_masked'] }] Unable to login user. Pls check credentials. {e}",True)


if len(kite_users)<1 and len(kite_users_all)<1:
    iLog(strmsgSuffix + f"Unable to load or No users found in the .ini file",True)
    sys.exit(0)


for user in kite_users_all:
    iLog(f"[{user['userid_masked']}]| user_status: auto_profit_booking={user['auto_profit_booking']} mkt_opn_orders_enabled={user['mkt_opn_orders_enabled']} expiry_spike_strategy_enabled={user['expiry_spike_strategy_enabled']}" )


# Get current/next week expiry 
# ----------------------------
# if today is tue or wed then use next expiry else use current expiry. .isoweekday() 1 = Monday, 2 = Tuesday
dow = datetime.date.today().isoweekday()    # Also used in placing orders 
curr_expiry_date = datetime.date.today() + datetime.timedelta( (((nifty_expiry_dow)-datetime.date.today().isoweekday()) % 7) )
next_expiry_date = datetime.date.today() + datetime.timedelta( (((nifty_expiry_dow)-datetime.date.today().isoweekday()) % 7)+7 )
next2_expiry_date = datetime.date.today() + datetime.timedelta( (((nifty_expiry_dow)-datetime.date.today().isoweekday()) % 7)+(7*2) )

FourthWk_expiry_date = datetime.date.today() + datetime.timedelta( (((nifty_expiry_dow)-datetime.date.today().isoweekday()) % 7)+(7*3) )


curr_expiry_date_BFO = datetime.date.today() + datetime.timedelta( (((sensex_expiry_dow)-datetime.date.today().isoweekday()) % 7))   # 1 for Tue, 3 for Thu expiry

if (str(curr_expiry_date) in exchange_holiday_dates) and (curr_expiry_date.isoweekday()==nifty_expiry_dow):  # If current expiry is holiday and its Thu then move to previous day:
    curr_expiry_date = curr_expiry_date - datetime.timedelta(days=1)

if (str(next_expiry_date) in exchange_holiday_dates) and (next_expiry_date.isoweekday()==nifty_expiry_dow):
    next_expiry_date = next_expiry_date - datetime.timedelta(days=1)

if (str(next2_expiry_date) in exchange_holiday_dates) and (next2_expiry_date.isoweekday()==nifty_expiry_dow):
    next2_expiry_date = next2_expiry_date - datetime.timedelta(days=1)


if (str(FourthWk_expiry_date) in exchange_holiday_dates) and (FourthWk_expiry_date.isoweekday()==nifty_expiry_dow):
    FourthWk_expiry_date = FourthWk_expiry_date - datetime.timedelta(days=1)

if (str(curr_expiry_date_BFO) in exchange_holiday_dates) and (curr_expiry_date_BFO.isoweekday()==sensex_expiry_dow):  # If current expiry is holiday and its Thu then move to previous day:
    curr_expiry_date_BFO = curr_expiry_date_BFO - datetime.timedelta(days=1)



# If not use current expiry (flag to be created) is set to true which ususally during normal regime
if int(cfg.get("info", "use_current_expiry")) == 0:
    curr_expiry_date = next_expiry_date
    next_expiry_date = next2_expiry_date



# Nifty Expiry 
# if curr_expiry_date == datetime.date.today():

# Sensex expiry
# if curr_expiry_date_BFO == datetime.date.today():


# iLog(f"dow = {dow} curr_expiry_date = {curr_expiry_date} curr_expiry_date_BFO = {curr_expiry_date_BFO} next_expiry_date = {next_expiry_date}",True)


# Get the trading levels and quantity multipliers to be followed for the day .e.g on Friday only trade reversion 3rd or 4th levels to be safe
lst_ord_lvl_reg =  eval(cfg.get("info", "ord_sizing_lvls_reg"))[dow]
lst_ord_lvl_mr =  eval(cfg.get("info", "ord_sizing_lvls_mr"))[dow]
lst_qty_multiplier_reg = eval(cfg.get("info", "qty_multiplier_per_lvls_reg"))[dow]
lst_qty_multiplier_mr = eval(cfg.get("info", "qty_multiplier_per_lvls_mr"))[dow]


flg_gamma_blast_nifty = 0
flg_gamma_blast_sensex = 0

# Enable gamma blast for nifty daily except for sensex expiry day
if gamma_blast_enabled:
    flg_gamma_blast_nifty = 1
    if  curr_expiry_date_BFO == datetime.date.today():
        flg_gamma_blast_sensex = 1
        flg_gamma_blast_nifty = 0


# iLog(f"dow={dow} lst_ord_lvl_reg={lst_ord_lvl_reg} lst_ord_lvl_mr={lst_ord_lvl_mr} lst_qty_multiplier_reg={lst_qty_multiplier_reg} lst_qty_multiplier_mr={lst_qty_multiplier_mr}")

# Will need to add banknifty here later if required
# Get option instruments for the current and next expiry
while True:
    try:
        df = pd.DataFrame(kite.instruments("NFO"))
        df_BFO = pd.DataFrame(kite.instruments("BFO")) 
        # df.to_csv("./log/instruments_nfo.csv",index=False)
        # df_BFO.to_csv("./log/instruments_bfo2.csv",index=False)
        break
    except Exception as ex:
        iLog(strmsgSuffix + f"Exception occurred {ex}. Will wait for 10 seconds before retry.",True)
        time.sleep(10)

df_nifty_futs = df[(df.name == 'NIFTY') &  (df.instrument_type == 'FUT') & (df.segment == 'NFO-FUT')].sort_values('expiry')

# df_nifty_futs.iloc[0/1/2] # Near/Mid/Far month expiry

iLog (strmsgSuffix + f"Far month Nifty Future Expiry: {df_nifty_futs.iloc[2]['expiry']} and Tradingsymbol: {df_nifty_futs.iloc[2]['tradingsymbol']}",True)


# Below code is commented to include both current and next week expiry contracts 
# if curr_expiry_date == datetime.date.today():
#     iLog (strmsgSuffix + f"Today is Nifty Expiry Day: {curr_expiry_date}. Using next week expiry date({next_expiry_date}) contracts for options.",True)
#     df = df[ (df.segment=='NFO-OPT')  & (df.name=='NIFTY') & (df.expiry==next_expiry_date) ]
# else:
#     df = df[ (df.segment=='NFO-OPT')  & (df.name=='NIFTY') & (df.expiry==curr_expiry_date) ]

# df = df[ (df.segment=='NFO-OPT')  & (df.name=='NIFTY') & (df.expiry.isin([next_expiry_date, curr_expiry_date])) ]

# Planning to go with current week expiry only as it was messing with book_eod_process() which was getting expiry as NaN impacting the profit booking on expiry day. 
# This needs to be tested more with next week expiry contracts in case of current week expiry day and if it works fine then can be implemented for next week expiry contracts as well.

df_all = df
# Get current week nifty expiry options
df = df[ (df.segment=='NFO-OPT')  & (df.name=='NIFTY') & (df.expiry==curr_expiry_date) ]

# Get next week nifty expiry options
df_nxt_week_expiry = df_all[ (df_all.segment=='NFO-OPT')  & (df_all.name=='NIFTY') & (df_all.expiry==next_expiry_date) ]






if df.shape[0]==0:
    iLog(strmsgSuffix + "Error. No Nifty options found for trading as per expiry dates. Check holiday dates. Exiting the program.",True,True)
    sys.exit(0)

df_BFO = df_BFO[ (df_BFO.segment=='BFO-OPT')  & (df_BFO.name=='SENSEX') & (df_BFO.expiry==curr_expiry_date_BFO) ]  

# df.to_csv("./log/instruments_nfo.csv",index=False)

# concatenate the two dataframes
df = pd.concat([df, df_BFO], ignore_index=True)

# Get a dict of instrument_token and expiry for getting the expiry in the get_positions(); This was giving only the next week
# expiry contracts hence expiry was getting set to Nan impacting the book_eod_process() not getting fired for the current expiry
dict_token_expiry = df_all.set_index('instrument_token').to_dict()['expiry']    # Now using all the expiry tokens

# Get NIfty and BankNifty instrument data
instruments = ["NSE:NIFTY 50","NSE:NIFTY BANK","BSE:SENSEX"]  # Add more indices if needed


# List of nifty options
lst_nifty_opt = []


# Dictionary to store single row of call /  put option details
dict_nifty_ce = {}
dict_nifty_pe = {}
dict_nifty_opt_selected = {} # for storing the details of existing older option position which needs reversion

dict_sensex_ce = {}
dict_sensex_pe = {}
dict_sensex_opt_selected = {} # for storing the details of existing older option position which needs reversion


# Get ATM
nifty_atm = round(int( kite.ltp(instruments)[instruments[0]]["last_price"] ),-2)
sensex_atm = round(int( kite.ltp(instruments)[instruments[2]]["last_price"] ),-2)
india_vix = kite.ltp('NSE:INDIA VIX')['NSE:INDIA VIX']['last_price']


iLog(strmsgSuffix + f"Nifty ATM : {nifty_atm} Sensex ATM : {sensex_atm} India VIX : {india_vix}",True)


# Prepare the list of option stikes for entry 
#--------------------------------------------
lst_nifty_opt = df[((df.strike>=nifty_atm-2000) & (df.strike<=nifty_atm+2000)) ].tradingsymbol.apply(lambda x:'NFO:'+x).tolist()
lst_sensex_opt = df_BFO[ ((df_BFO.strike>=sensex_atm-4000) & (df_BFO.strike<=sensex_atm+4000)) ].tradingsymbol.apply(lambda x:'BFO:'+x).tolist()



if not lst_nifty_opt and str(dow) in nifty_trade_days:
    iLog(strmsgSuffix + "Error. No Nifty options found for trading. Exiting the program.",True,True)
    sys.exit(0)

if not lst_sensex_opt and str(dow) in sensex_trade_days:
    iLog(strmsgSuffix + "Error. No Sensex options found for trading. Exiting the program.",True,True)
    sys.exit(0) 

# Print all global variables and their values
primitive_and_structures = (int, float, bool, str, dict, list, set, tuple, datetime.date)  # , pd.DataFrame

iLog(strmsgSuffix + "Global Variables and their values:")
global_vars = globals()
for name, value in list(global_vars.items()):
    if isinstance(value, primitive_and_structures) and not name.startswith("__") and name not in ['user','global_vars','primitive_and_structures','dict_token_expiry','kite_users','kite_users_all']:
        iLog(strmsgSuffix + f"{name} = {value}")


################# Test Area Start #########################
# strategy1()
# for kiteuser in kite_users:
#     book_profit(kiteuser)
#     # place_NSE_option_orders_fixed(kiteuser)
#     risk_profile = kiteuser['risk_profile']
#     dict_nifty_ce, dict_nifty_pe = get_options_NSE(risk_profile) 
#     instrument_token = dict_nifty_ce['instrument_token'] 
#     dict_pivot_points = get_pivot_points(instrument_token)

# get_adv_dec_data()
# print("Test Complete")
# sys.exit(0)
################# Test Area End #########################



########################################################
# Code block to place orders at immediate market opening
# This needs to be placed in parallel
# Conditions to place orders at market opening:
# High Gap up or down +/- 200 points => nifty tends to fill the gap
# Gap up or down +/- < 50 => Nifty can move either side, use medium qty
# identify market breadth ratio
########################################################

if str(dow) in mkt_opn_orders_days and mkt_opn_orders_enabled_global==1 and int(datetime.datetime.now().strftime("%H%M%S")) < 91000:

    mkt_opn_orders_enabled_users = [kiteuser for kiteuser in kite_users if kiteuser['mkt_opn_orders_enabled'] == 1] 

    if str(dow) in nifty_trade_days:
        market_open_ord_expiry = next_expiry_date
        df_market_open_ord = df_nxt_week_expiry
    else:
        market_open_ord_expiry = curr_expiry_date
        df_market_open_ord = df

    iLog(strmsgSuffix + f"Placing Market Open Orders as per settings for expiry {market_open_ord_expiry}.",True)
    
    iLog(strmsgSuffix + f"Waiting for pre-market close...",True)

    # Wait till it is just before pre market open price discovery time
    # while float(datetime.datetime.now().strftime("%H%M%S.%f")[:-3]) < 91459.900:

    while int(datetime.datetime.now().strftime("%H%M%S")) < premarket_ord_time: #90645:
        time.sleep(1)
    
    #Get Nifty LTP and change points from previous day close
    nifty_ltp, nifty_change_points = get_nifty_price_change()
    # nifty_change_points = 90

    # Identify +-100 OTM strikes
    ts_ce = df_market_open_ord[(df_market_open_ord.strike==nifty_atm+mkt_opn_ord_nifty_ce_offset) & (df_market_open_ord.instrument_type=='CE')].tradingsymbol.values[0]
    ts_pe = df_market_open_ord[(df_market_open_ord.strike==nifty_atm-mkt_opn_ord_nifty_pe_offset) & (df_market_open_ord.instrument_type=='PE')].tradingsymbol.values[0]

    # To be removed later, just for testing
    iLog(strmsgSuffix + f"Nifty change points at market open = {nifty_change_points} and OTM strikes are CE: {ts_ce} and PE: {ts_pe}",True)

    # ltp_data = kite.ltp(["NFO:"+ts_ce, "NFO:"+ts_pe])
    ltp_data = kite.quote(["NFO:"+ts_ce, "NFO:"+ts_pe])
    ltp_ce, ltp_pe = ltp_data["NFO:"+ts_ce]['last_price'], ltp_data["NFO:"+ts_pe]['last_price']

    # Get circuit limits for the strikes to be traded and accordingly place orders within the limits 
    lower_circuit_limit_ce, upper_circuit_limit_ce = ltp_data["NFO:"+ts_ce]['lower_circuit_limit'], ltp_data["NFO:"+ts_ce]['upper_circuit_limit']
    lower_circuit_limit_pe, upper_circuit_limit_pe = ltp_data["NFO:"+ts_pe]['lower_circuit_limit'], ltp_data["NFO:"+ts_pe]['upper_circuit_limit']

    ce_pe_both = "BOTH"
    # -- For Gap up scenarios
    if nifty_change_points>= 0 and nifty_change_points<=100:  
        delta_points = abs(nifty_change_points)*0.4
        ltp_ce1 = round(ltp_ce + delta_points)
        ltp_pe1 = round(ltp_pe - delta_points)
        ce_pe_both = "BOTH"
    elif nifty_change_points >100 and nifty_change_points<=200:
        delta_points = abs(nifty_change_points)*0.5
        ltp_ce1 = round(ltp_ce + delta_points)
        ltp_pe1 = round(ltp_pe - delta_points)
        ce_pe_both = "CE"
    elif nifty_change_points >200:
        delta_points = abs(nifty_change_points)*0.6
        ltp_ce1 = round(ltp_ce + delta_points)
        if upper_circuit_limit_ce > ltp_ce1: ltp_ce1 = upper_circuit_limit_ce - 5
        ltp_pe1 = round(ltp_pe - delta_points)
        ce_pe_both = "CE"

    # -- For Gap down scenarios
    elif nifty_change_points< 0 and nifty_change_points>=-100:
        delta_points = abs(nifty_change_points)*0.4
        ltp_ce1 = round(ltp_ce - delta_points)
        ltp_pe1 = round(ltp_pe + delta_points)
        ce_pe_both = "CE" 
    elif nifty_change_points <-100 and nifty_change_points>=-200:
        delta_points = abs(nifty_change_points)*0.5
        ltp_ce1 = round(ltp_ce - delta_points)
        ltp_pe1 = round(ltp_pe + delta_points)
        ce_pe_both = "PE"   
    elif nifty_change_points <-200:
        delta_points = abs(nifty_change_points)*0.6
        ltp_ce1 = round(ltp_ce - delta_points)
        ltp_pe1 = round(ltp_pe + delta_points)
        if upper_circuit_limit_pe > ltp_pe1: ltp_pe1 = upper_circuit_limit_pe - 5
        ce_pe_both = "PE"


    iLog(strmsgSuffix + f"delta_points = {delta_points} ltp_ce = {ltp_ce}, ltp_pe = {ltp_pe} ltp_ce1 = {ltp_ce1}, ltp_pe1 = {ltp_pe1}, upper_circuit_limit_ce = {upper_circuit_limit_ce}, upper_circuit_limit_pe = {upper_circuit_limit_pe}",True)

    # Run only in premarket window
    if int(datetime.datetime.now().strftime("%H%M")) < 910:
        # Run in parallel for all users who have enabled market open orders
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(kite_users)) as executor:
            futures = {executor.submit(premarket_orders, kiteuser,ts_ce, ts_pe,ltp_ce1,ltp_pe1,ce_pe_both): kiteuser for kiteuser in mkt_opn_orders_enabled_users}
            for future in concurrent.futures.as_completed(futures):
                kiteuser = futures[future]
                try:
                    future.result()
                except Exception as e:
                    iLog(f"[{kiteuser['userid_masked']}]| Exception '{e}' occured while processing market_open_orders() in parallel.", True)
else:
    _, nifty_change_points = get_nifty_price_change()
    iLog(strmsgSuffix + f"Market-Open Orders are disabled as per settings or premarket window has passed.",True)
    iLog(strmsgSuffix + f"Nifty change points at market open = {nifty_change_points} and OTM strikes are CE: None and PE: None")


# Wait till market opens
iLog(strmsgSuffix + f"Waiting for market to open...",True)
while int(datetime.datetime.now().strftime("%H%M%S")) <= 91459:
    time.sleep(2)


# Check current time
cur_HHMM = int(datetime.datetime.now().strftime("%H%M"))
last_stratgy1_triggered = last_stratgy2_triggered = cur_HHMM

nxt_1min = time.time() + 60
nxt_2min = time.time() + (2 * 60) 
nxt_5min = time.time() + (5 * 60)
nxt_1hr = time.time() + (60 * 60)


# Process as per start and end of market timing
while cur_HHMM >= 915 and cur_HHMM < 1541:

    # Get Volatility index
    # india_vix = kite.ltp('NSE:INDIA VIX')['NSE:INDIA VIX']['last_price']
    # iLog(strmsgSuffix + f"India VIX : {kite.ltp('NSE:INDIA VIX')['NSE:INDIA VIX']['last_price']}")

    t1 = time.time()

    # Run Strategy1 (Far OTM Strangle) on DTE1 and DTE0
    if stratgy1_entry_time==cur_HHMM and last_stratgy1_triggered != cur_HHMM:
        iLog(strmsgSuffix + f"Triggering Strategy1 - Far OTM Strangle",True,True)
        strategy1()
        last_stratgy1_triggered = cur_HHMM

    # Bear Call Spread
    if str(dow) in nifty_call_sprd_dow and stratgy2_entry_time==cur_HHMM and last_stratgy2_triggered != cur_HHMM:
        iLog(strmsgSuffix + f"Triggering Strategy2 - Bear Call Spread",True,True)
        place_NSE_call_spread_wrapper()
        last_stratgy2_triggered = cur_HHMM
    
    # Expiry Spike Strategy
    if expiry_spike_strategy_enabled_global == 1 and (curr_expiry_date == datetime.date.today() or curr_expiry_date_BFO == datetime.date.today()) and cur_HHMM== expiry_spike_strategy_time :   #1420
        expiry_spike_strategy_enabled_global = 0   # To ensure that this strategy runs only once in the day at 2:20 PM on expiry day 
        if curr_expiry_date == datetime.date.today():
            iLog(strmsgSuffix + f"Today is Nifty Expiry. Running Expiry Spike Strategy for Nifty.",True,True)
            expiry_spike_strategy("NIFTY")
        elif curr_expiry_date_BFO == datetime.date.today():
            iLog(strmsgSuffix + f"Today is Sensex Expiry. Running Expiry Spike Strategy for Sensex.",True,True) 
            expiry_spike_strategy("SENSEX")
        


    # Run EOD profit booking / Squareoff
    if eod_process_time==cur_HHMM and auto_profit_booking_global==1:
        if book_profit_eod_processed == 0 :
            # Book profit at eod or loss in case expiry
            for kiteuser in kite_users:
                book_profit_eod(kiteuser)

            book_profit_eod_processed = 1
        eod_process_time = 0

    # Run book_profit
    if cur_HHMM > 916:
        # Run book_profit in parallel for all kiteusers
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(kite_users)) as executor:
            futures = {executor.submit(book_profit, kiteuser): kiteuser for kiteuser in kite_users_all}
            for future in concurrent.futures.as_completed(futures):
                kiteuser = futures[future]
                try:
                    future.result()
                except Exception as e:
                    iLog(f"[{kiteuser['userid_masked']}]| Exception '{e}' occured while processing book_profit_or_loss(kiteuser) in parallel.", True)



    # Find processing time and Log only if processing takes more than 2 seconds
    t2 = time.time() - t1
    if t2 > 2.0: 
        iLog(strmsgSuffix + f"Alert! Increased Processing time(secs) = {t2:.2f}",True)


    # Get the realtime config information every min
    if time.time()>nxt_1min: 
        nxt_1min = time.time() + 60
        # iLog(strmsgSuffix + "In 1 mins block")
        get_realtime_config()
    

    # Fetch Nifty advance and decline data every 2 mins which will be used for the decision making in the strategies
    if time.time()>nxt_2min: 
        nxt_2min = time.time() + (2 * 60)
        # iLog(strmsgSuffix + "In 2 mins block")


    # Print MTM for each user every 5 mins
    if time.time()>nxt_5min:
        nxt_5min = time.time() + (5 * 60)
        # iLog(strmsgSuffix + "In 5 mins block")
        
        for kiteuser in kite_users_all:
            df_pos = get_positions(kiteuser)
            iLog( f"[{kiteuser['userid_masked']}]| mtm = {round(sum(df_pos.mtm),2)} Realised = {round(sum(df_pos.realised),2)} net_position = {sum(abs(df_pos.quantity))}",sendTeleMsg=True) 

    # Adjust options orders on expiry of nifty and sensex uptill 1:30 PM
    if time.time()>nxt_1hr:
        nxt_1hr = time.time() + (60 * 60)
        # iLog(strmsgSuffix + "In 1 hr block")

        if (curr_expiry_date == datetime.date.today() or curr_expiry_date_BFO == datetime.date.today()) and (cur_HHMM > stratgy1_entry_time and  cur_HHMM < 1330):  # Do not adjust orders after 1:30 PM
            adjust_orders()

    time.sleep(interval_seconds)   # Process the loop after every n seconds
    cur_HHMM = int(datetime.datetime.now().strftime("%H%M"))

    # Detect Gamma Blast on Nifty Expiry
    if flg_gamma_blast_nifty and cur_HHMM >= gamma_start_time:
    # if curr_expiry_date == datetime.date.today() and gamma_blast_enabled == 1 and cur_HHMM >= gamma_start_time:
        check_gamma_blast("NIFTY")

    # Detect Gamma Blast on Sensex Expiry
    if flg_gamma_blast_sensex and cur_HHMM >= gamma_start_time:
        check_gamma_blast("SENSEX")




    # End of While loop .. algo activities


#----------------------------------------------------------------------------------------
backup_algo_tradingsymbols_snapshot()

# Print final MTM and Positions for each user
for kiteuser in kite_users_all:
    try:
        df_pos = get_positions(kiteuser)
        # Claude code
        positions = kiteuser["kite_object"].positions()["net"]
        realised_pnl = calculate_realised_pnl(positions)
        iLog(f"[{kiteuser['userid_masked']}]| Total MTM: {round(sum(df_pos.mtm),2)} Todays P\\L: {round(realised_pnl,2)} \nPositions:\n {df_pos[['tradingsymbol', 'quantity', 'mtm']]}",True,True)
    except Exception as e:
        iLog(f"[{kiteuser['userid_masked']}]| Exception '{e}' occured while fetching final positions and MTM.", True, True)

if dow==delete_old_log_files_dow:  # Monday
    delete_old_log_files(log_dir="./log", days=delete_old_log_files_days)  # Delete old log files every monday for the last 30 days



iLog(strmsgSuffix + f"====== End of Algo ====== @ {datetime.datetime.now()}",True,True)

iLog(strmsgSuffix + f"Sending Final Log file : {LOG_FILE}",True )
url = f"https://api.telegram.org/"+strBotToken+"/sendDocument"
with open(LOG_FILE, "rb") as f:
    res=requests.post(url, data={"chat_id": strChatID}, files={"document": f})
    print(res.status_code, res.reason, res.text)
