import shutil
import traceback
from pathlib import Path

import streamlit as st

from core import gmail_signature
from core.auth import require_login
from core.settings_store import DATA_DIR, load_settings, save_settings

st.set_page_config(page_title="Settings", page_icon="⚙️", layout="wide")
require_login()
st.title("⚙️ Settings")

settings = load_settings()

TEMPLATES_DIR = DATA_DIR / "templates"
SIGNATURES_DIR = DATA_DIR / "signatures"
CERTS_DIR = DATA_DIR / "certs"
for d in (TEMPLATES_DIR, SIGNATURES_DIR, CERTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

st.header("Company & letterhead")
st.caption("Company name is set below, alongside the rest of your signer identity.")

st.caption(
    "Upload a letterhead .docx (with your header/footer/branding already set up in Word). "
    "New letters will be built on top of it so branding carries through automatically."
)
current_template = settings.get("letterhead_template_path", "")
if current_template and Path(current_template).exists():
    st.info(f"Current letterhead template: `{Path(current_template).name}`")
uploaded_template = st.file_uploader("Upload letterhead template (.docx)", type=["docx"])
if uploaded_template is not None:
    dest = TEMPLATES_DIR / uploaded_template.name
    with open(dest, "wb") as f:
        f.write(uploaded_template.getbuffer())
    settings["letterhead_template_path"] = str(dest)
    st.success(f"Saved letterhead template: {uploaded_template.name}")

st.divider()

st.header("Signer identity")
st.caption("Used to fill the signature block on drafted letters.")

st.subheader("Sign in with Google")
st.caption(
    "The easiest way to fill in your identity: sign in with your Google account and the app "
    "reads your Gmail signature and asks Claude to pull your name/title/department from it "
    "automatically."
)

if gmail_signature.is_connected():
    connected_email = settings.get("gmail_send_as_email", "")
    st.success(f"Connected{f' as {connected_email}' if connected_email else ''}.")
    gcol1, gcol2 = st.columns(2)
    with gcol1:
        if st.button("Re-sync from Gmail"):
            st.session_state["_gmail_action"] = "connect"
    with gcol2:
        if st.button("Disconnect / use a different account"):
            gmail_signature.disconnect()
            st.rerun()
elif not gmail_signature.is_configured():
    st.info(
        "One-time setup needed before you can sign in -- this is a Google requirement for any "
        "app that reads Gmail data, not something this app can skip. Takes about 2 minutes."
    )
    with st.expander("Set up Google sign-in (one-time)", expanded=True):
        st.markdown(
            "1. Open the [Google Cloud Credentials page](https://console.cloud.google.com/apis/credentials) "
            "(create a project first if you don't have one).\n"
            "2. **Create Credentials > OAuth client ID**, application type **Desktop app**. "
            "Download the resulting JSON file.\n"
            "3. Enable the **Gmail API** for that project: "
            "[APIs & Services > Library](https://console.cloud.google.com/apis/library/gmail.googleapis.com), "
            "click Enable.\n"
            "4. On the [OAuth consent screen](https://console.cloud.google.com/apis/credentials/consent), "
            "leave publishing status as **Testing** and add your own Gmail address under "
            "**Test users** (this avoids Google's app-verification review, which isn't needed "
            "for a personal/local tool like this one).\n"
            "5. Upload the JSON file you downloaded in step 2 below."
        )
        uploaded_creds = st.file_uploader("Upload your Google OAuth client JSON", type=["json"])
        if uploaded_creds is not None:
            gmail_signature.save_uploaded_credentials(uploaded_creds.getvalue())
            st.success("Saved. You can now sign in with Google below.")
            st.rerun()
else:
    if st.button("Sign in with Google", type="primary"):
        st.session_state["_gmail_action"] = "connect"

if st.session_state.get("_gmail_action") == "connect":
    st.session_state.pop("_gmail_action", None)
    try:
        with st.spinner("Opening Google sign-in in your browser -- complete sign-in there, then come back here..."):
            parsed = gmail_signature.connect_and_parse()

        settings["gmail_connected"] = True
        settings["gmail_send_as_email"] = parsed.send_as_email
        if parsed.name:
            st.session_state["signer_name"] = parsed.name
        if parsed.title:
            st.session_state["signer_title"] = parsed.title
        if parsed.department:
            st.session_state["signer_department"] = parsed.department
        if parsed.company:
            st.session_state["company_name"] = parsed.company
        settings["signer_name"] = parsed.name or settings.get("signer_name", "")
        settings["signer_title"] = parsed.title or settings.get("signer_title", "")
        settings["signer_department"] = parsed.department or settings.get("signer_department", "")
        settings["company_name"] = parsed.company or settings.get("company_name", "")
        save_settings(settings)

        if parsed.name or parsed.title:
            st.success(f"Connected as {parsed.send_as_email} -- identity fields filled in below.")
        else:
            st.warning(
                f"Connected as {parsed.send_as_email}, but couldn't find a name/title in your "
                "signature. Fill in the fields below manually."
            )
        if parsed.raw_signature_text:
            with st.expander("Raw signature text found"):
                st.text(parsed.raw_signature_text)
        st.rerun()
    except gmail_signature.GmailNotConfigured as e:
        st.error(str(e))
    except Exception as e:
        msg = str(e)
        friendly = None
        if "access_denied" in msg or "hasn't completed" in msg or "verification" in msg.lower():
            friendly = (
                "Google blocked the sign-in. Go to the OAuth consent screen in Google Cloud "
                "Console and add your Gmail address under **Test users** (see setup steps above)."
            )
        elif "redirect_uri_mismatch" in msg:
            friendly = (
                "The OAuth client is the wrong type. Delete it and create a new one with "
                "application type **Desktop app** (not 'Web application'), then re-upload it."
            )
        elif "invalid_client" in msg:
            friendly = "The uploaded OAuth client JSON looks invalid. Re-download it from Google Cloud Console and re-upload."
        st.error(f"Gmail sign-in failed: {msg}")
        if friendly:
            st.info(friendly)
        with st.expander("Full error details"):
            st.code(traceback.format_exc())

st.divider()

col1, col2, col3, col4 = st.columns(4)
with col1:
    signer_name = st.text_input("Name", value=settings.get("signer_name", ""), key="signer_name")
with col2:
    signer_title = st.text_input("Title", value=settings.get("signer_title", ""), key="signer_title")
with col3:
    signer_department = st.text_input(
        "Department", value=settings.get("signer_department", ""), key="signer_department"
    )
with col4:
    company_name = st.text_input(
        "Company", value=settings.get("company_name", ""), key="company_name"
    )

st.divider()

st.header("Signature for exported PDFs")
signature_method = st.radio(
    "Signature method",
    options=["none", "image", "certificate"],
    format_func=lambda v: {"none": "None (unsigned)", "image": "Image overlay", "certificate": "Certificate (PKI)"}[v],
    index=["none", "image", "certificate"].index(settings.get("signature_method", "none")),
)

signature_image_path = settings.get("signature_image_path", "")
signature_cert_path = settings.get("signature_cert_path", "")

if signature_method == "image":
    if signature_image_path and Path(signature_image_path).exists():
        st.image(signature_image_path, caption="Current signature image", width=250)
    uploaded_sig = st.file_uploader("Upload signature image (png/jpg)", type=["png", "jpg", "jpeg"])
    if uploaded_sig is not None:
        dest = SIGNATURES_DIR / uploaded_sig.name
        with open(dest, "wb") as f:
            f.write(uploaded_sig.getbuffer())
        signature_image_path = str(dest)
        st.success(f"Saved signature image: {uploaded_sig.name}")

elif signature_method == "certificate":
    st.caption(
        "Upload a PKCS#12 certificate (.pfx/.p12) for cryptographic PDF signing. "
        "For security, the certificate **password is never saved** -- you'll enter it each "
        "time you sign a PDF, on the Export & Sign page."
    )
    if signature_cert_path and Path(signature_cert_path).exists():
        st.info(f"Current certificate: `{Path(signature_cert_path).name}`")
    uploaded_cert = st.file_uploader("Upload signing certificate (.pfx/.p12)", type=["pfx", "p12"])
    if uploaded_cert is not None:
        dest = CERTS_DIR / uploaded_cert.name
        with open(dest, "wb") as f:
            f.write(uploaded_cert.getbuffer())
        signature_cert_path = str(dest)
        st.success(f"Saved certificate: {uploaded_cert.name}")

st.divider()

if st.button("Save settings", type="primary"):
    settings.update(
        {
            "company_name": company_name,
            "signer_name": signer_name,
            "signer_title": signer_title,
            "signer_department": signer_department,
            "signature_method": signature_method,
            "signature_image_path": signature_image_path,
            "signature_cert_path": signature_cert_path,
        }
    )
    save_settings(settings)
    st.success("Settings saved.")
