from datetime import date

from conftest import make_chunk

from b3tx.rag.answer import NOT_FOUND, AnswerOut, answer_question, build_messages
from b3tx.rag.search import Hit, SearchFilter

CHUNKS = [make_chunk(f"c{i}", f"texto {i}", company="ALUPAR" if i == 2 else "TAESA", delivered=date(2024, 1, i),
                     page=i, subject=f"Assunto {i}") for i in range(1, 6)]
BY_ID = {c.id: c for c in CHUNKS}


class Fixed:
    name = "fixed"

    def __init__(self, ids):
        self.ids, self.seen = ids, []

    def search(self, query, k, flt=None):
        self.seen.append((k, flt))
        return [Hit(chunk_id=i, score=1.0) for i in self.ids][:k]


class FakeLLM:
    model = "m"

    def __init__(self, out):
        self.out, self.calls = out, []

    def __call__(self, name, messages, schema):
        self.calls.append((name, messages, schema))
        return self.out


def ask(out, ids=("c1", "c2", "c3", "c4", "c5"), flt=None):
    llm = FakeLLM(out)
    return answer_question(llm, Fixed(list(ids)), BY_ID, "Qual a taxa?", flt=flt), llm


def test_no_hits_answers_not_found_without_calling_the_model():
    answer, llm = ask(AnswerOut(found=True, answer="x [1]", citations=[1]), ids=(),
                      flt=SearchFilter(companies=frozenset({"ISA"})))
    assert answer.text == NOT_FOUND and answer.found is False and llm.calls == []


def test_citations_map_to_sources():
    answer, _ = ask(AnswerOut(found=True, answer="A taxa é IPCA + 6,5% [2].", citations=[2]))
    [src] = answer.sources
    assert (src.n, src.chunk_id, src.page, src.url, src.company_key) == (2, "c2", 2, "http://cvm/c2", "ALUPAR")
    assert answer.found and answer.retrieved == ["c1", "c2", "c3", "c4", "c5"] and answer.model == "m"


def test_citations_written_only_in_the_text_count():
    answer, _ = ask(AnswerOut(found=True, answer="Foi em 2024 [3] e [1].", citations=[]))
    assert [s.n for s in answer.sources] == [1, 3]


def test_out_of_range_citation_is_dropped_and_counted():
    answer, _ = ask(AnswerOut(found=True, answer="x [1] [7]", citations=[1, 7]))
    assert [s.n for s in answer.sources] == [1] and answer.invalid_citations == 1


def test_answer_without_valid_citation_becomes_not_found():
    answer, _ = ask(AnswerOut(found=True, answer="A taxa é 6,5%.", citations=[]))
    assert (answer.found, answer.uncited, answer.text, answer.sources) == (False, True, NOT_FOUND, [])


def test_model_saying_not_found_gives_the_standard_text():
    answer, _ = ask(AnswerOut(found=False, answer="Os trechos não dizem.", citations=[]))
    assert (answer.found, answer.uncited, answer.text) == (False, False, NOT_FOUND)


def test_filter_and_k_go_to_the_search():
    retriever = Fixed(["c1"])
    flt = SearchFilter(companies=frozenset({"TAESA"}))
    answer_question(FakeLLM(AnswerOut(found=False, answer="", citations=[])), retriever, BY_ID, "q", k=3, flt=flt)
    assert retriever.seen == [(3, flt)]


def test_prompt_forbids_investment_advice_and_requires_citations():
    system = build_messages("q", CHUNKS[:2])[0]["content"].lower()
    assert "recomend" in system and "[n]" in system and "found" in system


def test_prompt_numbers_chunks_with_company_date_and_page():
    user = build_messages("Qual a taxa?", CHUNKS[:2])[1]["content"]
    assert "[1] Taesa · 2024-01-01 · Assunto 1 · página 1" in user
    assert "[2] Alupar · 2024-01-02 · Assunto 2 · página 2" in user
    assert user.rstrip().endswith("Pergunta: Qual a taxa?")


def test_answer_text_has_a_length_cap():
    assert AnswerOut.model_json_schema()["properties"]["answer"]["maxLength"] == 1200
