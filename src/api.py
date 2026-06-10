import os
import json
import time
import threading
import pandas as pd
import streamlit as st
from jugaad_data.nse import NSELive

# ==========================================
# CONSTANTS & CONFIG
# ==========================================
INDEX_CONFIG = {
    "NIFTY": {"lot": 75, "step": 50},
    "BANKNIFTY": {"lot": 15, "step": 100},
    "FINNIFTY": {"lot": 25, "step": 50},
    "MIDCPNIFTY": {"lot": 50, "step": 25}
}

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR)

# Track the last update time to avoid constant threads
_last_update_time = 0
_update_lock = threading.Lock()

def _download_and_save_chain(symbol):
    """Internal function to download and save the JSON for a specific symbol."""
    try:
        n = NSELive()
        data = n.index_option_chain(symbol)
        if data and 'records' in data:
            file_path = os.path.join(DATA_DIR, f"{symbol}_option_chain.json")
            with open(file_path, "w") as f:
                json.dump(data['records'], f)
            print(f"[{time.strftime('%H:%M:%S')}] Saved fresh data for {symbol}")
            return True
    except Exception as e:
        print(f"Error downloading {symbol} data: {e}")
    return False

def _background_updater():
    """Function to run in a background thread to update all symbols."""
    symbols = ["NIFTY", "BANKNIFTY", "FINNIFTY"]
    for sym in symbols:
        _download_and_save_chain(sym)
        time.sleep(2) # Stagger requests to avoid NSE blocking

def trigger_background_update():
    """Triggers a background update if data is older than 3 minutes (180 seconds)."""
    global _last_update_time
    current_time = time.time()
    
    with _update_lock:
        if current_time - _last_update_time > 180:
            _last_update_time = current_time
            # Start a background thread to do the fetching
            thread = threading.Thread(target=_background_updater, daemon=True)
            thread.start()

def load_local_option_chain(symbol="NIFTY"):
    """Loads the option chain from the local JSON file."""
    file_path = os.path.join(DATA_DIR, f"{symbol}_option_chain.json")
    
    # Trigger a background update (it will only run if > 3 mins have passed)
    trigger_background_update()
    
    if os.path.exists(file_path):
        try:
            with open(file_path, "r") as f:
                return json.load(f)
        except json.JSONDecodeError:
            print(f"Error reading local file for {symbol}. It might be corrupted.")
            return None
    else:
        # If file doesn't exist, try to download synchronously once
        print(f"Local file for {symbol} not found. Attempting initial download...")
        if _download_and_save_chain(symbol):
            with open(file_path, "r") as f:
                return json.load(f)
        return None

# Override the original fetch function to use the local file system
@st.cache_data(ttl=15, show_spinner=False)
def fetch_nse_option_chain(symbol="NIFTY"):
    return load_local_option_chain(symbol)

def get_live_display_chain(symbol, selected_expiry=None):
    """
    Processes the raw NSE records into a DataFrame suitable for display,
    extracting unique expiries and filtering by strike range.
    """
    records = fetch_nse_option_chain(symbol)
    if not records or 'data' not in records:
        return pd.DataFrame(), 0.0, []

    spot = records.get('underlyingValue', 0.0)
    data = records.get('data', [])

    # Extract unique expiry dates reliably
    unique_dates = []
    for row in data:
        ce = row.get('CE') or {}
        pe = row.get('PE') or {}
        possible_dates = [row.get('expiryDate'), ce.get('expiryDate'), pe.get('expiryDate')]
        for d in possible_dates:
            if d:
                clean_d = str(d).strip()
                if clean_d and clean_d not in unique_dates:
                    unique_dates.append(clean_d)

    try:
        expiry_dates = sorted(unique_dates, key=lambda x: pd.to_datetime(x, dayfirst=True))
    except Exception:
        expiry_dates = unique_dates

    if not selected_expiry and expiry_dates:
        selected_expiry = expiry_dates[0]

    step = INDEX_CONFIG.get(symbol, {"step": 50})["step"]
    nearest_strike = int(round(spot / step) * step) if spot > 0 else 0
    lower = nearest_strike - (step * 30)
    upper = nearest_strike + (step * 30)
    display_data = []
    
    # Ensure safe comparison
    target_exp = str(selected_expiry).strip().lower() if selected_expiry else ""

    for row in data:
        ce = row.get('CE') or {}
        pe = row.get('PE') or {}
        row_dates = [
            str(row.get('expiryDate', '')).strip().lower(),
            str(ce.get('expiryDate', '')).strip().lower(),
            str(pe.get('expiryDate', '')).strip().lower()
        ]

        if target_exp in row_dates:
            try:
                strike = float(row.get('strikePrice', 0))
            except (ValueError, TypeError):
                continue
            
            # Filter by strike range around spot
            if spot == 0 or (lower <= strike <= upper):
                display_data.append({
                    "CE OI": int(ce.get('openInterest', 0) or 0),
                    "CE Chg": int(ce.get('changeinOpenInterest', 0) or 0),
                    "CE LTP": float(ce.get('lastPrice', 0.0) or 0.0),
                    "STRIKE": int(strike),
                    "PE LTP": float(pe.get('lastPrice', 0.0) or 0.0),
                    "PE Chg": int(pe.get('changeinOpenInterest', 0) or 0),
                    "PE OI": int(pe.get('openInterest', 0) or 0)
                })

    df = pd.DataFrame(display_data)
    return df, spot, expiry_dates

def get_ltp_from_chain(chain_data, strike, opt_type):
    """Extracts the Last Traded Price for a specific strike and option type."""
    if not chain_data: 
        return None
    for record in chain_data:
        # Crucial fix: Ensure strike is compared as a float to handle '23400' vs '23400.0' issues
        try:
            record_strike = float(record.get('strikePrice'))
            target_strike = float(strike)
        except (ValueError, TypeError):
            continue
            
        if record_strike == target_strike:
            if opt_type == "CE" and "CE" in record:
                return record['CE'].get('lastPrice')
            elif opt_type == "PE" and "PE" in record:
                return record['PE'].get('lastPrice')
    return None