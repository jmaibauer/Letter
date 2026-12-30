"""Scans data/example_letters/ for real example letters and picks the most
relevant ones to use as few-shot structure/style reference for a given
letter type + user prompt.

Letters live in one flat folder (no type-named subfolders required) --
retrieval is a simple keyword-overlap score between the prompt/letter-type
context and each example's text, which is enough given the corpus is only
~20-25 short letters. No embeddings/vector DB needed. Scanning is recursive,
so it also works fine if the user still nests letters in subfolders of their
own.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import docx
import streamlit as st
from pypdf import PdfReader

from core.letter_types import LetterType

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "example_letters"

_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass
class ExampleLetter:
    path: Path
    text: str


def _extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    if suffix == ".txt":
        return path.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".pdf":
        try:
            reader = PdfReader(str(path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception:
            return ""
    return ""


_SUPPORTED_SUFFIXES = (".docx", ".txt", ".pdf")


def _iter_example_files():
    if not EXAMPLES_DIR.exists():
        return
    for f in EXAMPLES_DIR.rglob("*"):
        if (
            f.is_file()
            and f.suffix.lower() in _SUPPORTED_SUFFIXES
            and not f.name.startswith("~$")
            and f.stem.lower() != "readme"
        ):
            yield f


@st.cache_data(
    show_spinner=(
        "📂 Loading example letter library... this can take up to a minute with many PDFs. "
        "It's instant after that -- if you add or change example letters later, use the "
        "'Refresh example letters' button in the sidebar rather than restarting the app."
    )
)
def _scan_library_cached() -> tuple[list[ExampleLetter], int]:
    """Scans and parses every example file. No arguments, so this runs at most
    once per process (across every browser session) until refresh_library()
    is called -- Streamlit's own spinner only appears on that real scan, never
    on the (instant) cache hits every other call becomes. Returns (usable
    examples with extracted text, total files found)."""
    total = 0
    examples = []
    for f in _iter_example_files():
        total += 1
        text = _extract_text(f)
        if text.strip():
            examples.append(ExampleLetter(path=f, text=text))
    return examples, total


def refresh_library() -> None:
    """Forces the next access to actually re-scan data/example_letters/ --
    call this after adding/removing/editing example letters."""
    _scan_library_cached.clear()


def load_all_examples() -> list[ExampleLetter]:
    examples, _total = _scan_library_cached()
    return examples


def _tokenize(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


def pick_relevant_examples(
    prompt: str,
    letter_type: LetterType | None,
    max_examples: int = 4,
) -> list[ExampleLetter]:
    """Rank example letters by keyword overlap between the prompt (plus the
    detected letter type's own label/description, to help even short prompts
    match) and each example's text."""
    all_examples = load_all_examples()
    if not all_examples:
        return []

    context_text = prompt
    if letter_type:
        context_text += " " + letter_type.label + " " + letter_type.description
    context_tokens = _tokenize(context_text)

    def score(ex: ExampleLetter) -> int:
        return len(context_tokens & _tokenize(ex.text))

    ranked = sorted(all_examples, key=score, reverse=True)
    return ranked[:max_examples]


@dataclass
class LibraryStats:
    total_files: int
    usable_files: int  # files with extractable text (scanned/image-only PDFs won't have any)


def library_stats() -> LibraryStats:
    """Counts of example files found vs. usable (text-extractable), for display in the UI --
    scanned/image-only PDFs are found but have no extractable text, so are not usable as-is.
    Shares the same cache as load_all_examples(), so this doesn't trigger a second scan."""
    examples, total = _scan_library_cached()
    return LibraryStats(total_files=total, usable_files=len(examples))
