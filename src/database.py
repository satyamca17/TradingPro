import sqlite3
import bcrypt
import json
from datetime import datetime

DB_FILE = 'options_terminal.db'
USERS_DB = 'users.db'

def init_db():
    """Initializes both the users DB and the options terminal DB"""
    # 1. Users DB
    conn = sqlite3.connect(USERS_DB, timeout=10)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL,
            pancard TEXT NOT NULL,
            password_hash TEXT NOT NULL
        );
    ''')
    # Use user_prefs to store JSON watchlists as per the "old code" logic
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_prefs (
            username TEXT PRIMARY KEY,
            watchlists TEXT
        );
    ''')
    conn.commit()
    conn.close()

    # 2. Options Terminal DB
    conn_terminal = sqlite3.connect(DB_FILE)
    c_terminal = conn_terminal.cursor()
    c_terminal.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password_hash TEXT,
            capital REAL DEFAULT 450000.0,
            realized_pnl REAL DEFAULT 0.0
        )
    ''')
    c_terminal.execute('''
        CREATE TABLE IF NOT EXISTS portfolio (
            id TEXT PRIMARY KEY,
            username TEXT,
            action TEXT,
            strike INTEGER,
            opt_type TEXT,
            entry_price REAL,
            target REAL,
            sl REAL,
            quantity INTEGER,
            live_ltp REAL,
            pnl REAL,
            FOREIGN KEY(username) REFERENCES users(username)
        )
    ''')
    c_terminal.execute('''
        CREATE TABLE IF NOT EXISTS trade_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            time_closed TEXT,
            action TEXT,
            contract TEXT,
            qty INTEGER,
            entry_price REAL,
            exit_price REAL,
            pnl REAL,
            reason TEXT,
            FOREIGN KEY(username) REFERENCES users(username)
        )
    ''')
    conn_terminal.commit()
    conn_terminal.close()


def create_user(username, email, phone, pancard, password):
    conn = sqlite3.connect(USERS_DB)
    cursor = conn.cursor()
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    try:
        cursor.execute(
            "INSERT INTO users (username, email, phone, pancard, password_hash) VALUES (?, ?, ?, ?, ?)",
            (username, email, phone, pancard, password_hash)
        )
        conn.commit()
        
        # Initialize default empty watchlists for new user
        default_wl = json.dumps({"Watchlist 1": [], "Watchlist 2": [], "Watchlist 3": []})
        cursor.execute(
            "INSERT INTO user_prefs (username, watchlists) VALUES (?, ?)",
            (username, default_wl)
        )
        conn.commit()
        
        return True, "Signup successful! You can now log in."
    except sqlite3.IntegrityError as e:
        error_msg = str(e)
        if "username" in error_msg:
            return False, "Username already exists."
        elif "email" in error_msg:
            return False, "Email address is already registered."
        else:
            return False, "Username or Email already exists."
    finally:
        conn.close()


def verify_user(username, password):
    conn = sqlite3.connect(USERS_DB)
    cursor = conn.cursor()
    cursor.execute("SELECT password_hash FROM users WHERE username = ?", (username,))
    row = cursor.fetchone()
    conn.close()
    if row:
        stored_hash = row[0]
        return bcrypt.checkpw(password.encode('utf-8'), stored_hash)
    return False


def upsert_position(username, pos):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''
        INSERT INTO portfolio (id, username, action, strike, opt_type, entry_price, target, sl, quantity, live_ltp, pnl)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            action=excluded.action,
            strike=excluded.strike,
            opt_type=excluded.opt_type,
            entry_price=excluded.entry_price,
            target=excluded.target,
            sl=excluded.sl,
            quantity=excluded.quantity,
            live_ltp=excluded.live_ltp,
            pnl=excluded.pnl
    ''', (
        pos['ID'], username, pos['Action'], pos['Strike'], pos['OptType'], pos['Entry Price'], pos['Target'], pos['SL'],
        pos['Quantity'], pos['Live LTP'], pos['P&L']))
    conn.commit()
    conn.close()


def delete_position(pos_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM portfolio WHERE id=?", (pos_id,))
    conn.commit()
    conn.close()


def insert_trade_history(username, action, contract, qty, entry_price, exit_price, pnl, reason):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute('''
        INSERT INTO trade_history (username, time_closed, action, contract, qty, entry_price, exit_price, pnl, reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (username, time_str, action, contract, qty, entry_price, exit_price, pnl, reason))
    c.execute("UPDATE users SET realized_pnl = realized_pnl + ? WHERE username = ?", (pnl, username))
    conn.commit()
    conn.close()


def save_watchlists(username, watchlists_dict):
    """Saves the user's current JSON watchlists to the user_prefs table in USERS_DB."""
    conn = sqlite3.connect(USERS_DB, timeout=10)
    cursor = conn.cursor()
    wl_json = json.dumps(watchlists_dict)

    cursor.execute('''
        INSERT INTO user_prefs (username, watchlists) VALUES (?, ?)
        ON CONFLICT(username) DO UPDATE SET watchlists = excluded.watchlists
    ''', (username, wl_json))
    conn.commit()
    conn.close()


def load_user_data(username):
    # 1. Load User Prefs (Watchlists) from USERS_DB
    conn_users = sqlite3.connect(USERS_DB)
    conn_users.row_factory = sqlite3.Row
    c_users = conn_users.cursor()
    
    c_users.execute("SELECT watchlists FROM user_prefs WHERE username=?", (username,))
    pref_row = c_users.fetchone()
    
    if pref_row and pref_row['watchlists']:
        watchlists = json.loads(pref_row['watchlists'])
    else:
        watchlists = {"Watchlist 1": [], "Watchlist 2": [], "Watchlist 3": []}
        
    conn_users.close()

    # 2. Load Portfolio and History from Terminal DB
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("SELECT * FROM portfolio WHERE username=?", (username,))
    portfolio_rows = c.fetchall()
    portfolio = []
    for r in portfolio_rows:
        portfolio.append({
            "ID": r["id"], "Action": r["action"], "Strike": r["strike"], "OptType": r["opt_type"],
            "Entry Price": r["entry_price"], "Target": r["target"], "SL": r["sl"],
            "Quantity": r["quantity"], "Live LTP": r["live_ltp"], "P&L": r["pnl"]
        })

    c.execute("SELECT * FROM trade_history WHERE username=? ORDER BY id DESC", (username,))
    hist_rows = c.fetchall()
    history = []
    for r in hist_rows:
        history.append({
            "Time Closed": r["time_closed"], "Action": r["action"], "Type": r["contract"], "Qty": r["qty"],
            "Entry Price": r["entry_price"], "Exit Price": r["exit_price"], "P&L": r["pnl"], "Reason": r["reason"]
        })

    c.execute("SELECT realized_pnl FROM users WHERE username=?", (username,))
    user_row = c.fetchone()
    realized_pnl = user_row["realized_pnl"] if user_row else 0.0

    conn.close()
    
    return portfolio, history, realized_pnl, watchlists