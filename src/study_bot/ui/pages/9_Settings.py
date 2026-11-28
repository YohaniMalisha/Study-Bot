"""Account settings: update Groq API key and change password."""

import time

import streamlit as st

from study_bot.ui.auth import needs_auth, needs_groq_key
from study_bot.ui.layout import inject_style, page_header
from study_bot.users import get_user_store

st.set_page_config(page_title="Settings — Study Hunter", page_icon="⚙️", layout="wide")
inject_style()

if needs_auth():
    st.warning("Please sign in first.")
    st.stop()

page_header("⚙️", "Settings", "Manage your API key and account")

store = get_user_store()
user_id: str = st.session_state.user_id

# ── Groq API key ──────────────────────────────────────────────────────────────
st.markdown("### 🔑 Groq API key")

current_key: str = st.session_state.get("groq_api_key", "")
if current_key:
    st.success(f"Key saved: `{current_key[:8]}…` (ends `…{current_key[-4:]}`)", icon="✅")
else:
    st.warning("No Groq key set yet — you need one to use the AI features.", icon="⚠️")

with st.form("update_groq_key"):
    new_key = st.text_input(
        "New Groq API key",
        placeholder="gsk_...",
        type="password",
        help="Get a free key at console.groq.com",
    )
    save_key = st.form_submit_button("Save key", type="primary")

if save_key:
    key = new_key.strip()
    if not key.startswith("gsk_") or len(key) < 20:
        st.error("That doesn't look like a valid Groq key (should start with `gsk_`).")
    else:
        store.save_groq_key(user_id, key)
        st.session_state.groq_api_key = key
        st.success("Key updated!")
        time.sleep(0.5)
        st.rerun()

st.divider()

# ── Change password ───────────────────────────────────────────────────────────
st.markdown("### 🔒 Change password")

with st.form("change_password"):
    old_pwd  = st.text_input("Current password", type="password")
    new_pwd  = st.text_input("New password", type="password", placeholder="at least 8 characters")
    new_pwd2 = st.text_input("Confirm new password", type="password")
    change_btn = st.form_submit_button("Change password", type="primary")

if change_btn:
    username: str = st.session_state.get("username", "")
    user = store.authenticate(username, old_pwd)
    if not user:
        st.error("Current password is incorrect.")
    elif len(new_pwd) < 8:
        st.error("New password must be at least 8 characters.")
    elif new_pwd != new_pwd2:
        st.error("New passwords don't match.")
    else:
        store.update_password(user_id, new_pwd)
        st.success("Password changed successfully!")

st.divider()

# ── Danger zone ───────────────────────────────────────────────────────────────
st.markdown("### ℹ️ Account info")
st.markdown(f"**Username:** {st.session_state.get('username', '')}")
st.caption("Contact the administrator to delete your account.")
