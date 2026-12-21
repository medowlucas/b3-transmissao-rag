import random
from collections import Counter
from datetime import date, timedelta

import pytest
from conftest import auction_event, debt_event, make_filing

from b3tx.eval.gold import GoldDocument, GoldEvent, load_gold, select_gold_sample, write_gold_template
from b3tx.extract.schemas import EventType, GenericEvent


def _filings_200():
    rng = random.Random(1)
    subjects = ["Emissão de Debêntures"] * 10 + ["Leilão de Transmissão"] * 5 + ["Pagamento de JCP"] * 185
    rng.shuffle(subjects)
    out = []
    for i, subject in enumerate(subjects):
        company = ["TAESA", "ISA", "ALUPAR"][i % 3]
        category = "Fato Relevante" if i % 4 == 0 else "Comunicado ao Mercado"
        out.append(make_filing(f"P{i:03d}", company=company, category=category, subject=subject,
                               delivered=date(2019, 1, 1) + timedelta(days=i * 9)))
    return out


FILINGS_200 = _filings_200()


def test_sample_is_deterministic_and_stratified():
    a, b = select_gold_sample(FILINGS_200, seed=21), select_gold_sample(FILINGS_200, seed=21)
    assert [f.id for f in a] == [f.id for f in b] and len(a) == 40
    assert sum(f.category == "Fato Relevante" for f in a) == 20
    assert sum("debênture" in f.subject.lower() for f in a) >= 8
    assert sum("leilão" in f.subject.lower() for f in a) >= 4
    assert len({f.id for f in a}) == 40


def test_sample_is_proportional_by_company_within_each_half():
    sample = select_gold_sample(FILINGS_200, seed=21)
    for category in ("Fato Relevante", "Comunicado ao Mercado"):
        counts = Counter(f.company_key for f in sample if f.category == category)
        assert max(counts.values()) - min(counts.values()) <= 2


def test_other_seed_gives_other_sample():
    assert {f.id for f in select_gold_sample(FILINGS_200, seed=21)} != {f.id for f in select_gold_sample(FILINGS_200, seed=7)}


def test_small_pool_returns_everything():
    assert len(select_gold_sample(FILINGS_200[:10], n=40)) == 10


def test_template_roundtrip(tmp_path):
    sample = [make_filing("F1"), make_filing("F2"), make_filing("F3")]
    events = {"F1-v1": [debt_event()], "F2-v1": [auction_event(filing_id="F2-v1")]}
    path = tmp_path / "extraction.jsonl"
    write_gold_template(sample, events, path)
    docs = load_gold(path, allow_unreviewed=True)
    assert [d.filing_id for d in docs] == ["F1-v1", "F2-v1", "F3-v1"]
    assert docs[0].events[0].details == debt_event().details and docs[2].events == []
    assert all(d.reviewed is False for d in docs)


def test_load_gold_refuses_unreviewed(tmp_path):
    path = tmp_path / "extraction.jsonl"
    reviewed = GoldDocument(filing_id="F1-v1", reviewed=True, events=[
        GoldEvent(type=EventType.buyback, details=GenericEvent(type="buyback", event_date=None, summary="x"))])
    pending = GoldDocument(filing_id="F2-v1", reviewed=False, events=[])
    path.write_text(reviewed.model_dump_json() + "\n" + pending.model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="F2-v1"):
        load_gold(path)
    assert [d.filing_id for d in load_gold(path, allow_unreviewed=True)] == ["F1-v1", "F2-v1"]
