"""Lightweight shared-password gate.

This app is a single-workspace tool (one signer identity, one Gmail
connection, one signing cert) meant for one primary user plus occasional
non-concurrent access by one other person (e.g. an instructor) -- not a
multi-account system. A single shared password, checked on every page, is
enough to keep it off the open internet for anyone who doesn't have it,
without building out real user accounts.

If APP_PASSWORD isn't set, the gate is skipped entirely -- keeps local
development frictionless. Once deployed somewhere reachable from the
internet, set APP_PASSWORD so the gate is actually enforced.
"""

import hmac
import os

import streamlit as st


def require_login() -> None:
    password = os.environ.get("APP_PASSWORD")
    if not password:
        return  # no password configured -- local/dev use, gate skipped

    if st.session_state.get("_authenticated"):
        return

    st.title("🔒 Sign in")
    entered = st.text_input("Password", type="password")
    if st.button("Sign in", type="primary"):
        if hmac.compare_digest(entered, password):
            st.session_state["_authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    st.stop()
