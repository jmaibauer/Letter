import traceback
from datetime import datetime
from pathlib import Path

import streamlit as st

from core.auth import require_login
from core.docx_builder import GENERATED_DIR
from core.pdf_export import SIGNED_DIR, export_and_sign
from core.settings_store import load_settings

st.set_page_config(page_title="Export & Sign", page_icon="🖊️", layout="wide")
require_login()
st.title("🖊️ Export & Sign")
st.caption(
    "Upload the letter you reviewed/edited in Word, then convert it to a final PDF. "
    "Editing happens locally on your own computer -- this page just needs the resulting file."
)

settings = load_settings()

st.subheader("1. Choose the letter to convert")
uploaded_edit = st.file_uploader(
    "Upload your edited .docx",
    type=["docx"],
    help="This is the normal path: download a draft on the main page, edit it in Word on your "
    "own computer, then upload the result here.",
)

selected_path = None
if uploaded_edit is not None:
    upload_dest = GENERATED_DIR / f"uploaded_{uploaded_edit.name}"
    with open(upload_dest, "wb") as f:
        f.write(uploaded_edit.getbuffer())
    selected_path = upload_dest
    st.success(f"Using uploaded file: {uploaded_edit.name}")
else:
    docx_files = sorted(
        [p for p in GENERATED_DIR.glob("*.docx") if not p.name.startswith("~$")],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not docx_files:
        st.info(
            "Nothing uploaded, and no drafted letters found on this server either. Draft one on "
            "the main page, or upload an edited file above."
        )
        st.stop()
    with st.expander("...or use a letter already on this server (no edits since drafting)"):
        selected_name = st.selectbox(
            "Select a drafted letter",
            options=[p.name for p in docx_files],
            index=0,
        )
        selected_path = next(p for p in docx_files if p.name == selected_name)
        mtime = datetime.fromtimestamp(selected_path.stat().st_mtime)
        st.caption(f"Last modified: {mtime.strftime('%Y-%m-%d %H:%M:%S')}")

method = settings.get("signature_method", "none")
st.subheader("2. Signature")

cert_password = ""
if method == "none":
    st.warning(
        "No signature method is configured (Settings page). You can still export an unsigned PDF."
    )
elif method == "image":
    img_path = settings.get("signature_image_path", "")
    if img_path and Path(img_path).exists():
        st.success("Signature image configured.")
        st.image(img_path, width=200)
    else:
        st.error("Signature method is set to 'image' but no image is configured. Go to Settings.")
elif method == "certificate":
    cert_path = settings.get("signature_cert_path", "")
    if cert_path and Path(cert_path).exists():
        st.success(f"Certificate configured: {Path(cert_path).name}")
        cert_password = st.text_input(
            "Certificate password",
            type="password",
            help="Never stored -- entered fresh each time you sign.",
        )
    else:
        st.error("Signature method is set to 'certificate' but no certificate is configured. Go to Settings.")

proceed_unsigned = False
if method == "none":
    proceed_unsigned = st.checkbox("Proceed and export an unsigned PDF", value=True)

st.subheader("3. Convert")
if st.button("Convert to PDF" + (" and Sign" if method != "none" else ""), type="primary"):
    try:
        with st.spinner("Converting to PDF (a few seconds)" + (" and signing..." if method != "none" else "...")):
            effective_method = method
            if method == "none" and not proceed_unsigned:
                st.error("Check 'Proceed and export an unsigned PDF' or configure a signature method first.")
                st.stop()
            result_path = export_and_sign(
                docx_path=selected_path,
                signature_method=effective_method,
                signature_image_path=settings.get("signature_image_path", ""),
                signature_cert_path=settings.get("signature_cert_path", ""),
                cert_password=cert_password,
                signer_name=settings.get("signer_name", ""),
            )
        st.session_state["_last_export"] = str(result_path)
    except Exception as e:
        st.error(f"Export/sign failed: {e}")
        with st.expander("Details"):
            st.code(traceback.format_exc())

if st.session_state.get("_last_export"):
    result_path = Path(st.session_state["_last_export"])
    if result_path.exists():
        st.success("Your final file is ready. Ready to attach and send.")
        with open(result_path, "rb") as f:
            st.download_button(
                "Download PDF",
                data=f.read(),
                file_name=result_path.name,
                mime="application/pdf",
                type="primary",
                use_container_width=True,
            )

        st.divider()
        if st.button("📝 Draft a New Letter"):
            st.session_state.draft_state = None
            st.session_state["letter_prompt"] = ""
            st.session_state.pop("_last_export", None)
            st.switch_page("app.py")

st.divider()
st.subheader("Previously exported PDFs")
signed_files = sorted(SIGNED_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
if signed_files:
    for p in signed_files[:10]:
        col1, col2 = st.columns([5, 1])
        with col1:
            st.text(p.name)
        with col2:
            with open(p, "rb") as f:
                st.download_button(
                    "Download", data=f.read(), file_name=p.name, mime="application/pdf", key=f"dl_{p.name}"
                )
else:
    st.caption("None yet.")
