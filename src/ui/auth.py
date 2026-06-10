import streamlit as st
from src.database import create_user, verify_user

def render_login_page():
    st.markdown("<h1 style='text-align: center; color: #1f77b4;'>📈 Options Pro</h1>", unsafe_allow_html=True)

    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        with st.container(border=True):
            st.markdown("### 🔐 User Login")
            username = st.text_input("Username", key="login_user")
            password = st.text_input("Password", type="password", key="login_pass")

            if st.button("Authenticate", type="primary", use_container_width=True):
                if verify_user(username, password):
                    st.session_state.authenticated = True
                    st.session_state.username = username
                    st.success(f"Welcome back, {username}!")
                    st.rerun()
                else:
                    st.error("Invalid credentials.")

def render_signup_page():
    st.markdown("<h1 style='text-align: center; color: #1f77b4;'>📈 Options Pro</h1>", unsafe_allow_html=True)

    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        with st.container(border=True):
            st.markdown("### 📝 User Signup")
            username = st.text_input("Choose a Username", key="signup_user")
            email = st.text_input("Email Address", key="signup_email")
            phone = st.text_input("Phone Number", key="signup_phone")
            pancard = st.text_input("PAN Card Number", key="signup_pan").upper()
            password = st.text_input("Choose a Password", type="password", key="signup_pass")

            if st.button("Sign Up", type="primary", use_container_width=True):
                if not all([username, email, phone, pancard, password]):
                    st.error("All fields are required.")
                else:
                    success, message = create_user(username, email, phone, pancard, password)
                    if success:
                        st.success(message)
                    else:
                        st.error(message)

def render_auth_page():
    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        option = st.radio("Select Action", ["Login", "Signup"], horizontal=True, key="auth_action_radio")

    if option == "Login":
        render_login_page()
    else:
        render_signup_page()