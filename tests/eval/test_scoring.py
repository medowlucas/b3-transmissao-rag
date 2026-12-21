from datetime import date

import pytest

from b3tx.eval.gold import GoldDocument, GoldEvent
from b3tx.eval.scoring import DocScore, match_events, paired_difference, score_document, summarize
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import AuctionWon, DebtIssuance, DebtSeries, EventMention, EventType, GenericEvent


def series(indexer="IPCA", spread=6.4986, fixed=None, maturity=None, amount=None, incentivized=None):
    return DebtSeries(indexer=indexer, spread_pct=spread, fixed_rate_pct=fixed, maturity=maturity, amount_brl=amount,
                      incentivized=incentivized)


def debt(issue=15, s=None):
    return DebtIssuance(type="debt_issuance", issue_number=issue, bookbuilding_date=date(2024, 4, 16),
                        series=s if s is not None else [series()])


def auction(lot="3", auction_no="02/2024", rap=17_760_000.0):
    return AuctionWon(type="auction_won", auction=auction_no, lot=lot, annual_revenue_brl=rap, discount_pct=53.45,
                      capex_brl=None)


def generic(t, when=date(2024, 5, 8)):
    return GenericEvent(type=t, event_date=when, summary="x")


def gold_doc(events, fid="F1-v1"):
    return GoldDocument(filing_id=fid, reviewed=True, events=events)


def pred(t, details=None, schema_version="v2", invented_extra=0, index=0, fid="F1-v1"):
    details = details if details is not None else generic(t)
    return ExtractedEvent(filing_id=fid, company_key="TAESA", index=index,
                          mention=EventMention(type=EventType(t), quote="", page=1), details=details,
                          evidence_ok=True, model="m", schema_version=schema_version, invented_extra=invented_extra)


GOLD_DOC = gold_doc([GoldEvent(type="debt_issuance", details=debt()), GoldEvent(type="auction_won", details=auction())])


def pred_from(doc):
    return [pred(e.type.value, e.details, index=i) for i, e in enumerate(doc.events)]


def test_perfect_prediction():
    s = score_document(pred_from(GOLD_DOC), GOLD_DOC)
    assert s.fields_correct == s.fields_total and s.invented_fields == 0 and s.missed_events == s.extra_events == 0
    assert s.type_correct == s.type_total == 1 and s.matched_events == 2


def test_v1_invented_indexer_is_counted():
    gold = gold_doc([GoldEvent(type="dividend_policy", details=generic("dividend_policy"))])
    s = score_document([pred("dividend_policy", schema_version="v1", invented_extra=1)], gold)
    assert s.invented_fields == 1 and s.predicted_fields >= 1


def test_two_series_mixed_into_one_is_partial():
    gold = gold_doc([GoldEvent(type="debt_issuance", details=debt(s=[series("CDI", 0.63), series("IPCA", 5.8438)]))])
    s = score_document([pred("debt_issuance", debt(s=[series("IPCA", 5.8438)]))], gold)
    assert s.matched_events == 1 and 0 < s.fields_correct < s.fields_total
    assert s.fields_total - s.fields_correct == 2  # the missing CDI series: indexer and spread


def test_wrong_type_is_a_miss_and_an_extra():
    gold = gold_doc([GoldEvent(type="debt_issuance", details=debt())])
    s = score_document([pred("share_offering")], gold)
    assert (s.matched_events, s.missed_events, s.extra_events, s.type_correct) == (0, 1, 1, 0)


def test_invented_field_is_wrong_and_counted():
    gold = gold_doc([GoldEvent(type="auction_won", details=auction(rap=None))])
    s = score_document([pred("auction_won", auction())], gold)
    assert s.invented_fields == 1 and s.fields_total - s.fields_correct == 1


def test_numbers_within_tolerance_and_text_tokens_match():
    gold = gold_doc([GoldEvent(type="auction_won", details=auction(lot="3", auction_no="02/2024", rap=17_760_000.0))])
    near = auction(lot="Lote 3", auction_no="Leilão de Transmissão nº 02/2024", rap=17_760_000.0 * 1.0005)
    s = score_document([pred("auction_won", near)], gold)
    assert s.fields_correct == s.fields_total


def test_debt_matches_by_issue_number_then_order():
    gold = [GoldEvent(type="debt_issuance", details=debt(issue=8)), GoldEvent(type="debt_issuance", details=debt(issue=9))]
    pairs = match_events([pred("debt_issuance", debt(issue=9)), pred("debt_issuance", debt(issue=8), index=1)], gold)
    assert [(p.details.issue_number, g.details.issue_number) for p, g in pairs] == [(8, 8), (9, 9)]


def test_empty_document_predicted_empty_is_type_correct():
    s = score_document([], gold_doc([]))
    assert s.type_correct == s.type_total == 1 and s.fields_total == 0


def _scores():
    out = []
    for i in range(12):
        out.append(DocScore(filing_id=f"F{i}", type_correct=i % 3 != 0, type_total=1, fields_correct=4 + i % 3,
                            fields_total=7, invented_fields=i % 2, predicted_fields=6, missed_events=i % 4 == 0,
                            extra_events=i % 5 == 0, matched_events=2))
    return out


SCORES = _scores()


def test_summary_is_ratio_of_sums():
    s = summarize(SCORES)
    assert s["field_accuracy"].value == pytest.approx(sum(x.fields_correct for x in SCORES) / (7 * 12))
    assert set(s) == {"type_accuracy", "field_accuracy", "invented_field_rate", "event_recall", "event_precision"}


def test_bootstrap_ci_contains_point_and_is_reproducible():
    a = summarize(SCORES, seed=21)
    b = summarize(SCORES, seed=21)
    assert a == b and a["field_accuracy"].ci_low <= a["field_accuracy"].value <= a["field_accuracy"].ci_high
    assert a["field_accuracy"].ci_low < a["field_accuracy"].ci_high


def test_paired_difference_of_identical_runs_is_zero():
    d = paired_difference(SCORES, SCORES, "field_accuracy")
    assert d.value == 0 and d.ci_low == 0 and d.ci_high == 0


def test_paired_difference_sign_is_b_minus_a():
    better = [s.model_copy(update={"fields_correct": s.fields_total}) for s in SCORES]
    d = paired_difference(SCORES, better, "field_accuracy")
    assert d.value > 0 and d.ci_low > 0
