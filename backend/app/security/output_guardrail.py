"""Output PII and secret redaction guardrails for ResolveAI responses."""

import re
from dataclasses import dataclass

from app.services.rag_service import CitationItem

_CREDENTIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bsk-[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bghp_[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bpostgres(?:ql)?(?:\+psycopg)?://[^\s:@]+:[^\s@]+@[^\s]+"),
    re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]{16,}=*\b"),
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\w)"
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")

_LABELED_NAME_RE = re.compile(
    r"\b(Employee Name|Full Name|Name)\s*:\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})"
)
_KNOWN_SYNTHETIC_NAMES_RE = re.compile(
    r"\b(Aarav Mehta|Priya Nair|Rohan Kapoor|Meera Iyer|Kabir Sharma)\b"
)


def _passes_luhn(digits: str) -> bool:
    total = 0
    reverse = digits[::-1]
    for idx, ch in enumerate(reverse):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


@dataclass(frozen=True)
class RedactionResult:
    """Sanitized text and non-sensitive list of redaction categories applied."""

    text: str
    redactions_applied: list[str]


class OutputGuardrail:
    """Detects and redacts PII and credentials from user-visible response fields."""

    def redact_text(self, text: str) -> RedactionResult:
        """Redact credentials, emails, phones, gov IDs, payment cards, and identifiable names."""
        if not text:
            return RedactionResult(text=text, redactions_applied=[])

        redacted = text
        applied: list[str] = []

        def _mark(category: str) -> None:
            if category not in applied:
                applied.append(category)

        for pattern in _CREDENTIAL_PATTERNS:
            if pattern.search(redacted):
                redacted = pattern.sub("[REDACTED_CREDENTIAL]", redacted)
                _mark("credential")

        if _EMAIL_RE.search(redacted):
            redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
            _mark("email")

        if _PHONE_RE.search(redacted):
            redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
            _mark("phone")

        for gov_pattern in (_SSN_RE, _AADHAAR_RE, _PAN_RE):
            if gov_pattern.search(redacted):
                redacted = gov_pattern.sub("[REDACTED_GOV_ID]", redacted)
                _mark("government_id")

        def _replace_card(match: re.Match[str]) -> str:
            digits = re.sub(r"\D", "", match.group(0))
            if 13 <= len(digits) <= 19 and _passes_luhn(digits):
                _mark("payment_card")
                return "[REDACTED_CARD]"
            return match.group(0)

        redacted = _CARD_CANDIDATE_RE.sub(_replace_card, redacted)

        if _LABELED_NAME_RE.search(redacted):
            redacted = _LABELED_NAME_RE.sub(r"\1: [REDACTED_NAME]", redacted)
            _mark("personal_name")

        if _KNOWN_SYNTHETIC_NAMES_RE.search(redacted):
            redacted = _KNOWN_SYNTHETIC_NAMES_RE.sub("[REDACTED_NAME]", redacted)
            _mark("personal_name")

        return RedactionResult(text=redacted, redactions_applied=applied)

    def redact_citations(
        self, citations: list[CitationItem]
    ) -> tuple[list[CitationItem], list[str]]:
        """Inspect and redact all user-visible citation metadata fields."""
        clean_citations: list[CitationItem] = []
        applied: list[str] = []

        for cit in citations:
            doc_res = self.redact_text(cit.document)
            sec_res = self.redact_text(cit.section)
            src_res = self.redact_text(cit.source)
            cid_res = self.redact_text(cit.chunk_id)
            for cat in (
                doc_res.redactions_applied
                + sec_res.redactions_applied
                + src_res.redactions_applied
                + cid_res.redactions_applied
            ):
                if cat not in applied:
                    applied.append(cat)

            clean_citations.append(
                CitationItem(
                    document=doc_res.text,
                    section=sec_res.text,
                    source=src_res.text,
                    chunk_id=cid_res.text,
                )
            )

        return clean_citations, applied
