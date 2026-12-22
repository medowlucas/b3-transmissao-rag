import json
from datetime import date

import pytest
from conftest import make_chunk

from b3tx.rag.questions import (
    OUT_OF_SCOPE,
    GeneratedQuestion,
    generate_questions,
    load_questions,
    sample_chunks,
    split_for,
    write_questions_template,
)


class FakeLLM:
    def __init__(self):
        self.calls = []

    def __call__(self, name, messages, schema):
        self.calls.append((name, messages, schema))
        return GeneratedQuestion(question=f"Pergunta sobre {name}?", answer="Resposta.")


def chunks_for(companies=("TAESA", "ISA", "ALUPAR"), per=5):
    return [make_chunk(f"{co}{i}", "texto longo " * 40, company=co, delivered=date(2019 + i, 1, 1),
                       filing_id=f"{co}-{i}-v1", page=2)
            for co in companies for i in range(per)]


def test_generated_question_keeps_the_source():
    [chunk] = chunks_for(("ALUPAR",), per=1)
    [q] = [q for q in generate_questions(FakeLLM(), [chunk]) if q.kind == "answerable"]
    assert (q.id, q.filing_id, q.page, q.company_key) == ("q-ALUPAR0", "ALUPAR-0-v1", 2, "ALUPAR")
    assert q.reviewed is False and q.reference_answer == "Resposta." and q.split == split_for(q.id)


def test_out_of_scope_questions_are_added():
    questions = generate_questions(FakeLLM(), chunks_for(per=1))
    oos = [q for q in questions if q.kind == "out_of_scope"]
    assert len(OUT_OF_SCOPE) == 10 and [q.id for q in oos] == [f"oos-{i:02d}" for i in range(1, 11)]
    assert all(q.filing_id is None and q.page is None for q in oos)
    assert len(questions) == 3 + 10


def test_split_is_stable_and_about_30_percent_dev():
    assert split_for("q-x") == split_for("q-x")
    share = sum(split_for(f"q-{i}") == "dev" for i in range(1000)) / 1000
    assert 0.2 <= share <= 0.4


def test_sample_spreads_over_companies_and_never_repeats_a_document():
    chunks = chunks_for() + [make_chunk("dup", "texto longo " * 40, filing_id="TAESA-0-v1")]
    sample = sample_chunks(chunks, n=6, seed=21)
    assert len(sample) == 6 and len({c.filing_id for c in sample}) == 6
    assert {c.company_key for c in sample} == {"TAESA", "ISA", "ALUPAR"}


def test_sample_skips_short_chunks():
    assert sample_chunks([make_chunk("s", "curto " * 10)], n=5, seed=21) == []


def test_prompt_asks_for_company_and_subject_and_no_mention_of_the_excerpt():
    llm = FakeLLM()
    generate_questions(llm, chunks_for(("TAESA",), per=1))
    name, messages, schema = llm.calls[0]
    system = messages[0]["content"].lower()
    assert name == "question:TAESA0" and schema is GeneratedQuestion
    assert "empresa" in system and "trecho" in system and "não" in system
    assert "Taesa" in messages[1]["content"]


def test_template_refuses_to_overwrite_and_load_refuses_pending(tmp_path):
    path = tmp_path / "q.jsonl"
    questions = generate_questions(FakeLLM(), chunks_for(per=1))
    write_questions_template(path, questions)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 13
    with pytest.raises(FileExistsError):
        write_questions_template(path, questions)
    with pytest.raises(ValueError, match="13 unreviewed"):
        load_questions(path)
    assert len(load_questions(path, allow_unreviewed=True)) == 13
    lines = [json.loads(line) | {"reviewed": True} for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")
    assert len(load_questions(path)) == 13


def test_generated_text_has_length_caps():
    props = GeneratedQuestion.model_json_schema()["properties"]
    assert props["question"]["maxLength"] == 300 and props["answer"]["maxLength"] == 400


def test_exclude_defaults_to_false():
    [q] = [q for q in generate_questions(FakeLLM(), chunks_for(("ISA",), per=1)) if q.kind == "answerable"]
    assert q.exclude is False and q.note is None
