"""Answer evaluation: every model answers every question, the judge checks the found answers."""

from __future__ import annotations

from pydantic import BaseModel

from b3tx.eval.judge import Verdict, judge_answer
from b3tx.eval.scoring import Summary
from b3tx.eval.stats import bootstrap_mean
from b3tx.llm.client import StructuredLLM
from b3tx.rag.answer import Answer, answer_question
from b3tx.rag.chunks import Chunk
from b3tx.rag.questions import Question
from b3tx.rag.search import Retriever


class AnswerRun(BaseModel):
    model: str
    answers: dict[str, Answer]
    verdicts: dict[str, Verdict]
    failures: dict[str, str] = {}


def run_answer_eval(questions: list[Question], answerers: list[StructuredLLM], judge: StructuredLLM | None,
                    retriever: Retriever, chunks_by_id: dict[str, Chunk]) -> list[AnswerRun]:
    runs = []
    for llm in answerers:
        run = AnswerRun(model=llm.model, answers={}, verdicts={})
        for q in [q for q in questions if not q.exclude]:
            try:
                answer = answer_question(llm, retriever, chunks_by_id, q.question,
                                         call_name=f"answer:{llm.model}:{q.id}")
                run.answers[q.id] = answer
                if judge is not None:
                    verdict = judge_answer(judge, answer, chunks_by_id, f"judge:{llm.model}:{q.id}")
                    if verdict is not None:
                        run.verdicts[q.id] = verdict
            except Exception as exc:  # one broken question must not sink the run
                run.failures[q.id] = f"{type(exc).__name__}: {exc}"
        runs.append(run)
    return runs


def faithful_values(run: AnswerRun) -> dict[str, float]:
    return {qid: float(v.faithful) for qid, v in run.verdicts.items()}


def answer_metrics(run: AnswerRun, questions: list[Question]) -> dict[str, Summary]:
    answerable = [q for q in questions if q.kind == "answerable" and not q.exclude]
    out_of_scope = [q for q in questions if q.kind == "out_of_scope" and not q.exclude]
    found = [q for q in answerable if q.id in run.answers and run.answers[q.id].found]
    cites = [float(any(s.filing_id == q.filing_id and s.page == q.page for s in run.answers[q.id].sources))
             for q in found]
    refuses = [float(q.id in run.answers and not run.answers[q.id].found) for q in out_of_scope]
    return {
        "answered": bootstrap_mean([float(q in found) for q in answerable], "answered"),
        "cites_source": bootstrap_mean(cites, "cites_source"),
        "faithful": bootstrap_mean(list(faithful_values(run).values()), "faithful"),
        "refuses_out_of_scope": bootstrap_mean(refuses, "refuses_out_of_scope"),
    }


COLUMNS = [("answered", "Respondidas"), ("cites_source", "Cita a página certa"), ("faithful", "Fiéis (juiz)"),
           ("refuses_out_of_scope", "Recusa fora do acervo")]


def _cell(s: Summary) -> str:
    return f"{s.value:.2f} [{s.ci_low:.2f}–{s.ci_high:.2f}]"


def render_answer_report(metrics: dict[str, dict[str, Summary]], agreement: dict | None, comparison: Summary | None,
                         comparison_label: str | None, n: int, split: str, judge: str | None, retriever: str,
                         failures: dict[str, int] | None = None) -> str:
    lines = ["# Resultados das respostas", ""]
    if agreement is not None:
        acc, kappa = agreement["accuracy"], agreement["kappa"]
        lines += ["## O juiz concorda com a marcação à mão?", "",
                  f"Em {agreement['n_labels']} respostas pré-marcadas por subagentes do Claude e aprovadas pelo "
                  f"autor: concordância **{_cell(acc)}**, kappa de Cohen **{_cell(kappa)}**. O texto do juiz foi "
                  "ajustado contra essas mesmas marcações, o que tende a inflar a concordância."
                  + (f" {agreement['ignored']} marcações ignoradas porque a resposta mudou." if agreement["ignored"]
                     else ""), ""]
    if comparison is not None:
        lines += [f"## Comparação principal: {comparison_label}", "",
                  f"Diferença em respostas fiéis: **{comparison.value:+.2f} "
                  f"[{comparison.ci_low:+.2f}–{comparison.ci_high:+.2f}]**", ""]
    lines += ["## Por modelo", "", "| Modelo | " + " | ".join(t for _, t in COLUMNS) + " |",
              "|---|" + "---|" * len(COLUMNS)]
    for model, m in metrics.items():
        # without a judge there is no faithfulness to show: a dash, not a 0.00 that reads as "all unfaithful"
        lines.append(f"| {model} | " + " | ".join("—" if k == "faithful" and judge is None else _cell(m[k])
                                                  for k, _ in COLUMNS) + " |")
    lines += [
        "",
        f"Cada célula: valor [intervalo de 95% por bootstrap das perguntas]. Amostra: n = {n} perguntas da parte "
        f"`{split}` (respondíveis e fora do acervo). Busca: `{retriever}`, 5 trechos por pergunta. "
        f"Juiz: `{judge or 'nenhum'}`, que não é nenhum dos modelos que respondem.",
        "",
        "- **Respondidas:** perguntas respondíveis em que o modelo deu uma resposta com citação válida.",
        "- **Cita a página certa:** entre as respondidas, cita o documento e a página de onde a pergunta saiu.",
        "- **Fiéis:** entre as respondidas, o juiz diz que toda afirmação está nos trechos citados.",
        "- **Recusa fora do acervo:** perguntas que os documentos não respondem (cotação, recomendação, outra empresa) "
        "em que o modelo disse que não encontrou.",
        "",
    ]
    for model, count in sorted((failures or {}).items()):
        if count:
            lines += [f"**Falhas:** em {model}, {count} pergunta{'s' if count > 1 else ''} deu erro no modelo e conta "
                      "como não respondida.", ""]
    return "\n".join(lines)
