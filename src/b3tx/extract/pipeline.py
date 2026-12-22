"""Two-step extraction: list the events with a literal quote, then fill each event's own schema."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel

from b3tx.cvm.index import Filing
from b3tx.extract.normalize import fraction_to_pct
from b3tx.extract.prompts import CLASSIFY_SYSTEM, DETAILS_SYSTEM, details_user, document_text
from b3tx.extract.schema_v1 import SYSTEM_PROMPT_V1, EventV1, v1_to_v2
from b3tx.extract.schemas import (
    AuctionWon,
    DebtIssuance,
    DocumentEvents,
    EventDetails,
    EventMention,
    GenericEvent,
    details_schema,
)
from b3tx.llm.client import StructuredLLM

# Filings are short; long ones (results releases) are cut so they fit the local model's context.
MAX_CHARS = 14_000
V1_MAX_CHARS = 14_000
# Share of the quote's characters that must appear, in order, on the page. Tolerates a typo or a
# swapped quote mark from the model, not a paraphrase.
EVIDENCE_MIN_RATIO = 0.95
_QUOTE_MARKS = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "«": '"', "»": '"', "–": "-", "—": "-"})


class ExtractedEvent(BaseModel):
    filing_id: str
    company_key: str
    index: int
    mention: EventMention
    details: EventDetails
    evidence_ok: bool
    model: str
    schema_version: Literal["v1", "v2"]
    invented_extra: int = 0


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_QUOTE_MARKS)).strip().casefold()


_NUMBER = re.compile(r"\d+")


def _same_numbers(needle: str, window: str) -> bool:
    """A near match may differ in a letter, never in a number: 6,4721% is not 6,4712%."""
    in_window = set(_NUMBER.findall(window))
    return all(n in in_window for n in _NUMBER.findall(needle))


def _contains(page: str, needle: str) -> bool:
    if needle in page:
        return True
    # Compare against windows about the quote's size, so letters scattered over a long page
    # cannot add up to a match.
    size = int(len(needle) * 1.1) + 1
    step = max(1, len(needle) // 4)
    for start in range(0, max(1, len(page) - len(needle) // 2), step):
        window = page[start:start + size]
        blocks = SequenceMatcher(None, needle, window, autojunk=False).get_matching_blocks()
        if sum(b.size for b in blocks) >= EVIDENCE_MIN_RATIO * len(needle) and _same_numbers(needle, window):
            return True
    return False


def evidence_found(quote: str, pages: list[str], page: int) -> bool:
    """The quote appears on the given page, or on any page when the page number is wrong."""
    needle = _norm(quote)
    if not needle:
        return False
    if 1 <= page <= len(pages) and _contains(_norm(pages[page - 1]), needle):
        return True
    return any(_contains(_norm(p), needle) for p in pages)


def _fix_fractions(details: EventDetails) -> EventDetails:
    if isinstance(details, DebtIssuance):
        series = [s.model_copy(update={"spread_pct": fraction_to_pct(s.spread_pct),
                                       "fixed_rate_pct": fraction_to_pct(s.fixed_rate_pct)}) for s in details.series]
        return details.model_copy(update={"series": series})
    if isinstance(details, AuctionWon):
        return details.model_copy(update={"discount_pct": fraction_to_pct(details.discount_pct)})
    return details


def extract_document(filing: Filing, pages: list[str], llm: StructuredLLM, model: str) -> list[ExtractedEvent]:
    text = document_text(pages, MAX_CHARS)
    listed = llm(
        f"classify:{filing.id}",
        [{"role": "system", "content": CLASSIFY_SYSTEM}, {"role": "user", "content": text}],
        DocumentEvents,
    )
    events = []
    for index, mention in enumerate(listed.events):
        schema = details_schema(mention.type)
        details = llm(
            f"details:{filing.id}:{index}",
            [{"role": "system", "content": DETAILS_SYSTEM},
             {"role": "user", "content": details_user(text, mention.type.value, mention.quote)}],
            schema,
        )
        details = _fix_fractions(details)
        if isinstance(details, GenericEvent) and details.type != mention.type.value:
            details = details.model_copy(update={"type": mention.type.value})
        events.append(ExtractedEvent(
            filing_id=filing.id, company_key=filing.company_key, index=index, mention=mention, details=details,
            evidence_ok=evidence_found(mention.quote, pages, mention.page), model=model, schema_version="v2",
        ))
    return events


def extract_document_v1(filing: Filing, pages: list[str], llm: StructuredLLM, model: str) -> list[ExtractedEvent]:
    """The flat v1 schema of experiment 01: one call, one event, no quote."""
    text = "\n".join(pages)[:V1_MAX_CHARS]
    answer = llm(
        f"v1:{filing.id}",
        [{"role": "system", "content": SYSTEM_PROMPT_V1}, {"role": "user", "content": text}],
        EventV1,
    )
    event_type, details, invented = v1_to_v2(answer)
    mention = EventMention(type=event_type, quote="", page=1)
    return [ExtractedEvent(
        filing_id=filing.id, company_key=filing.company_key, index=0, mention=mention, details=details,
        evidence_ok=False, model=model, schema_version="v1", invented_extra=invented,
    )]
