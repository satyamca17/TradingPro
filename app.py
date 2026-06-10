import streamlit as st
import os
from src.database import init_db
from src.ui.auth import render_auth_page
from src.ui.terminal import render_pro_terminal


def load_css():
    # Use absolute path to ensure style.css is found regardless of where you run it from
    css_path = os.path.join(os.path.dirname(__file__), "style.css")
    if os.path.exists(css_path):
        with open(css_path) as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)


# Set page config here so it applies to the whole app layout
st.set_page_config(page_title="Options Pro", page_icon="📈", layout="wide")
load_css()
init_db()

# Initialize session state for authentication
if 'authenticated' not in st.session_state:
    st.session_state.authenticated = False

# The Gatekeeper: Route the user based on their session state
if not st.session_state.authenticated:
    render_auth_page()
else:
    render_pro_terminal()