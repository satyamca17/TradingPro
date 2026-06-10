import streamlit as st
import uuid
from datetime import datetime
from src.database import upsert_position, delete_position, insert_trade_history

def add_or_average_position(action, strike, opt_type, entry_price, target, sl, quantity, live_ltp):
    username = st.session_state.get('username', 'guest')
    opposite_action = "Sell" if action == "Buy" else "Buy"

    # 1. Check for opposite position (Square off)
    opposite_pos = next((p for p in st.session_state.portfolio if
                         p['Action'] == opposite_action and p['Strike'] == strike and p['OptType'] == opt_type), None)

    if opposite_pos:
        if quantity <= opposite_pos['Quantity']:
            close_position(opposite_pos['ID'], entry_price, reason="Auto Square-off", qty_to_close=quantity)
            return
        else:
            remaining_qty = quantity - opposite_pos['Quantity']
            close_position(opposite_pos['ID'], entry_price, reason="Auto Square-off (Reversal)")
            quantity = remaining_qty

    # 2. Normal average or add logic
    existing_pos = next((p for p in st.session_state.portfolio if
                         p['Action'] == action and p['Strike'] == strike and p['OptType'] == opt_type), None)

    if existing_pos:
        old_qty = existing_pos['Quantity']
        old_price = existing_pos['Entry Price']
        new_qty = old_qty + quantity
        existing_pos['Quantity'] = new_qty
        existing_pos['Entry Price'] = ((old_qty * old_price) + (quantity * entry_price)) / new_qty
        if target > 0:
            existing_pos['Target'] = target
        if sl > 0:
            existing_pos['SL'] = sl
        existing_pos['Live LTP'] = live_ltp
        upsert_position(username, existing_pos)
    else:
        new_pos = {
            "ID": str(uuid.uuid4())[:8], "Action": action, "Strike": strike, "OptType": opt_type,
            "Entry Price": entry_price, "Target": target, "SL": sl, "Quantity": quantity,
            "Live LTP": live_ltp, "P&L": 0.0
        }
        st.session_state.portfolio.append(new_pos)
        upsert_position(username, new_pos)

def close_position(pos_id, exit_price, reason="Manual Square-off", qty_to_close=None):
    username = st.session_state.get('username', 'guest')
    pos = next((p for p in st.session_state.portfolio if p['ID'] == pos_id), None)

    if pos:
        close_qty = qty_to_close if qty_to_close is not None else pos['Quantity']
        if close_qty > pos['Quantity']:
            close_qty = pos['Quantity']

        final_pnl = (exit_price - pos['Entry Price']) * close_qty if pos['Action'] == "Buy" else \
            (pos['Entry Price'] - exit_price) * close_qty

        # Update Session State
        st.session_state.realized_pnl += final_pnl
        time_closed = datetime.now().strftime("%H:%M:%S")
        contract_name = f"{pos['Strike']} {pos['OptType']}"

        st.session_state.history.append({
            "Time Closed": time_closed, "Action": pos['Action'],
            "Type": contract_name, "Qty": close_qty,
            "Entry Price": round(pos['Entry Price'], 2), "Exit Price": round(exit_price, 2),
            "P&L": round(final_pnl, 2), "Reason": reason
        })

        # Add to Trade History Database
        insert_trade_history(username, pos['Action'], contract_name, close_qty, pos['Entry Price'], exit_price,
                             final_pnl, reason)

        # Handle full vs partial close
        if close_qty == pos['Quantity']:
            st.session_state.portfolio = [p for p in st.session_state.portfolio if p['ID'] != pos_id]
            st.session_state.pending_orders = [po for po in st.session_state.pending_orders if
                                               po.get('Pos_ID') != pos_id]
            delete_position(pos_id)
        else:
            pos['Quantity'] -= close_qty
            upsert_position(username, pos)