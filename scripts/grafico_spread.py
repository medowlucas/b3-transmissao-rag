"""Static chart: spread of each IPCA debenture series over the NTN-B, by company.

Reads docs/resultados/spreads.csv (b3tx spreads, with the hand-checked review) and writes
docs/resultados/spread-vs-ntnb.svg. Standard library only. The interactive chart is plan 3.

    uv run python scripts/grafico_spread.py
"""

import csv
import sys
from datetime import date
from pathlib import Path

SRC = Path("docs/resultados/spreads.csv")
OUT = Path("docs/resultados/spread-vs-ntnb.svg")

W, H = 960, 520
LEFT, RIGHT, TOP, BOTTOM = 64, 24, 96, 64
SURFACE, TEXT, TEXT2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
COMPANIES = [("TAESA", "Taesa", "#257de0"), ("ISA", "ISA Energia", "#f47230"), ("ALUPAR", "Alupar", "#00b894")]
X0, X1 = date(2019, 1, 1), date(2027, 1, 1)


def load(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["indexer"] == "IPCA" and r["spread_over_ntnb_pct"]]
    for r in rows:
        r["d"] = date.fromisoformat(r["ref_date"])
        r["y"] = float(r["spread_over_ntnb_pct"])
    return rows


def issue(r: dict) -> str:
    return f" {r['issue_number']}ª emissão" if r["issue_number"] else ""


def render(rows: list[dict]) -> str:
    lo = min(-1.5, min(r["y"] for r in rows) - 0.25)
    hi = max(2.5, max(r["y"] for r in rows) + 0.25)
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def sx(d: date) -> float:
        return LEFT + (d - X0).days / (X1 - X0).days * pw

    def sy(v: float) -> float:
        return TOP + (hi - v) / (hi - lo) * ph

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif" role="img" '
        f'aria-label="Spread das debêntures em IPCA das transmissoras sobre a NTN-B, 2019 a 2026">',
        f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
        f'<text x="{LEFT}" y="32" font-size="19" font-weight="600" fill="{TEXT}">'
        "As transmissoras passaram a captar abaixo do Tesouro IPCA+</text>",
        f'<text x="{LEFT}" y="56" font-size="13.5" fill="{TEXT2}">Taxa de cada série de debênture em IPCA menos '
        "a NTN-B de vencimento mais próximo, na data do bookbuilding (pontos percentuais)</text>",
    ]
    step = 0.5
    v = (int(lo / step) - 1) * step
    while v <= hi:
        if v >= lo:
            y = sy(v)
            out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
            label = f"{v:+.1f}".replace(".", ",").replace("+0,0", "0")
            out.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" font-size="12" fill="{TEXT2}" '
                       f'text-anchor="end">{label}</text>')
        v += step
    for year in range(X0.year, X1.year):
        x = sx(date(year, 7, 1))
        out.append(f'<text x="{x:.1f}" y="{H - BOTTOM + 22}" font-size="12" fill="{TEXT2}" '
                   f'text-anchor="middle">{year}</text>')
        tick = sx(date(year, 1, 1))
        out.append(f'<line x1="{tick:.1f}" x2="{tick:.1f}" y1="{H - BOTTOM}" y2="{H - BOTTOM + 5}" stroke="{TEXT2}"/>')
    out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{H - BOTTOM}" y2="{H - BOTTOM}" stroke="{TEXT2}"/>')
    y0 = sy(0)
    out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="{TEXT2}" '
               'stroke-width="1.5" stroke-dasharray="6 4"/>')
    out.append(f'<text x="{W - RIGHT}" y="{y0 - 7:.1f}" font-size="12" fill="{TEXT2}" text-anchor="end">'
               "mesma taxa da NTN-B (spread 0)</text>")
    for key, _, color in COMPANIES:
        for r in sorted((r for r in rows if r["company_key"] == key), key=lambda r: r["d"]):
            out.append(f'<circle cx="{sx(r["d"]):.1f}" cy="{sy(r["y"]):.1f}" r="5.5" fill="{color}" '
                       f'stroke="{SURFACE}" stroke-width="2"><title>{key}{issue(r)}, '
                       f'{r["ref_date"]}: {r["y"]:+.2f} p.p.</title></circle>')
    lx = LEFT
    for key, name, color in COMPANIES:
        n = sum(r["company_key"] == key for r in rows)
        out.append(f'<circle cx="{lx + 6}" cy="76" r="5.5" fill="{color}"/>')
        label = f"{name} ({n})"
        out.append(f'<text x="{lx + 17}" y="80.5" font-size="13" fill="{TEXT}">{label}</text>')
        lx += 17 + 7.4 * len(label) + 22
    out.append(f'<text x="{LEFT}" y="{H - 14}" font-size="11.5" fill="{TEXT2}">Fonte: fatos relevantes e comunicados '
               "da CVM (extraídos pelo qwen3-14b e conferidos à mão) e taxas do Tesouro Direto. "
               "Não é recomendação de investimento.</text>")
    out.append("</svg>")
    return "\n".join(out)


def main() -> int:
    rows = load(SRC)
    if not rows:
        print(f"no IPCA series in {SRC}", file=sys.stderr)
        return 1
    OUT.write_text(render(rows), encoding="utf-8")
    print(f"series={len(rows)} -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
