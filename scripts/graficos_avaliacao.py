"""Static charts of the three evaluations: each metric with its 95% bootstrap interval, one row per metric.

Reads docs/resultados/{extracao,busca,respostas}.json and writes docs/resultados/avaliacao-*.svg.
Standard library only; the output depends only on the JSON, so running it twice gives the same bytes.

    uv run python scripts/graficos_avaliacao.py
"""

import json
import sys
from pathlib import Path

RESULTS = Path("docs/resultados")

W = 860
LEFT, RIGHT, TOP, BOTTOM = 210, 64, 92, 48
SERIES_GAP, ROW_PAD = 20, 18
SURFACE, TEXT, TEXT2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
COLORS = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, validated light
SHAPES = ["circle", "square", "diamond"]  # second encoding, so identity is never color alone
FONT = "font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def pt(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def marker(shape: str, cx: float, cy: float, color: str) -> str:
    ring = f'stroke="{SURFACE}" stroke-width="2"'
    if shape == "circle":
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="{color}" {ring}/>'
    if shape == "square":
        return f'<rect x="{cx - 5:.1f}" y="{cy - 5:.1f}" width="10" height="10" rx="1.5" fill="{color}" {ring}/>'
    d = f"M{cx:.1f},{cy - 6.5:.1f} L{cx + 6.5:.1f},{cy:.1f} L{cx:.1f},{cy + 6.5:.1f} L{cx - 6.5:.1f},{cy:.1f} Z"
    return f'<path d="{d}" fill="{color}" {ring}/>'


def render(title: str, subtitle: str, series: list[str], metrics: list[tuple[str, str, list[dict]]]) -> str:
    """metrics: (label, note, one {value, ci_low, ci_high} per series)."""
    row_h = SERIES_GAP * len(series) + ROW_PAD
    h = TOP + row_h * len(metrics) + BOTTOM
    pw = W - LEFT - RIGHT

    def x(v: float) -> float:
        return LEFT + v * pw

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" '
        f'aria-label="{esc(title)}" style="{FONT}">',
        f'<rect width="{W}" height="{h}" fill="{SURFACE}"/>',
        f'<text x="24" y="32" font-size="18" font-weight="600" fill="{TEXT}">{esc(title)}</text>',
        f'<text x="24" y="54" font-size="13" fill="{TEXT2}">{esc(subtitle)}</text>',
    ]
    # legend, one row above the plot
    lx = 24
    for i, name in enumerate(series):
        out.append(marker(SHAPES[i], lx + 6, 76, COLORS[i]))
        out.append(f'<text x="{lx + 18}" y="80" font-size="13" fill="{TEXT}">{esc(name)}</text>')
        lx += 30 + 7.2 * len(name)
    plot_top, plot_bottom = TOP, TOP + row_h * len(metrics)
    for t in (0, 0.25, 0.5, 0.75, 1):
        out.append(f'<line x1="{x(t):.1f}" y1="{plot_top}" x2="{x(t):.1f}" y2="{plot_bottom}" stroke="{GRID}"/>')
        out.append(f'<text x="{x(t):.1f}" y="{plot_bottom + 20}" font-size="12" fill="{TEXT2}" '
                   f'text-anchor="middle">{pt(t)}</text>')
    for m, (label, note, cells) in enumerate(metrics):
        top = plot_top + m * row_h
        if m:
            out.append(f'<line x1="24" y1="{top}" x2="{W - RIGHT}" y2="{top}" stroke="{GRID}"/>')
        mid = top + row_h / 2
        out.append(f'<text x="24" y="{mid - (2 if note else -4):.1f}" font-size="14" fill="{TEXT}">{esc(label)}</text>')
        if note:
            out.append(f'<text x="24" y="{mid + 15:.1f}" font-size="12" fill="{TEXT2}">{esc(note)}</text>')
        for i, c in enumerate(cells):
            cy = top + ROW_PAD / 2 + SERIES_GAP * (i + 0.5)
            out.append(f'<line x1="{x(c["ci_low"]):.1f}" y1="{cy:.1f}" x2="{x(c["ci_high"]):.1f}" y2="{cy:.1f}" '
                       f'stroke="{COLORS[i]}" stroke-width="2" stroke-linecap="round"/>')
            out.append(marker(SHAPES[i], x(c["value"]), cy, COLORS[i]))
            out.append(f'<text x="{x(c["ci_high"]) + 8:.1f}" y="{cy + 4:.1f}" font-size="12" '
                       f'fill="{TEXT2}">{pt(c["value"])}</text>')
    out.append(f'<text x="{W - RIGHT}" y="{h - 8}" font-size="11" fill="{TEXT2}" text-anchor="end">'
               f'ponto = valor · traço = intervalo de 95% (bootstrap)</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def extraction(d: dict) -> str:
    runs = [("Qwen3 14B · v2", "qwen3-14b · v2"), ("gpt-oss 20B · v2", "openai/gpt-oss-20b · v2"),
            ("Qwen3 14B · v1", "qwen3-14b · v1")]
    rows = [("Tipos certos", "", "type_accuracy"), ("Campos certos", "", "field_accuracy"),
            ("Campos inventados", "menor é melhor", "invented_field_rate"), ("Eventos achados", "", "event_recall")]
    return render("Extração de eventos", f"{d['n_docs']} documentos com gabarito · v1 = esquema plano, "
                  "v2 = um esquema por tipo de evento", [r[0] for r in runs],
                  [(lab, note, [d["runs"][k]["summary"][key] for _, k in runs]) for lab, note, key in rows])


def retrieval(d: dict) -> str:
    runs = [("BM25", "bm25"), ("Vetorial (bge-m3)", "vector:text-embedding-bge-m3"),
            ("Híbrida (RRF)", "hybrid:text-embedding-bge-m3")]
    rows = [("Acerto nos 5 primeiros", "hit_at_5"), ("MRR@10", "mrr_at_10")]
    return render("Busca nos documentos", f"{d['n']} perguntas do test · acerto = trazer a página de onde a "
                  "pergunta saiu", [r[0] for r in runs],
                  [(lab, "", [d["runs"][k][key] for _, k in runs]) for lab, key in rows])


def answers(d: dict) -> str:
    runs = [("Qwen3 14B", "qwen3-14b"), ("gpt-oss 20B", "openai/gpt-oss-20b")]
    rows = [("Respondidas", "", "answered"), ("Cita a página certa", "", "cites_source"),
            ("Fiéis à fonte", "juiz: Mistral Small 24B", "faithful")]
    return render("Respostas com citação", f"{d['n']} perguntas do test · busca híbrida, 5 trechos por pergunta",
                  [r[0] for r in runs], [(lab, note, [d["runs"][k][key] for _, k in runs]) for lab, note, key in rows])


CHARTS = {"avaliacao-extracao.svg": ("extracao.json", extraction), "avaliacao-busca.svg": ("busca.json", retrieval),
          "avaliacao-respostas.svg": ("respostas.json", answers)}


def build(results: Path = RESULTS) -> dict[str, str]:
    return {out: fn(json.loads((results / src).read_text(encoding="utf-8"))) for out, (src, fn) in CHARTS.items()}


def main() -> int:
    for name, svg in build().items():
        (RESULTS / name).write_text(svg, encoding="utf-8", newline="\n")
        print("wrote", RESULTS / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
