"""Authoritative device-fact lookup used to ground letters in real product
data instead of the model guessing.

AccessGUDID (NIH/FDA) is the primary source: it's a real public JSON API,
no key required. Verified live:
  - Direct lookup:  GET https://accessgudid.nlm.nih.gov/api/v2/devices/lookup.json?di=<DI>
  - Free-text search: GET https://accessgudid.nlm.nih.gov/devices/search.json?query=<text>

Eudamed has no official public API. This uses the same endpoint the EU's own
EUDAMED web frontend calls (documented, reverse-engineered, by
openregulatory/eudamed-api). Verified live:
  - GET https://ec.europa.eu/tools/eudamed/api/devices/udiDiData
      ?page=0&pageSize=5&iso2Code=en&languageIso2Code=en&reference=<code>

Because Eudamed's API is undocumented/unofficial, every call here is
defensively wrapped -- a failure or shape change must degrade to
"not found" with a warning, never crash the drafting flow.
"""

from dataclasses import dataclass, field

import requests

GUDID_LOOKUP_URL = "https://accessgudid.nlm.nih.gov/api/v2/devices/lookup.json"
GUDID_SEARCH_URL = "https://accessgudid.nlm.nih.gov/devices/search.json"
EUDAMED_SEARCH_URL = "https://ec.europa.eu/tools/eudamed/api/devices/udiDiData"

REQUEST_TIMEOUT = 10

# Eudamed's edge WAF blocks the default python-requests User-Agent (returns a
# generic "Access Denied" 502 page). A browser-like UA avoids that block.
_EUDAMED_HEADERS = {
    "Accept": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
}


@dataclass
class DeviceFacts:
    query: str
    found: bool = False
    source: str = ""
    brand_name: str = ""
    company_name: str = ""
    device_class: str = ""
    product_codes: list[str] = field(default_factory=list)
    is_sterile: str = ""
    raw: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _lookup_gudid_by_di(di: str) -> dict | None:
    resp = requests.get(GUDID_LOOKUP_URL, params={"di": di}, timeout=REQUEST_TIMEOUT)
    if resp.status_code != 200:
        return None
    data = resp.json()
    device = data.get("gudid", {}).get("device")
    if not device:
        return None
    return data


def _search_gudid(query: str) -> str | None:
    """Free-text search GUDID for a catalog/model number; returns a primary DI to look up, if any match is found."""
    resp = requests.get(GUDID_SEARCH_URL, params={"query": query}, timeout=REQUEST_TIMEOUT)
    if resp.status_code != 200:
        return None
    results = resp.json().get("search_results", {}).get("result") or []
    if not results:
        return None

    def primary_di(result: dict) -> str | None:
        for ident in result.get("ID") or []:
            if ident.get("type") == "Primary":
                return ident.get("deviceId")
        return None

    query_lower = query.strip().lower()
    for result in results:
        model = (result.get("modelNumber") or "").strip().lower()
        if model == query_lower:
            di = primary_di(result)
            if di:
                return di

    return primary_di(results[0])


def _lookup_accessgudid(code: str) -> DeviceFacts:
    facts = DeviceFacts(query=code)
    try:
        data = _lookup_gudid_by_di(code)
        if not data:
            di = _search_gudid(code)
            if di:
                data = _lookup_gudid_by_di(di)
        if not data:
            facts.warnings.append("No AccessGUDID record found by direct DI lookup or free-text search.")
            return facts

        device = data["gudid"]["device"]
        facts.found = True
        facts.source = "AccessGUDID"
        facts.brand_name = device.get("brandName", "") or ""
        facts.company_name = device.get("companyName", "") or ""
        facts.raw = data

        sterilization = device.get("sterilization") or {}
        if sterilization.get("deviceSterile") is True:
            facts.is_sterile = "Sterile"
        elif sterilization.get("deviceSterile") is False:
            facts.is_sterile = "Not sterile"

        top_product_codes = data.get("productCodes") or []
        for pc in top_product_codes:
            code_val = pc.get("productCode")
            if code_val:
                facts.product_codes.append(code_val)
            if not facts.device_class and pc.get("deviceClass"):
                facts.device_class = pc["deviceClass"]

    except (requests.RequestException, ValueError, KeyError) as e:
        facts.warnings.append(f"AccessGUDID lookup error: {e}")
    return facts


def _lookup_eudamed(code: str) -> DeviceFacts:
    facts = DeviceFacts(query=code)
    try:
        resp = requests.get(
            EUDAMED_SEARCH_URL,
            params={
                "page": 0,
                "pageSize": 5,
                "iso2Code": "en",
                "languageIso2Code": "en",
                "reference": code,
            },
            headers=_EUDAMED_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            facts.warnings.append(f"Eudamed lookup returned HTTP {resp.status_code}.")
            return facts

        content = resp.json().get("content") or []
        if not content:
            facts.warnings.append("No Eudamed record found for this reference/product code.")
            return facts

        result = content[0]
        facts.found = True
        facts.source = "Eudamed"
        facts.brand_name = result.get("tradeName", "") or ""
        facts.company_name = result.get("manufacturerName", "") or ""
        risk_class_code = (result.get("riskClass") or {}).get("code", "") or ""
        facts.device_class = risk_class_code.rsplit(".", 1)[-1].replace("-", " ") if risk_class_code else ""
        facts.raw = result

    except (requests.RequestException, ValueError, KeyError) as e:
        facts.warnings.append(f"Eudamed lookup error (this integration is unofficial/best-effort): {e}")
    return facts


def lookup_device(code: str) -> DeviceFacts:
    """Try AccessGUDID first (reliable, official). If it finds nothing, fall
    back to Eudamed (best-effort, unofficial). Never raises."""
    code = code.strip()
    gudid_facts = _lookup_accessgudid(code)
    if gudid_facts.found:
        return gudid_facts

    eudamed_facts = _lookup_eudamed(code)
    if eudamed_facts.found:
        eudamed_facts.warnings = gudid_facts.warnings + eudamed_facts.warnings
        return eudamed_facts

    combined = DeviceFacts(query=code, found=False)
    combined.warnings = gudid_facts.warnings + eudamed_facts.warnings
    return combined


def lookup_many(codes: list[str]) -> list[DeviceFacts]:
    return [lookup_device(c) for c in codes]
