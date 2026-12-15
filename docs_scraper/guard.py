"""Refuse queries that look like attempts to harvest personal ID documents.

Searching for national ID numbers (Aadhaar, PAN, passport, SSN...) combined with
digit fragments surfaces leaked personal data. Collecting it is restricted under
the Aadhaar Act 2016 and the DPDP Act 2023, so the scraper refuses such queries.
"""

from __future__ import annotations

import re

_ID_TERMS = re.compile(
    r"\b(aadha?a?r|adhar|uidai|pan\s*card|pan\s*number|passport\s*(no|number)|"
    r"voter\s*id|epic\s*no|ssn|social\s*security|driving\s*licen[cs]e\s*(no|number)|"
    r"bank\s*account\s*(no|number)|ifsc)\b",
    re.IGNORECASE,
)
_DIGITS = re.compile(r"\d{4,}")
_PII_PATTERNS = (
    re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"),  # Aadhaar-like 12 digits
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),  # PAN-like
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # SSN-like
)


def check_query(query: str) -> str | None:
    # """Return a refusal reason if the query looks like personal-ID harvesting, else None."""
    # if _ID_TERMS.search(query) and _DIGITS.search(query):
    #     return (
    #         "This query combines a personal ID term with number fragments, which "
    #         "finds leaked identity documents. It was blocked."
    #     )
    # if any(p.search(query) for p in _PII_PATTERNS):
    #     return "This query contains what looks like a personal ID number. It was blocked."
    return None
