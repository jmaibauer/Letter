"""Turns a free-text user request into a structured regulatory letter draft,
using Claude with tool-forced structured output.

Flow: classify_request() -> (optional device lookup, done by the caller) ->
draft_letter() -> DraftedLetter.

Any fact the model isn't confident about must be wrapped inline as
[[PLACEHOLDER: description]] -- docx_builder.py turns those into
yellow-highlighted text so the user can review/replace them.
"""

import json
import os
from dataclasses import dataclass, field

import anthropic
from dotenv import load_dotenv

from core.device_lookup import DeviceFacts
from core.example_library import ExampleLetter, pick_relevant_examples
from core.letter_types import LETTER_TYPES_BY_ID, LetterType, as_prompt_catalog

load_dotenv()

MODEL = "claude-sonnet-5"
MAX_EXAMPLE_CHARS = 4000


def _client() -> anthropic.Anthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key, "
            "or set the environment variable before running the app."
        )
    return anthropic.Anthropic(api_key=api_key)


def _coerce_str_list(value) -> list[str]:
    """Tool-call fields typed as a JSON array should come back as a native
    Python list, but Claude occasionally emits a JSON-encoded *string*
    instead -- most often when the paragraph text itself has a lot of
    internal quoting. Naively iterating that string later (e.g. `for p in
    body_paragraphs`) silently splits it one character per "paragraph"
    instead of raising, so normalize defensively here rather than trust the
    type the schema asked for."""
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(v) for v in parsed]
            except (json.JSONDecodeError, ValueError):
                pass
        return [value] if value else []
    return []


def _coerce_table_rows(value) -> list[list[str]]:
    """Same defensive normalization as _coerce_str_list, for the
    list-of-lists product_table_rows field."""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            try:
                value = json.loads(stripped)
            except (json.JSONDecodeError, ValueError):
                return []
        else:
            return []
    if isinstance(value, list):
        return [_coerce_str_list(row) if not isinstance(row, list) else [str(v) for v in row] for row in value]
    return []


@dataclass
class ClassifiedRequest:
    letter_type_id: str
    product_codes: list[str] = field(default_factory=list)
    needs_device_lookup: bool = False
    reasoning: str = ""

    @property
    def letter_type(self) -> LetterType | None:
        return LETTER_TYPES_BY_ID.get(self.letter_type_id)


@dataclass
class DraftedLetter:
    subject_line: str
    body_paragraphs: list[str]
    closing_paragraph: str
    has_product_table: bool = False
    product_table_headers: list[str] = field(default_factory=list)
    product_table_rows: list[list[str]] = field(default_factory=list)


_CLASSIFY_TOOL = {
    "name": "submit_classification",
    "description": "Submit the classification of a regulatory letter drafting request.",
    "input_schema": {
        "type": "object",
        "properties": {
            "letter_type_id": {
                "type": "string",
                "description": "The single best-matching id from the provided letter type catalog.",
            },
            "product_codes": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Any product/part numbers or model codes mentioned in the request.",
            },
            "needs_device_lookup": {
                "type": "boolean",
                "description": (
                    "True if looking up authoritative device facts (brand, class, product "
                    "code, sterility, etc) in AccessGUDID/Eudamed would help answer this request."
                ),
            },
            "reasoning": {"type": "string", "description": "One sentence explaining the classification."},
        },
        "required": ["letter_type_id", "product_codes", "needs_device_lookup"],
    },
}

_DRAFT_TOOL = {
    "name": "submit_letter_draft",
    "description": "Submit a structured draft of the regulatory letter body content.",
    "input_schema": {
        "type": "object",
        "properties": {
            "subject_line": {
                "type": "string",
                "description": "The 'Regarding:' topic line, e.g. 'Latex Content Statement for X6R2312'.",
            },
            "body_paragraphs": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Ordered body paragraphs: typically regulatory background/framework citation "
                    "first, then the statement of fact. Do not include the subject line, product "
                    "table, or signature block here."
                ),
            },
            "closing_paragraph": {
                "type": "string",
                "description": "Final boilerplate/closing paragraph before the signature block.",
            },
            "has_product_table": {
                "type": "boolean",
                "description": "True if a product/part-number table should be included.",
            },
            "product_table_headers": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Column headers for the product table, e.g. ['Part Number', 'Product Name']. Empty if has_product_table is false.",
            },
            "product_table_rows": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "string"}},
                "description": "Table rows, each a list of cell values matching product_table_headers. Empty if has_product_table is false.",
            },
        },
        "required": [
            "subject_line",
            "body_paragraphs",
            "closing_paragraph",
            "has_product_table",
            "product_table_headers",
            "product_table_rows",
        ],
    },
}


def classify_request(prompt: str) -> ClassifiedRequest:
    client = _client()
    system = (
        "You are a regulatory affairs assistant that triages incoming letter-drafting requests "
        "for a life-sciences company. Match the request to the single best letter type from this "
        f"catalog:\n\n{as_prompt_catalog()}\n\n"
        "Also extract any product/part codes mentioned, and flag whether an authoritative "
        "device-database lookup (AccessGUDID/Eudamed) would help answer the request."
    )
    resp = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        tools=[_CLASSIFY_TOOL],
        tool_choice={"type": "tool", "name": "submit_classification"},
    )
    block = next(b for b in resp.content if b.type == "tool_use")
    data = block.input
    return ClassifiedRequest(
        letter_type_id=data.get("letter_type_id", ""),
        product_codes=_coerce_str_list(data.get("product_codes")),
        needs_device_lookup=bool(data.get("needs_device_lookup", False)),
        reasoning=data.get("reasoning", ""),
    )


def _format_examples(examples: list[ExampleLetter]) -> str:
    if not examples:
        return "(No example letters are available yet in data/example_letters/.)"
    chunks = []
    for i, ex in enumerate(examples, 1):
        text = ex.text.strip()
        if len(text) > MAX_EXAMPLE_CHARS:
            text = text[:MAX_EXAMPLE_CHARS] + "\n...(truncated)"
        chunks.append(f"--- Example {i} ({ex.path.name}) ---\n{text}")
    return "\n\n".join(chunks)


def _format_device_facts(facts: list[DeviceFacts]) -> str:
    if not facts:
        return "(No device lookup was performed for this request.)"
    lines = []
    for f in facts:
        if not f.found:
            lines.append(f"- '{f.query}': no authoritative record found ({'; '.join(f.warnings) or 'not found'}).")
            continue
        lines.append(
            f"- '{f.query}' [{f.source}]: brand='{f.brand_name}', company='{f.company_name}', "
            f"device_class='{f.device_class}', product_codes={f.product_codes}, sterile='{f.is_sterile}'"
        )
    return "\n".join(lines)


def draft_letter(
    prompt: str,
    classified: ClassifiedRequest,
    device_facts: list[DeviceFacts] | None,
    signer_name: str,
    signer_title: str,
    signer_department: str,
    company_name: str,
) -> DraftedLetter:
    client = _client()
    letter_type = classified.letter_type
    examples = pick_relevant_examples(prompt, letter_type, max_examples=4)

    signer_bits = []
    signer_bits.append(f"Name: {signer_name or '[[PLACEHOLDER: signer name]]'}")
    signer_bits.append(f"Title: {signer_title or '[[PLACEHOLDER: signer title]]'}")
    signer_bits.append(f"Department: {signer_department or '[[PLACEHOLDER: signer department]]'}")
    signer_bits.append(f"Company: {company_name or '[[PLACEHOLDER: company name]]'}")

    system = f"""You are a regulatory affairs professional drafting a customer-facing regulatory \
compliance letter. Nearly every letter in this domain follows the same skeleton: a company header \
block, a "Regarding:" topic line, a paragraph or two of regulatory background citing the relevant \
framework (REACH, FALCPA, ICH Q3D, WHO nitrosamine guidance, etc. as applicable), a clear statement \
of fact about the product(s) in question, often a product/part-number table, a signature block, and \
standard legal boilerplate.

Letter type for this request: {letter_type.label if letter_type else 'Unknown'} \
({letter_type.description if letter_type else ''})

Below are real example letters (same type where available) to match in structure, tone, and level of \
formality. Do not copy company-specific facts from the examples into this new letter -- only reuse \
their structure/phrasing style.

{_format_examples(examples)}

Authoritative device facts looked up for this request (use these instead of guessing if present):
{_format_device_facts(device_facts or [])}

Signer identity (do not restate this in body_paragraphs -- it will be placed in the signature block \
separately, this is for your context only):
{chr(10).join(signer_bits)}

CRITICAL: For any fact you are not confident about -- a specific regulation citation you're unsure \
applies, a product fact not confirmed by the device lookup above, a customer name, a date, or \
anything else uncertain -- wrap it inline as [[PLACEHOLDER: short description of what's needed]] \
rather than inventing it. Do not silently make up regulatory facts."""

    resp = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        tools=[_DRAFT_TOOL],
        tool_choice={"type": "tool", "name": "submit_letter_draft"},
    )
    block = next(b for b in resp.content if b.type == "tool_use")
    data = block.input
    return DraftedLetter(
        subject_line=data.get("subject_line", ""),
        body_paragraphs=_coerce_str_list(data.get("body_paragraphs")),
        closing_paragraph=data.get("closing_paragraph", ""),
        has_product_table=bool(data.get("has_product_table", False)),
        product_table_headers=_coerce_str_list(data.get("product_table_headers")),
        product_table_rows=_coerce_table_rows(data.get("product_table_rows")),
    )
