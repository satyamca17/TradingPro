import streamlit as st
import pandas as pd
import uuid
import os
import plotly.graph_objects as go
from streamlit_autorefresh import st_autorefresh

from src.database import load_user_data, save_watchlists
from src.api import fetch_nse_option_chain, get_live_display_chain, get_ltp_from_chain, INDEX_CONFIG
from src.trading import add_or_average_position, close_position


def load_css():
    st.markdown("""
        <style>
        .stTabs [data-baseweb="tab-list"] { gap: 10px; }
        .stTabs [data-baseweb="tab"] {
            background-color: #f0f2f6; border-radius: 4px 4px 0px 0px; padding: 10px 20px;
        }
        .stTabs [aria-selected="true"] { background-color: #e0e2e6; font-weight: bold; }
        [data-testid="stMetricValue"] { font-size: 24px !important; }
        
        /* Custom styling for lot increment/decrement buttons to make them compact */
        .stButton>button {
            padding: 0.25rem 0.5rem;
            min-height: 2rem;
        }
        </style>
    """, unsafe_allow_html=True)


def quick_execute(action, strike, opt_type, ltp, qty, contract_name, lots_count):
    add_or_average_position(action, strike, opt_type, ltp, 0.0, 0.0, qty, ltp)
    icon = "🟢" if action == "Buy" else "🔴"
    st.toast(f"{icon} {action} {lots_count} Lot(s) of {contract_name} at Market!")
    st.session_state.main_nav_radio = "⚡ Trade Terminal"


def render_pro_terminal():
    # Fix the missing style.css by referencing it relative to this file's location
    css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "style.css")
    if os.path.exists(css_path):
        st.markdown('<style>' + open(css_path).read() + '</style>', unsafe_allow_html=True)

    if 'db_loaded' not in st.session_state:
        username = st.session_state.get('username', 'guest')
        port, hist, rpnl, wls = load_user_data(username)
        st.session_state.portfolio = port
        st.session_state.history = hist
        st.session_state.realized_pnl = rpnl

        # wls is already a dictionary in the correct format loaded from user_prefs JSON.
        if isinstance(wls, dict):
            st.session_state.watchlists = wls
        else:
            # Fallback if the database structure changed unexpectedly
            st.session_state.watchlists = {"Watchlist 1": [], "Watchlist 2": [], "Watchlist 3": []}
            
        st.session_state.db_loaded = True

    if 'pending_orders' not in st.session_state:
        st.session_state.pending_orders = []
    if 'exit_prompt_id' not in st.session_state:
        st.session_state.exit_prompt_id = None
    if 'edit_prompt_id' not in st.session_state:
        st.session_state.edit_prompt_id = None
    if 'capital' not in st.session_state:
        st.session_state.capital = 450000.0

    # Adjusted column widths to give the popover a bit more room to breathe
    h_col_title, h_col_user = st.columns([8.5, 1.5])
    with h_col_title:
        st.markdown("<h2 style='text-align: center; margin-bottom: 5px;'>📈 Options Pro Terminal</h2>",
                    unsafe_allow_html=True)

    with h_col_user:
        # Added a tiny bit of top margin to align it better vertically with the header
        st.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
        current_user = st.session_state.get('username', 'User').capitalize()
        # use_container_width=True combined with our CSS will make it a full rectangle
        with st.popover(f"👤 {current_user}", use_container_width=True):
            st.caption(f"Logged in as **{current_user}**")
            if st.button("🚪 Logout", type="primary", use_container_width=True):
                st.session_state.authenticated = False
                if 'db_loaded' in st.session_state:
                    del st.session_state['db_loaded']
                st.rerun()

    h_col1, h_col2, h_col3 = st.columns([1, 2, 1])
    with h_col2:
        page = st.radio("Navigation", ["📊 Market Watch", "⚡ Trade Terminal"], horizontal=True,
                        label_visibility="collapsed", key="main_nav_radio")
    with h_col3:
        st.write("")
        auto_refresh = st.checkbox("⏱️ Auto-Refresh (3 mins)", value=True)
        if auto_refresh:
            # Refresh UI every 180 seconds (3 mins)
            st_autorefresh(interval=180000, key="global_data_refresh")
            
            # Since auto-refresh is active, tell Streamlit cache to expire
            st.cache_data.clear()

    st.divider()

    if page == "📊 Market Watch":
        df_nifty, spot_nifty, exp_nifty = get_live_display_chain("NIFTY")
        df_bank, spot_bank, exp_bank = get_live_display_chain("BANKNIFTY")
        df_fin, spot_fin, exp_fin = get_live_display_chain("FINNIFTY")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("NIFTY 50", f"{spot_nifty:.2f}")
        m2.metric("NIFTY BANK", f"{spot_bank:.2f}")
        m3.metric("NIFTY FINSRV", f"{spot_fin:.2f}")

        st.divider()
        col_wl, col_oc = st.columns([1.3, 1.7])

        with col_wl:
            st.markdown("### 📋 Watchlists")
            wl_names = list(st.session_state.watchlists.keys())
            if len(wl_names) < 5:
                with st.expander("➕ Create New Watchlist"):
                    new_wl_name = st.text_input("Watchlist Name", placeholder="E.g., BankNifty Expiry")
                    if st.button("Create"):
                        if new_wl_name and new_wl_name not in wl_names:
                            st.session_state.watchlists[new_wl_name] = []
                            save_watchlists(st.session_state.get('username', 'guest'), st.session_state.watchlists)
                            st.rerun()
                        elif new_wl_name in wl_names:
                            st.error("Watchlist name already exists.")

            if wl_names:
                tabs = st.tabs(wl_names)
                for idx, tab in enumerate(tabs):
                    current_wl = wl_names[idx]
                    with tab:
                        with st.container(border=True):
                            st.markdown(f"**Add to {current_wl}** (Max 50)")
                            c1, c2 = st.columns(2)
                            with c1:
                                add_sym = st.selectbox("Index", ["NIFTY", "BANKNIFTY", "FINNIFTY"],
                                                       key=f"sym_{current_wl}")
                            with c2:
                                step = INDEX_CONFIG[add_sym]["step"]
                                spot = spot_nifty if add_sym == "NIFTY" else (
                                    spot_bank if add_sym == "BANKNIFTY" else spot_fin)
                                nearest_strike = int(round(spot / step) * step) if spot > 0 else 24000
                                strike_list = list(
                                    range(nearest_strike - (step * 30), nearest_strike + (step * 31), step))
                                default_index = strike_list.index(
                                    nearest_strike) if nearest_strike in strike_list else 0
                                add_strike = st.selectbox("Strike", strike_list, index=default_index,
                                                          key=f"str_{current_wl}")

                            c3, c4 = st.columns([2, 1])
                            with c3:
                                add_type = st.radio("Type", ["CE", "PE"], horizontal=True, key=f"typ_{current_wl}")
                            with c4:
                                st.write("")
                                if st.button("Add", key=f"btn_add_{current_wl}", type="primary",
                                             use_container_width=True):
                                    if len(st.session_state.watchlists[current_wl]) < 50:
                                        contract_name = f"{add_sym} {add_strike} {add_type}"
                                        if not any(item["Contract"] == contract_name for item in
                                                   st.session_state.watchlists[current_wl]):
                                            st.session_state.watchlists[current_wl].append(
                                                {"Contract": contract_name, "LTP": 0.0})
                                            # Saving is bypassed for now as logic changed in DB
                                            st.rerun()
                                        else:
                                            st.toast("Contract already in watchlist!")
                                    else:
                                        st.error("Limit of 50 items reached.")

                        wl_items = st.session_state.watchlists[current_wl]
                        if wl_items:
                            # --- 1. EXPIRY AUTO-CLEANUP ---
                            cleaned_items = []
                            needs_save = False

                            for item in wl_items:
                                parts = item["Contract"].split(" ")
                                sym, strike, opt_type = parts[0], int(parts[1]), parts[2]
                                records = fetch_nse_option_chain(sym)

                                live_price = None
                                if records and 'data' in records:
                                    live_price = get_ltp_from_chain(records['data'], strike, opt_type)

                                if live_price is not None:
                                    item["LTP"] = live_price
                                    cleaned_items.append(item)
                                else:
                                    needs_save = True

                            if needs_save:
                                st.session_state.watchlists[current_wl] = cleaned_items
                                save_watchlists(st.session_state.get('username', 'guest'), st.session_state.watchlists)
                                st.toast("🧹 Cleaned up expired contracts from Watchlist.")
                                wl_items = cleaned_items

                            # --- 2. RENDER INTERACTIVE LIST ---
                            if wl_items:
                                st.markdown("---")
                                hc1, hc2, hc_lot, hc3, hc4 = st.columns([2.0, 1.0, 1.8, 1.0, 1.0])
                                hc1.markdown("**Contract**")
                                hc2.markdown("**LTP**")
                                hc_lot.markdown("**Lots**")
                                hc3.markdown("**Buy**")
                                hc4.markdown("**Sell**")
                                st.markdown("---")

                                for item_idx, item in enumerate(wl_items):
                                    cc1, cc2, cc_lot, cc3, cc4 = st.columns([2.0, 1.0, 1.8, 1.0, 1.0])

                                    cc1.markdown(f"<div style='margin-top: 10px;'>{item['Contract']}</div>",
                                                 unsafe_allow_html=True)
                                    cc2.markdown(f"<div style='margin-top: 10px;'>₹{item['LTP']:.2f}</div>",
                                                 unsafe_allow_html=True)

                                    parts = item["Contract"].split(" ")
                                    sym, strike, opt_type = parts[0], int(parts[1]), parts[2]
                                    lot_size = INDEX_CONFIG[sym]["lot"]

                                    # Lot Increment/Decrement Logic
                                    lot_key = f"lot_{current_wl}_{item_idx}"
                                    if lot_key not in st.session_state:
                                        st.session_state[lot_key] = 1

                                    # Render +/- and quantity in a compact row
                                    lc1, lc2, lc3 = cc_lot.columns([1, 1.2, 1])
                                    if lc1.button("➖", key=f"dec_{lot_key}"):
                                        if st.session_state[lot_key] > 1:
                                            st.session_state[lot_key] -= 1
                                            st.rerun()
                                            
                                    lc2.markdown(f"<div style='text-align: center; margin-top: 5px; font-weight: bold;'>{st.session_state[lot_key]}</div>", unsafe_allow_html=True)
                                    
                                    if lc3.button("➕", key=f"inc_{lot_key}"):
                                        st.session_state[lot_key] += 1
                                        st.rerun()

                                    num_lots = st.session_state[lot_key]
                                    trade_qty = num_lots * lot_size

                                    cc3.button("Buy", key=f"buy_{current_wl}_{item_idx}", type="primary",
                                               use_container_width=True, on_click=quick_execute,
                                               args=("Buy", strike, opt_type, item["LTP"], trade_qty, item['Contract'],
                                                     num_lots))

                                    cc4.button("Sell", key=f"sell_{current_wl}_{item_idx}",
                                               use_container_width=True, on_click=quick_execute,
                                               args=("Sell", strike, opt_type, item["LTP"], trade_qty, item['Contract'],
                                                     num_lots))
                                st.markdown("---")

                            if st.button("Clear Watchlist", key=f"clr_{current_wl}"):
                                st.session_state.watchlists[current_wl] = []
                                save_watchlists(st.session_state.get('username', 'guest'), st.session_state.watchlists)
                                st.rerun()
                        else:
                            st.info("Watchlist is empty. Add instruments above.")

            with col_oc:
                st.markdown("### 🔗 Live Option Chains")
                chain_tabs = st.tabs(["NIFTY", "BANKNIFTY", "FINNIFTY"])

                def highlight_strike(s):
                    return ['background-color: #2C2C2C; font-weight: bold; color: #E0E0E0' if s.name == 'STRIKE' else ''
                            for v in s]

                format_dict = {"CE OI": "{:,}", "CE Chg": "{:,}", "CE LTP": "{:.2f}", "PE LTP": "{:.2f}",
                               "PE Chg": "{:,}", "PE OI": "{:,}"}

                with chain_tabs[0]:
                    if exp_nifty:
                        sel_exp_nifty = st.selectbox("Expiry Date", exp_nifty, key="exp_nifty")
                        df_nifty_filtered, _, _ = get_live_display_chain("NIFTY", sel_exp_nifty)
                        if not df_nifty_filtered.empty:
                            st.dataframe(df_nifty_filtered.style.format(format_dict).apply(highlight_strike),
                                         width='stretch', height=430, hide_index=True)
                        else:
                            st.error("No NIFTY strikes found for this expiry.")
                with chain_tabs[1]:
                    if exp_bank:
                        sel_exp_bank = st.selectbox("Expiry Date", exp_bank, key="exp_bank")
                        df_bank_filtered, _, _ = get_live_display_chain("BANKNIFTY", sel_exp_bank)
                        if not df_bank_filtered.empty:
                            st.dataframe(df_bank_filtered.style.format(format_dict).apply(highlight_strike),
                                         width='stretch', height=430, hide_index=True)
                        else:
                            st.error("No BANKNIFTY strikes found for this expiry.")
                with chain_tabs[2]:
                    if exp_fin:
                        sel_exp_fin = st.selectbox("Expiry Date", exp_fin, key="exp_fin")
                        df_fin_filtered, _, _ = get_live_display_chain("FINNIFTY", sel_exp_fin)
                        if not df_fin_filtered.empty:
                            st.dataframe(df_fin_filtered.style.format(format_dict).apply(highlight_strike),
                                         width='stretch', height=430, hide_index=True)
                        else:
                            st.error("No FINNIFTY strikes found for this expiry.")

            if st.button("Manual Data Refresh"):
                st.cache_data.clear()
                st.rerun()

    elif page == "⚡ Trade Terminal":
        open_buy_premium = sum(
            p['Entry Price'] * p['Quantity'] for p in st.session_state.portfolio if p['Action'] == 'Buy')
        open_sell_premium = sum(
            p['Entry Price'] * p['Quantity'] for p in st.session_state.portfolio if p['Action'] == 'Sell')

        live_available_capital = (st.session_state.capital + st.session_state.realized_pnl - open_buy_premium +
                                  open_sell_premium)

        top_col1, top_col2, top_col3 = st.columns([3.5, 0.8, 0.8])

        with top_col2:
            st.markdown(
                f"<div style='text-align: right; margin-top: 5px;'>"
                f"<span style='font-size: 11px; font-weight: bold; color: #787b86; text-transform: uppercase;'>"
                f"Available Capital</span><br>"
                f"<span style='font-size: 16px; color: #2962ff; font-weight: bold;'>"
                f"₹{live_available_capital:,.2f}</span></div>",
                unsafe_allow_html=True)

        with top_col3:
            pnl_color = '#00FF00' if st.session_state.realized_pnl > 0 else (
                '#ff4b4b' if st.session_state.realized_pnl < 0 else '#787b86'
            )
            st.markdown(
                f"<div style='text-align: right; margin-top: 5px;'>"
                f"<span style='font-size: 11px; font-weight: bold; color: #787b86; text-transform: uppercase;'>"
                f"Realized P&L</span><br>"
                f"<span style='font-size: 16px; color: {pnl_color}; font-weight: bold;'>"
                f"₹{st.session_state.realized_pnl:,.2f}</span></div>",
                unsafe_allow_html=True)

        st.divider()
        col_order, col_portfolio = st.columns([1.6, 2.2])

        with col_order:
            st.markdown("#### 📝 Execute Trade")
            with st.container(border=True):
                exec_sym = st.selectbox("Index", ["NIFTY", "BANKNIFTY", "FINNIFTY"], key="exec_sym")

                records = fetch_nse_option_chain(exec_sym)
                tr_spot = records.get('underlyingValue', 24000.0) if records else 24000.0
                tr_step = INDEX_CONFIG[exec_sym]["step"]
                tr_lot = INDEX_CONFIG[exec_sym]["lot"]
                tr_nearest = int(round(tr_spot / tr_step) * tr_step)

                # Fetch expiries for the execute trade section dynamically
                expiries = records.get('expiryDates', []) if records else []
                if expiries:
                    exec_expiry = st.selectbox("Expiry Date", expiries, key="exec_expiry")
                else:
                    exec_expiry = None
                    st.warning("No expiries found.")

                c1, c2 = st.columns([1.2, 1])
                with c1:
                    strike_prices = list(range(tr_nearest - (tr_step * 30), tr_nearest + (tr_step * 31), tr_step))
                    default_index = strike_prices.index(tr_nearest) if tr_nearest in strike_prices else 0
                    selected_strike = st.selectbox("Strike Price", strike_prices, index=default_index)
                with c2:
                    option_type = st.radio("Type", ["CE", "PE"], horizontal=True)

                # --- Fetch and Display Current LTP ---
                current_ltp = None
                if records and selected_strike and option_type:
                    full_chain_data = records.get('data', [])
                    current_ltp = get_ltp_from_chain(full_chain_data, selected_strike, option_type)

                if current_ltp is not None:
                    st.markdown(f"<div style='font-size: 14px; font-weight: bold; margin-top: -10px; margin-bottom: 10px;'>LTP: ₹{current_ltp:.2f}</div>", unsafe_allow_html=True)
                else:
                    st.markdown("<div style='font-size: 14px; font-weight: bold; margin-top: -10px; margin-bottom: 10px; color: #FF6347;'>LTP: N/A</div>", unsafe_allow_html=True)
                # --- End Fetch and Display Current LTP ---

                c3, c4 = st.columns([1, 1.2])
                with c3:
                    trade_action = st.radio("Action", ["Buy", "Sell"], horizontal=True)
                with c4:
                    order_type = st.radio("Order", ["Market", "Limit"], horizontal=True)

                c5, c6 = st.columns(2)
                with c5:
                    lots = st.number_input(f"Lots ({tr_lot}x)", min_value=1, value=1, step=1)
                    quantity = lots * tr_lot
                with c6:
                    if order_type == "Limit":
                        entry_price = st.number_input("Limit (₹)", min_value=0.0, value=100.0, step=1.0)
                    else:
                        entry_price = 0.0
                        st.markdown(
                            "<div style='margin-top: 35px; color: gray; font-size: 14px;'>Market Order (Live)</div>",
                            unsafe_allow_html=True)

                c7, c8 = st.columns(2)
                with c7:
                    target_price = st.number_input("Target (0=None)", min_value=0.0, value=0.0, step=1.0)
                with c8:
                    sl_price = st.number_input("SL (0=None)", min_value=0.0, value=0.0, step=1.0)

                st.markdown(f"**Total Qty: {quantity}**")

                if st.button("⚡ Execute Trade", use_container_width=True, type="primary"):
                    if order_type == "Market":
                        st.cache_data.clear()
                        live_records = fetch_nse_option_chain(exec_sym)
                        
                        chain_data_only = live_records.get('data', []) if live_records else []
                        
                        live_price = get_ltp_from_chain(chain_data_only, selected_strike, option_type)

                        if live_price is not None:
                            add_or_average_position(trade_action, selected_strike, option_type, live_price,
                                                    target_price, sl_price, quantity, live_price)
                            st.success(
                                f"Executed {trade_action} at ₹{live_price}! (Averaged/Squared off if applicable)")
                        else:
                            st.error(f"Failed to fetch Market Price. Strike: {selected_strike}, Expiry: {exec_expiry}")
                            st.stop()
                    else:
                        st.session_state.pending_orders.append({
                            "ID": str(uuid.uuid4())[:8], "Pos_ID": None, "Type": "Entry", "Action": trade_action,
                            "Strike": selected_strike, "OptType": option_type, "Quantity": quantity,
                            "Limit Price": entry_price, "Target": target_price, "SL": sl_price,
                            "Expiry": exec_expiry
                        })
                        st.success(f"Pending Entry Limit placed at ₹{entry_price}!")

        with col_portfolio:
            records_nifty = fetch_nse_option_chain("NIFTY")
            chain_data = records_nifty.get('data', []) if records_nifty else None
            spot_price = records_nifty.get('underlyingValue', 0.0) if records_nifty else 0.0

            if chain_data and len(st.session_state.pending_orders) > 0:
                for po in st.session_state.pending_orders[:]:
                    # Filter chain_data by the stored expiry for the pending order
                    po_chain_data = chain_data
                    if po.get("Expiry"):
                        target_exp_po = str(po['Expiry']).strip().lower()
                        po_chain_data = []
                        for item in chain_data:
                            root_exp = str(item.get('expiryDate', '')).strip().lower()
                            ce_dict = item.get('CE')
                            ce_exp = str(ce_dict.get('expiryDate', '')).strip().lower() if isinstance(ce_dict, dict) else ""
                            pe_dict = item.get('PE')
                            pe_exp = str(pe_dict.get('expiryDate', '')).strip().lower() if isinstance(pe_dict, dict) else ""
                            
                            if target_exp_po in [root_exp, ce_exp, pe_exp]:
                                po_chain_data.append(item)

                    live_ltp = get_ltp_from_chain(po_chain_data, po['Strike'], po['OptType'])
                    if live_ltp is not None:
                        triggered = False
                        if po['Type'] == "Entry":
                            if po['Action'] == "Buy" and live_ltp <= po['Limit Price']:
                                triggered = True
                            elif po['Action'] == "Sell" and live_ltp >= po['Limit Price']:
                                triggered = True
                            if triggered:
                                add_or_average_position(po['Action'], po['Strike'], po['OptType'], po['Limit Price'],
                                                        po['Target'], po['SL'], po['Quantity'], live_ltp)
                                st.session_state.pending_orders.remove(po)
                                st.toast(f"✅ Limit {po['Action']} Executed at ₹{po['Limit Price']}")
                        elif po['Type'] == "Exit":
                            if po['Trigger'] == ">=" and live_ltp >= po['Limit Price']:
                                triggered = True
                            elif po['Trigger'] == "<=" and live_ltp <= po['Limit Price']:
                                triggered = True
                            if triggered:
                                pos_exists = any(p['ID'] == po['Pos_ID'] for p in st.session_state.portfolio)
                                if pos_exists:
                                    close_position(po['Pos_ID'], po['Limit Price'], "Limit Exit Executed",
                                                   qty_to_close=po['Quantity'])
                                    st.toast(f"✅ Limit Exit Executed at ₹{po['Limit Price']}")
                                if po in st.session_state.pending_orders:
                                    st.session_state.pending_orders.remove(po)

            tab1, tab2, tab3, tab4 = st.tabs(
                ["💼 Open Positions", "⏳ Pending Orders", "📜 Trade History", "📊 Expiry Payoff Chart"])

            with tab1:
                rc1, rc2 = st.columns([6, 1])
                with rc1:
                    st.markdown(f"#### **Live NIFTY 50 Spot:** `{spot_price}`")
                with rc2:
                    if st.button("🔄 Refresh", use_container_width=True):
                        st.cache_data.clear()
                        st.rerun()

                if len(st.session_state.portfolio) > 0 and chain_data:
                    total_unrealized_pnl = 0.0
                    trades_to_close = []

                    for pos in st.session_state.portfolio:
                        # Fetch correct chain based on symbol. Simplified here to NIFTY for display updates
                        live_ltp = get_ltp_from_chain(chain_data, pos['Strike'], pos['OptType'])
                        if live_ltp is not None:
                            pos['Live LTP'] = live_ltp
                            if pos['Action'] == "Buy":
                                pos['P&L'] = (live_ltp - pos['Entry Price']) * pos['Quantity']
                                if pos['Target'] > 0 and live_ltp >= pos['Target']:
                                    trades_to_close.append((pos['ID'], live_ltp, "Target Hit"))
                                elif pos['SL'] > 0 and live_ltp <= pos['SL']:
                                    trades_to_close.append((pos['ID'], live_ltp, "SL Hit"))
                            elif pos['Action'] == "Sell":
                                pos['P&L'] = (pos['Entry Price'] - live_ltp) * pos['Quantity']
                                if pos['Target'] > 0 and live_ltp <= pos['Target']:
                                    trades_to_close.append((pos['ID'], live_ltp, "Target Hit"))
                                elif pos['SL'] > 0 and live_ltp >= pos['SL']:
                                    trades_to_close.append((pos['ID'], live_ltp, "SL Hit"))
                            total_unrealized_pnl += pos['P&L']

                    for t_id, t_price, t_reason in trades_to_close:
                        close_position(t_id, t_price, t_reason)
                        st.warning(f"Auto-squared off trade ({t_reason}) at ₹{t_price}")
                        st.rerun()

                    if len(st.session_state.portfolio) > 0:
                        st.markdown("---")
                        h1, h2, h3, h4, h5, h6 = st.columns([1, 1.5, 1, 1, 1, 0.6])
                        h1.markdown("Action")
                        h2.markdown("Contract")
                        h3.markdown("Avg Price")
                        h4.markdown("Live")
                        h5.markdown("P&L")
                        h6.markdown("Exit")
                        
                        for pos in st.session_state.portfolio:
                            c1, c2, c3, c4, c5, c6 = st.columns([1, 1.5, 1, 1, 1, 0.6])
                            pnl_color = "#00FF00" if pos['P&L'] > 0 else "#FF0000" if pos['P&L'] < 0 else "gray"
                            c1.write(f"{pos['Action']}")

                            sym = "BANKNIFTY" if pos['Strike'] % 100 == 0 and pos['Strike'] % 50 != 0 else "NIFTY"
                            display_lots = int(pos['Quantity'] / INDEX_CONFIG[sym]["lot"])
                            c2.write(f"{display_lots} Lot(s) {pos['Strike']} {pos['OptType']}")

                            c3.write(f"₹{pos['Entry Price']:.2f}")
                            c4.write(f"₹{pos['Live LTP']:.2f}")
                            c5.markdown(f"<span style='color: {pnl_color}; font-size: 16px;'>₹{pos['P&L']:.2f}</span>",
                                        unsafe_allow_html=True)
                            if c6.button("🚪 Exit", key=f"btn_{pos['ID']}", use_container_width=True):
                                st.session_state.exit_prompt_id = pos['ID']
                                st.rerun()

                        if st.session_state.exit_prompt_id:
                            pos_to_exit = next(
                                (p for p in st.session_state.portfolio if p['ID'] == st.session_state.exit_prompt_id),
                                None)
                            if pos_to_exit:
                                st.markdown("---")
                                st.markdown(
                                    f"#### ⚙️ Close Position: {pos_to_exit['Action']} "
                                    f"{pos_to_exit['Quantity']}x {pos_to_exit['Strike']} {pos_to_exit['OptType']}")
                                e_c1, e_c2, e_c3, e_c4 = st.columns(4)

                                exit_sym = "BANKNIFTY" if pos_to_exit['Strike'] % 100 == 0 and pos_to_exit[
                                    'Strike'] % 50 != 0 else "NIFTY"
                                current_lots = int(pos_to_exit['Quantity'] / INDEX_CONFIG[exit_sym]["lot"])

                                with e_c1:
                                    exit_mode = st.radio("Order Type", ["Market", "Limit"], key="exit_mode")
                                with e_c2:
                                    exit_lots = st.number_input("Lots to Exit", min_value=1, max_value=current_lots,
                                                                value=current_lots, step=1)
                                with e_c3:
                                    if exit_mode == "Limit":
                                        exit_limit = st.number_input("Limit Price (₹)", min_value=0.0,
                                                                     value=float(pos_to_exit['Live LTP']), step=1.0)
                                    else:
                                        st.caption("Will execute immediately at Market.")
                                with e_c4:
                                    st.write("")
                                    st.write("")
                                    if st.button("✅ Confirm Exit", type="primary", use_container_width=True):
                                        qty_to_exit = exit_lots * INDEX_CONFIG[exit_sym]["lot"]
                                        if exit_mode == "Market":
                                            close_position(pos_to_exit['ID'], pos_to_exit['Live LTP'],
                                                           "Manual Market Exit", qty_to_close=qty_to_exit)
                                        else:
                                            trigger_dir = ">=" if exit_limit >= pos_to_exit['Live LTP'] else "<="
                                            st.session_state.pending_orders.append({
                                                "ID": str(uuid.uuid4())[:8], "Pos_ID": pos_to_exit['ID'],
                                                "Type": "Exit", "Action": "Close",
                                                "Strike": pos_to_exit['Strike'], "OptType": pos_to_exit['OptType'],
                                                "Quantity": qty_to_exit, "Limit Price": exit_limit,
                                                "Trigger": trigger_dir
                                            })
                                            st.toast(f"Pending Exit placed for {qty_to_exit} qty at ₹{exit_limit}")
                                        st.session_state.exit_prompt_id = None
                                        st.rerun()

                                    if st.button("❌ Cancel", key="cancel_exit_prompt", use_container_width=True):
                                        st.session_state.exit_prompt_id = None
                                        st.rerun()
                        st.markdown("---")

                        if total_unrealized_pnl > 0:
                            st.success(f"**🟢 Open P&L: +₹{total_unrealized_pnl:.2f}**")
                        elif total_unrealized_pnl < 0:
                            st.error(f"**🔴 Open P&L: -₹{abs(total_unrealized_pnl):.2f}**")
                        else:
                            st.info(f"**⚪ Open P&L: ₹{0.00:.2f}**") # Ensure consistent formatting
                else:
                    st.info("No active positions. Execute a trade to begin.")

            with tab2:
                if len(st.session_state.pending_orders) > 0:
                    h1, h2, h3, h4, h5, h6 = st.columns([1, 1.5, 1, 1.2, 0.8, 0.8])
                    h1.markdown("Type")
                    h2.markdown("Contract")
                    h3.markdown("Limit Price")
                    h4.markdown("Target / SL")
                    h5.markdown("Edit")
                    h6.markdown("Cancel")
                    st.markdown("---")
                    for po in st.session_state.pending_orders:
                        c1, c2, c3, c4, c5, c6 = st.columns([1, 1.5, 1, 1.2, 0.8, 0.8])
                        c1.write(f"{po['Type']} Limit")
                        c2.write(f"{po['Quantity']}x {po['Strike']} {po['OptType']}")
                        c3.write(f"₹{po['Limit Price']:.2f}")
                        c4.write(f"T: {po['Target']} / SL: {po['SL']}" if po['Type'] == "Entry" else "-")
                        if c5.button("✏️ Edit", key=f"edit_po_{po['ID']}", use_container_width=True):
                            st.session_state.edit_prompt_id = po['ID']
                            st.rerun()
                        if c6.button("❌ Cancel", key=f"cancel_po_{po['ID']}", use_container_width=True):
                            st.session_state.pending_orders.remove(po)
                            if st.session_state.edit_prompt_id == po['ID']:
                                st.session_state.edit_prompt_id = None
                            st.rerun()

                    st.markdown("---")
                    if st.session_state.edit_prompt_id:
                        po_to_edit = next((po for po in st.session_state.pending_orders if
                                           po['ID'] == st.session_state.edit_prompt_id), None)
                        if po_to_edit:
                            st.markdown(
                                f"#### ✏️ Modify Order: {po_to_edit['Type']} {po_to_edit['Quantity']}x "
                                f"{po_to_edit['Strike']} {po_to_edit['OptType']}")
                            e_c1, e_c2, e_c3 = st.columns(3)
                            with e_c1:
                                edit_mode = st.radio("Order Type", ["Limit", "Market"], key="edit_po_mode")
                            with e_c2:
                                if edit_mode == "Limit":
                                    new_limit = st.number_input("New Limit Price (₹)", min_value=0.0,
                                                                value=float(po_to_edit['Limit Price']), step=1.0)
                                else:
                                    st.caption("Will execute immediately at live Market price.")
                            with e_c3:
                                st.write("")
                                st.write("")
                                if st.button("✅ Confirm Update", type="primary", use_container_width=True):
                                    if edit_mode == "Limit":
                                        po_to_edit['Limit Price'] = new_limit
                                        st.toast(f"Pending Order updated to Limit ₹{new_limit}")
                                    else:
                                        # Note: A real app should use stored symbol/expiry
                                        live_price = get_ltp_from_chain(chain_data, po_to_edit['Strike'],
                                                                        po_to_edit['OptType']) if chain_data else None
                                        if live_price is not None:
                                            if po_to_edit['Type'] == "Entry":
                                                add_or_average_position(po_to_edit['Action'], po_to_edit['Strike'],
                                                                        po_to_edit['OptType'], live_price,
                                                                        po_to_edit['Target'], po_to_edit['SL'],
                                                                        po_to_edit['Quantity'], live_price)
                                                st.toast(f"✅ Entry executed at Market ₹{live_price}")
                                            elif po_to_edit['Type'] == "Exit":
                                                close_position(po_to_edit['Pos_ID'], live_price, "Market Edit Exit",
                                                               qty_to_close=po_to_edit['Quantity'])
                                                st.toast(f"✅ Exit executed at Market ₹{live_price}")
                                            st.session_state.pending_orders.remove(po_to_edit)
                                        else:
                                            st.error("Could not fetch Live Price for Market execution.")
                                    st.session_state.edit_prompt_id = None
                                    st.rerun()

                                if st.button("❌ Close Editor", use_container_width=True):
                                    st.session_state.edit_prompt_id = None
                                    st.rerun()
                else:
                    st.info("No pending orders.")
                    st.session_state.edit_prompt_id = None

            with tab3:
                if len(st.session_state.history) > 0:
                    hist_df = pd.DataFrame(st.session_state.history)
                    csv = hist_df.to_csv(index=False).encode('utf-8')
                    st.download_button("📥 Download CSV", data=csv, file_name="Trade_History.csv", mime="text/csv")

                    def color_pnl(val):
                        if val > 0:
                            return 'color: #00FF00; font-weight:bold;'
                        elif val < 0:
                            return 'color: #FF0000; font-weight:bold;'
                        else:
                            return ''

                    formatted_hist = hist_df.style.format({
                        "Entry Price": "₹{:.2f}", "Exit Price": "₹{:.2f}", "P&L": "₹{:.2f}"
                    }).map(color_pnl, subset=['P&L'])

                    st.dataframe(formatted_hist, width='stretch', hide_index=True)

                else:
                    st.info("No closed trades yet.")

            with tab4:
                if len(st.session_state.portfolio) > 0 and spot_price > 0:
                    spot_range = list(range(int(spot_price) - 1000, int(spot_price) + 1000, 50))
                    payoffs = []
                    for s in spot_range:
                        pnl_at_expiry = 0
                        for pos in st.session_state.portfolio:
                            strike = pos['Strike']
                            entry = pos['Entry Price']
                            qty = pos['Quantity']
                            val = max(0, s - strike) if pos['OptType'] == 'CE' else max(0, strike - s)
                            pnl_at_expiry += (val - entry) * qty if pos['Action'] == 'Buy' else (entry - val) * qty
                        payoffs.append(pnl_at_expiry)

                    fig = go.Figure()
                    fig.add_trace(go.Scatter(x=spot_range, y=payoffs, mode='lines', line=dict(color='red', width=3),
                                             fill='tozeroy', fillcolor='rgba(255, 0, 0, 0.1)'))
                    fig.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)',
                                      xaxis_title="Nifty Spot Price", yaxis_title="Profit / Loss (₹)",
                                      margin=dict(l=20, r=20, t=30, b=20), font=dict(color='white'),
                                      xaxis=dict(tickformat="d", gridcolor="rgba(255,255,255,0.2)"),
                                      yaxis=dict(tickformat="d", gridcolor="rgba(255,255,255,0.2)"))
                    fig.update_traces(
                        line=dict(color='cyan', width=3), fill='tozeroy', fillcolor='rgba(0,255,255,0.2)',
                        hovertemplate="<b>Nifty Spot: %{x}</b><br>Profit/Loss: ₹%{y:,.2f}<extra></extra>")
                    fig.add_hline(y=0, line_dash="dash", line_color="black")
                    st.plotly_chart(fig, use_container_width=True)

                    max_profit = max(payoffs)
                    max_loss = min(payoffs)
                    prof_text = "Unlimited" if (max_profit == payoffs[0] and payoffs[0] > payoffs[1]) or (
                            max_profit == payoffs[-1] and payoffs[-1] > payoffs[-2]) else f"₹{max_profit:,.2f}"
                    loss_text = "Unlimited" if (max_loss == payoffs[0] and payoffs[0] < payoffs[1]) or (
                            max_loss == payoffs[-1] and payoffs[-1] < payoffs[-2]) else f"₹{max_loss:,.2f}"

                    st.markdown("---")
                    m1, m2 = st.columns(2)
                    m1.success(f"**🟢 Max Profit:** {prof_text}")
                    m2.error(f"**🔴 Max Loss:** {loss_text}")
                    st.caption(
                        "Chart assumes positions are held to expiry day. "
                        "Max Profit/Loss are estimated based on a ±1000 point range.")
                else:
                    st.info("Execute trades and fetch live data to view your payoff chart.")