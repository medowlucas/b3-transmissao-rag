import re

from fastapi.testclient import TestClient

from b3tx.app.api import STATIC_DIR, create_app
from b3tx.app.snapshot import AppData


def _client():
    return TestClient(create_app(AppData(events=[], ntnb=[], spreads=[]), None, []))


def test_index_is_served_and_loads_only_local_assets():
    r = _client().get("/")
    assert r.status_code == 200 and "Transmissoras × Tesouro IPCA+" in r.text
    refs = re.findall(r'(?:src|href)="([^"]+)"', r.text)
    assert refs and all(not ref.startswith(("http:", "https:", "//")) for ref in refs)
    for ref in refs:
        assert _client().get(ref).status_code == 200, ref


def test_page_says_it_is_not_investment_advice():
    assert "Não é recomendação de investimento" in _client().get("/").text


def test_app_js_never_uses_innerHTML():
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "document.write" not in js
