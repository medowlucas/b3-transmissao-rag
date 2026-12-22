"""Markdown report of the extraction evaluation (Portuguese, for the repository)."""

from __future__ import annotations

from b3tx.eval.scoring import Summary

COLUMNS = [
    ("type_accuracy", "Tipos certos"),
    ("field_accuracy", "Campos certos"),
    ("invented_field_rate", "Campos inventados"),
    ("event_recall", "Eventos achados"),
    ("event_precision", "Eventos corretos"),
]


def _cell(s: Summary, signed: bool = False) -> str:
    value = f"{s.value:+.2f}" if signed else f"{s.value:.2f}"
    return f"{value} [{s.ci_low:.2f}–{s.ci_high:.2f}]"


def render_report(
    runs: dict[str, dict[str, Summary]],
    comparison: Summary | None,
    latency_s: dict[str, float],
    n_docs: int = 40,
    comparison_model: str = "qwen3-14b",
) -> str:
    lines = ["# Resultados da extração de eventos", ""]
    if comparison is not None:
        lines += [
            f"## Comparação principal: esquema v1 × v2 ({comparison_model})",
            "",
            "O v1 é o esquema plano do experimento 01 (um evento por documento, campos de dívida em todo evento). "
            "O v2 lista os eventos com citação e preenche um esquema próprio de cada tipo.",
            "",
            f"Diferença em campos certos (v2 − v1): **{_cell(comparison, signed=True)}**",
            "",
        ]
    lines += [
        "## Por modelo e esquema",
        "",
        "| Modelo | " + " | ".join(label for _, label in COLUMNS) + " | Tempo médio por documento |",
        "|---|" + "---|" * len(COLUMNS) + "---|",
    ]
    for run, summary in runs.items():
        latency = f"{latency_s[run]:.1f} s" if run in latency_s else "—"
        lines.append(f"| {run} | " + " | ".join(_cell(summary[key]) for key, _ in COLUMNS) + f" | {latency} |")
    lines += [
        "",
        f"Cada célula: valor [intervalo de 95% por bootstrap de documentos]. Amostra: n = {n_docs} documentos "
        "do gabarito; com uma amostra desse tamanho, diferenças pequenas cabem no intervalo.",
        "",
        "- **Tipos certos:** documentos em que o conjunto de tipos de evento bate com o gabarito.",
        "- **Campos certos:** campos preenchidos (no gabarito ou na previsão) com o valor certo, nos eventos casados.",
        "- **Campos inventados:** campos que o modelo preencheu e o documento não traz, entre os que ele preencheu.",
        "- **Eventos achados / corretos:** recall e precisão dos eventos.",
        "",
        "Como o gabarito foi feito: pré-preenchido com a saída do qwen3-14b no esquema v2, depois pré-revisado por "
        "subagentes do Claude, que releram o texto de cada documento sem partir dessa saída, e aprovado pelo autor. "
        "É um gabarito revisado por IA, não anotado à mão; o ponto de partida ainda pode favorecer o qwen3-14b e o v2. "
        "Os prompts do v2 foram ajustados em três documentos de 2024 "
        "do experimento 01 (a debênture e o leilão da Taesa e a oferta de ações da ISA).",
        "",
    ]
    return "\n".join(lines)
