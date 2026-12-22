import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("graficos_avaliacao", ROOT / "scripts" / "graficos_avaliacao.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_published_evaluation_charts_match_the_published_numbers():
    built = _script().build(ROOT / "docs" / "resultados")
    assert len(built) == 3
    for name, svg in built.items():
        path = ROOT / "docs" / "resultados" / name
        assert path.exists(), f"{name} não foi gerado: uv run python scripts/graficos_avaliacao.py"
        assert path.read_text(encoding="utf-8") == svg, f"{name} está desatualizado"


def test_chart_writes_each_value_next_to_its_point():
    svg = _script().build(ROOT / "docs" / "resultados")["avaliacao-busca.svg"]
    for value in ("0,85", "0,91", "0,93", "0,70", "0,79", "0,80"):
        assert f">{value}</text>" in svg
