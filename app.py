import traceback
from datetime import datetime
from pathlib import Path

import streamlit as st

from core import example_library
from core.auth import require_login
from core.device_lookup import lookup_many
from core.docx_builder import GENERATED_DIR, build_letter_docx, slugify
from core.drafter import classify_request, draft_letter
from core.letter_types import LETTER_TYPES, LETTER_TYPES_BY_ID
from core.settings_store import load_settings

st.set_page_config(page_title="Regulatory Letter Drafting Tool", page_icon="📄", layout="wide")
require_login()

st.title("📄 Regulatory Letter Drafting Tool")
st.caption(
    "Describe the letter you need in plain language. The app matches it to a letter type, "
    "pulls relevant example letters and (where applicable) authoritative device data, and "
    "drafts the letter for you to download and review."
)
with st.expander("How this works, end to end"):
    st.markdown(
        "1. **Describe the letter** below and click Draft Letter (takes ~10-30 seconds).\n"
        "2. **Download the .docx** and review/edit it in Word (or any editor) on your own "
        "computer -- anything highlighted yellow is a placeholder the model wasn't sure about; "
        "check and replace it.\n"
        "3. Go to the **Export & Sign** page (sidebar), **upload your edited file**, and convert "
        "it to a PDF (and sign it, if you've set that up in Settings)."
    )

settings = load_settings()

# Scanning+parsing example letters is cached at the process level (core/
# example_library.py) -- it runs at most once (showing its own spinner right
# here, only on that real scan) until you click "Refresh example letters" in
# the sidebar, e.g. after adding new files. Every other call, including
# during drafting, reuses that cached result instantly.
stats = example_library.library_stats()

with st.sidebar:
    st.subheader("Example letter library")
    if st.button(
        "🔄 Refresh example letters",
        use_container_width=True,
        help="Re-scan data/example_letters/ -- use this after adding, removing, or editing files there.",
    ):
        example_library.refresh_library()
        st.rerun()
    st.metric("Example letters loaded", stats.usable_files)
    if stats.total_files == 0:
        st.info(
            "No example letters found yet. Drop .docx/.txt/.pdf files directly into "
            "`data/example_letters/` to improve draft quality."
        )
    elif stats.usable_files < stats.total_files:
        unreadable = stats.total_files - stats.usable_files
        st.warning(
            f"{unreadable} file(s) in data/example_letters/ have no extractable text "
            "(likely scanned/image-only PDFs) and are being skipped."
        )

    st.divider()
    st.subheader("Current signer")
    if settings.get("signer_name"):
        st.text(f"{settings['signer_name']}")
        st.text(f"{settings.get('signer_title', '')}")
    else:
        st.warning("No signer identity set. Configure it on the Settings page.")

if "draft_state" not in st.session_state:
    st.session_state.draft_state = None


def _start_new_letter() -> None:
    """Resets the prompt and drafted letter so the user can start over --
    doesn't touch the example-letter cache, so it stays fast."""
    st.session_state.draft_state = None
    st.session_state["letter_prompt"] = ""


prompt = st.text_area(
    "What letter do you need?",
    placeholder='e.g. "Draft a letter about latex content in X6R2312, which has no latex in it"',
    height=100,
    key="letter_prompt",
)

col1, col2 = st.columns([1, 5])
with col1:
    go = st.button("Draft Letter", type="primary", use_container_width=True)

if go:
    if not prompt.strip():
        st.error("Enter a description of the letter you need first.")
    else:
        drafting_heading = st.empty()
        drafting_heading.markdown("##### ✍️ Drafting your letter...")
        progress_area = st.empty()
        log_area = st.container()
        try:
            bar = progress_area.progress(5, text="Classifying request...")
            with log_area:
                log = st.status("Details", expanded=True)

            classified = classify_request(prompt)
            letter_type = classified.letter_type
            with log:
                if letter_type:
                    st.write(f"Letter type: **{letter_type.label}**")
                else:
                    st.write(f"Letter type id returned: `{classified.letter_type_id}` (not in catalog)")
                if classified.product_codes:
                    st.write(f"Product codes detected: {', '.join(classified.product_codes)}")

            device_facts = []
            if classified.needs_device_lookup and classified.product_codes:
                bar.progress(25, text="Looking up device facts (AccessGUDID / Eudamed)...")
                device_facts = lookup_many(classified.product_codes)
                with log:
                    for f in device_facts:
                        if f.found:
                            st.write(f"Found record for `{f.query}` via {f.source}.")
                        else:
                            st.write(f"⚠️ No record found for `{f.query}`.")

            bar.progress(45, text="Selecting relevant example letters...")
            bar.progress(55, text="Generating draft with Claude (usually the slowest step, ~10-20s)...")
            draft = draft_letter(
                prompt=prompt,
                classified=classified,
                device_facts=device_facts,
                signer_name=settings.get("signer_name", ""),
                signer_title=settings.get("signer_title", ""),
                signer_department=settings.get("signer_department", ""),
                company_name=settings.get("company_name", ""),
            )

            bar.progress(90, text="Building Word document...")
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            slug = slugify(draft.subject_line or (letter_type.label if letter_type else "letter"))
            output_path = GENERATED_DIR / f"{timestamp}_{slug}.docx"
            build_letter_docx(
                draft=draft,
                letter_type_label=letter_type.label if letter_type else "Letter",
                signer_name=settings.get("signer_name", ""),
                signer_title=settings.get("signer_title", ""),
                signer_department=settings.get("signer_department", ""),
                company_name=settings.get("company_name", ""),
                letterhead_template_path=settings.get("letterhead_template_path", ""),
                output_path=output_path,
            )
            bar.progress(100, text="Done!")
            log.update(label="Draft details", state="complete", expanded=False)
            progress_area.empty()
            drafting_heading.empty()

            st.session_state.draft_state = {
                "output_path": str(output_path),
                "subject_line": draft.subject_line,
                "letter_type": letter_type.label if letter_type else classified.letter_type_id,
            }
        except Exception as e:
            progress_area.empty()
            drafting_heading.empty()
            st.error(f"Drafting failed: {e}")
            with st.expander("Details"):
                st.code(traceback.format_exc())

if st.session_state.draft_state:
    ds = st.session_state.draft_state
    st.divider()
    st.success(f"Draft saved: **{Path(ds['output_path']).name}**")
    st.caption(f"Letter type: {ds['letter_type']} · Subject: {ds['subject_line']}")

    with open(ds["output_path"], "rb") as f:
        st.download_button(
            "① Download .docx to Review & Edit",
            data=f.read(),
            file_name=Path(ds["output_path"]).name,
            type="primary",
            use_container_width=True,
        )

    st.markdown("**What to do next:**")
    st.markdown(
        "- Anything highlighted **yellow** is a placeholder the model wasn't confident about "
        "-- review and replace it.\n"
        "- ② Open the downloaded file in **Word** (or any editor) on your computer and make any "
        "edits you want, then save it.\n"
        "- ③ When it's ready, head to **Export & Sign** and **upload your edited file** there to "
        "convert it to a PDF (and sign it, if you've set that up in Settings)."
    )
    st.page_link("pages/2_Export_Sign.py", label="③ Go to Export & Sign", icon="🖊️")

    st.divider()
    st.button("📝 Draft a New Letter", on_click=_start_new_letter)
