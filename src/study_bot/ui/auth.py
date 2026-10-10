"""Optional app password (APP_PASSWORD), for when the app is reachable from other devices.

Kept deliberately simple: it runs on a private network (Wi-Fi or Tailscale), never the public
internet. The password is compared in constant time, and a failed attempt waits a second to
slow down guessing.
"""

import hmac
import time

import streamlit as st

from study_bot.ui import layout

_FAIL_DELAY_SECONDS = 1.0


def check_password(given: str, expected: str) -> bool:
    """Constant-time comparison (doesn't leak how many characters matched)."""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def require_password() -> None:
    """Show a login form and stop the page until the right password is entered."""
    expected = layout.get_container().settings.app_password.get_secret_value()
    if not expected or st.session_state.get("authenticated"):
        return

    st.markdown("## 📚 Study Bot")
    with st.form("login"):
        given = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Unlock", type="primary", width="stretch")
    if submitted:
        if check_password(given, expected):
            st.session_state.authenticated = True
            st.rerun()
        time.sleep(_FAIL_DELAY_SECONDS)
        st.error("Wrong password.")
    st.stop()
