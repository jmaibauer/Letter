"""Identifies the letter's signer by reading the user's Gmail signature.

Uses the Gmail API's users.settings.sendAs.list, which returns the HTML
signature configured for each send-as alias -- then hands that signature to
Claude (rather than brittle regex) to pull out name/title/department, since
real-world signatures vary wildly in formatting.

Requires a one-time user setup step they must do themselves: create an OAuth
client in Google Cloud Console and save it as data/config/credentials.json
(see data/config/credentials.json.example). This module cannot create that
credential on the user's behalf.

Lives under data/ (not a top-level config/) specifically so a single
persistent volume mounted at data/ covers it along with settings.json and
uploaded templates/signatures/certs -- all the state a cloud deployment
needs to survive a restart.
"""

import html
import re
from dataclasses import dataclass
from pathlib import Path

from core.drafter import _client, MODEL

SCOPES = ["https://www.googleapis.com/auth/gmail.settings.basic"]

CONFIG_DIR = Path(__file__).resolve().parent.parent / "data" / "config"
CREDENTIALS_PATH = CONFIG_DIR / "credentials.json"
TOKEN_PATH = CONFIG_DIR / "token.json"


class GmailNotConfigured(RuntimeError):
    pass


@dataclass
class ParsedSignature:
    send_as_email: str
    raw_signature_text: str
    name: str = ""
    title: str = ""
    department: str = ""
    company: str = ""


def is_configured() -> bool:
    return CREDENTIALS_PATH.exists()


def is_connected() -> bool:
    return TOKEN_PATH.exists()


def save_uploaded_credentials(file_bytes: bytes) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CREDENTIALS_PATH.write_bytes(file_bytes)


def disconnect() -> None:
    """Forget the cached sign-in, e.g. to reconnect with a different account."""
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()


def _get_credentials():
    # Imported lazily so the rest of the app works even before these
    # optional Google packages/config are set up.
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not is_configured():
        raise GmailNotConfigured(
            "data/config/credentials.json is missing. Create a Google Cloud OAuth client "
            "(Desktop app type) with the Gmail API enabled, and save it there. "
            "See data/config/credentials.json.example for instructions."
        )

    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return creds


def _strip_html(html_text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", html_text, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</div>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def fetch_primary_signature() -> tuple[str, str]:
    """Returns (send_as_email, plain_text_signature) for the account's primary send-as alias."""
    from googleapiclient.discovery import build

    creds = _get_credentials()
    service = build("gmail", "v1", credentials=creds)
    send_as_list = service.users().settings().sendAs().list(userId="me").execute()
    entries = send_as_list.get("sendAs", [])
    if not entries:
        raise RuntimeError("No send-as aliases found on this Gmail account.")

    primary = next((e for e in entries if e.get("isPrimary")), entries[0])
    html_sig = primary.get("signature") or ""
    return primary.get("sendAsEmail", ""), _strip_html(html_sig)


_PARSE_TOOL = {
    "name": "submit_parsed_signature",
    "description": "Submit the name, job title, and department parsed from an email signature.",
    "input_schema": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The person's full name. Empty string if not present."},
            "title": {"type": "string", "description": "The person's job title. Empty string if not present."},
            "department": {
                "type": "string",
                "description": "The person's department/team, if stated. Empty string if not present.",
            },
            "company": {
                "type": "string",
                "description": "The company/organization name, if stated. Empty string if not present.",
            },
        },
        "required": ["name", "title", "department", "company"],
    },
}


def parse_signature_with_claude(signature_text: str) -> tuple[str, str, str, str]:
    if not signature_text.strip():
        return "", "", "", ""
    client = _client()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=(
            "Extract the person's name, job title, department, and company/organization name "
            "from this email signature. Signatures vary widely in formatting -- use judgment. "
            "Leave a field as an empty string if it isn't present."
        ),
        messages=[{"role": "user", "content": signature_text}],
        tools=[_PARSE_TOOL],
        tool_choice={"type": "tool", "name": "submit_parsed_signature"},
    )
    block = next(b for b in resp.content if b.type == "tool_use")
    data = block.input
    return data.get("name", ""), data.get("title", ""), data.get("department", ""), data.get("company", "")


def connect_and_parse() -> ParsedSignature:
    send_as_email, sig_text = fetch_primary_signature()
    name, title, department, company = parse_signature_with_claude(sig_text)
    return ParsedSignature(
        send_as_email=send_as_email,
        raw_signature_text=sig_text,
        name=name,
        title=title,
        department=department,
        company=company,
    )
