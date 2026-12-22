from datetime import date

from b3tx.cvm.index import Filing
from b3tx.extract.pipeline import extract_document, extract_document_v1
from b3tx.extract.schema_v1 import EventV1
from b3tx.extract.schemas import AuctionWon, DebtIssuance, DocumentEvents, EventMention, EventType, GenericEvent


class FakeLLM:
    """Returns a fixed answer per call name and records which schema each call asked for."""

    def __init__(self, answers):
        self.answers = answers
        self.schemas = {}
        self.messages = {}

    def __call__(self, name, messages, schema):
        self.schemas[name] = schema
        self.messages[name] = messages
        return self.answers[name]


def filing(fid: str) -> Filing:
    protocol, version = fid, 1
    return Filing(protocol=protocol, version=version, cvm_code="21490", company_key="ALUPAR", category="Fato Relevante",
                  type="", subject="x", reference_date=None, delivered=date(2024, 10, 1), url="http://x")


def mention(t: str, quote: str, page: int = 1) -> EventMention:
    return EventMention(type=EventType(t), quote=quote, page=page)


def auction(lot: str) -> AuctionWon:
    return AuctionWon(type="auction_won", auction=None, lot=lot, annual_revenue_brl=None, discount_pct=None, capex_brl=None)


def debt() -> DebtIssuance:
    return DebtIssuance(type="debt_issuance", issue_number=15, bookbuilding_date=None, series=[])


def generic(t: str) -> GenericEvent:
    return GenericEvent(type=t, event_date=None, summary="x")


def test_one_document_many_events():
    llm = FakeLLM({
        "classify:F1-v1": DocumentEvents(events=[mention("auction_won", "lote 15"),
                                                 mention("auction_won", "projeto no Peru")]),
        "details:F1-v1:0": auction(lot="15"),
        "details:F1-v1:1": auction(lot="Peru-1"),
    })
    evs = extract_document(filing("F1"), ["...lote 15 ... projeto no Peru ..."], llm, "qwen3-14b")
    assert [e.details.lot for e in evs] == ["15", "Peru-1"] and [e.index for e in evs] == [0, 1]
    assert all(e.schema_version == "v2" and e.model == "qwen3-14b" and e.company_key == "ALUPAR" for e in evs)


def test_details_call_uses_schema_of_the_classified_type():
    llm = FakeLLM({"classify:F2-v1": DocumentEvents(events=[mention("debt_issuance", "15ª emissão")]),
                   "details:F2-v1:0": debt()})
    extract_document(filing("F2"), ["15ª emissão"], llm, "qwen3-14b")
    assert llm.schemas["details:F2-v1:0"] is DebtIssuance
    assert "15ª emissão" in llm.messages["details:F2-v1:0"][-1]["content"]


def test_generic_details_take_the_classified_type():
    llm = FakeLLM({"classify:F5-v1": DocumentEvents(events=[mention("buyback", "programa de recompra")]),
                   "details:F5-v1:0": generic("other")})
    [ev] = extract_document(filing("F5"), ["programa de recompra"], llm, "qwen3-14b")
    assert ev.details.type == "buyback"


def test_invented_quote_is_flagged_not_dropped():
    llm = FakeLLM({"classify:F3-v1": DocumentEvents(events=[mention("buyback", "frase que não está no texto")]),
                   "details:F3-v1:0": generic("buyback")})
    [ev] = extract_document(filing("F3"), ["programa de recompra aprovado"], llm, "qwen3-14b")
    assert ev.evidence_ok is False


def test_quote_matches_ignoring_case_spaces_and_wrong_page():
    llm = FakeLLM({"classify:F6-v1": DocumentEvents(events=[mention("buyback", "Programa  de\nRECOMPRA", page=1)]),
                   "details:F6-v1:0": generic("buyback")})
    [ev] = extract_document(filing("F6"), ["capa", "o programa de recompra aprovado"], llm, "qwen3-14b")
    assert ev.evidence_ok is True


def test_no_events_returns_empty_list():
    llm = FakeLLM({"classify:F4-v1": DocumentEvents(events=[])})
    assert extract_document(filing("F4"), ["nada"], llm, "qwen3-14b") == []
    assert list(llm.schemas) == ["classify:F4-v1"]


def test_v1_extraction_converts_and_counts_invented():
    answer = EventV1(tipo="provento", data_evento="2024-05-08", resumo="JCP", valor_brl=None, indexador="CDI",
                     spread_aa_pct=0.5, taxa_fixa_aa_pct=None)
    llm = FakeLLM({"v1:F7-v1": answer})
    [ev] = extract_document_v1(filing("F7"), ["juros sobre capital próprio"], llm, "qwen3-14b")
    assert ev.schema_version == "v1" and ev.mention.type == EventType.dividend_policy and ev.invented_extra == 2
    assert llm.schemas["v1:F7-v1"] is EventV1


def test_evidence_tolerates_typographic_quotes_and_a_typo():
    from b3tx.extract.pipeline import evidence_found
    page = 'promovido pela Agência Nacional de Energia Elétrica (“ANEEL”): debêntures em 2 (duas) séries, da Taesa'
    assert evidence_found('Agência Nacional de Energia Elétrica ("ANEEL")', [page], 1)
    assert evidence_found("debêntures em 2 (Duas) Sérias, da Taesa", [page], 1)


def test_evidence_rejects_a_paraphrase():
    from b3tx.extract.pipeline import evidence_found
    page = "O Conselho de Administração aprovou o programa de recompra de até 5 milhões de ações."
    assert not evidence_found("A companhia vai recomprar ações conforme aprovado pelo conselho", [page], 1)


def test_evidence_rejects_invented_sentence_on_a_long_page():
    from b3tx.extract.pipeline import evidence_found
    page = ("A Emissora comunica a seus acionistas e ao mercado em geral que concluiu o Procedimento de Bookbuilding "
            "das Debêntures da décima quinta emissão, em duas séries, cujos recursos líquidos serão destinados ao "
            "resgate antecipado da décima terceira emissão e aos projetos da Companhia, conforme a Escritura. ") * 20
    assert not evidence_found("A Companhia aprovou a distribuição de dividendos intercalares aos acionistas.", [page], 1)
    assert not evidence_found("A Emissora emitiu debêntures da décima quinta emissão em duas séries.", [page], 1)


def test_evidence_rejects_a_quote_with_a_swapped_digit():
    from b3tx.extract.pipeline import evidence_found
    page = "Sobre o Valor Nominal incidirão juros remuneratórios correspondentes a 6,4712% ao ano, base 252 Dias Úteis."
    assert evidence_found("juros remuneratórios correspondentes a 6,4712% ao ano", [page], 1)
    assert not evidence_found("juros remuneratórios correspondentes a 6,4721% ao ano", [page], 1)
    assert not evidence_found("juros remuneratorios correspondentes a 6,4721% ao ano", [page], 1)
