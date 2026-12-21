"""The CVM IPE index: one CSV per year listing every filing of every listed company."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

import httpx
from pydantic import BaseModel

from b3tx.companies import Company

CATEGORIES = ("Fato Relevante", "Comunicado ao Mercado")
EXCLUDED_TYPE_PREFIX = "Apresentações a analistas"


class Filing(BaseModel):
    protocol: str
    version: int
    cvm_code: str
    company_key: str
    category: str
    type: str
    subject: str
    reference_date: date | None
    delivered: date
    url: str

    @property
    def id(self) -> str:
        return f"{self.protocol}-v{self.version}"


def index_url(year: int) -> str:
    return f"https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{year}.zip"


def download_index(year: int, dest: Path, client: httpx.Client, refresh: bool = False) -> Path:
    """Download the year's zip and extract its CSV into dest. Reuses an existing CSV unless `refresh`
    (the current year's index keeps growing)."""
    csv_path = dest / f"ipe_cia_aberta_{year}.csv"
    if csv_path.exists() and not refresh:
        return csv_path
    dest.mkdir(parents=True, exist_ok=True)
    response = client.get(index_url(year), follow_redirects=True, timeout=120)
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        csv_path.write_bytes(z.read(csv_path.name))
    return csv_path


def _date(value: str) -> date | None:
    value = (value or "").strip()
    return date.fromisoformat(value) if value else None


def load_filings(csv_paths: Iterable[Path], companies: Mapping[str, Company]) -> list[Filing]:
    """Filings of the given companies in the kept categories, one per protocol (latest version)."""
    by_code = {c.cvm_code.lstrip("0"): c for c in companies.values()}
    latest: dict[str, Filing] = {}
    for path in csv_paths:
        with open(path, encoding="latin-1", newline="") as f:
            for row in csv.DictReader(f, delimiter=";"):
                company = by_code.get(row["Codigo_CVM"].strip().lstrip("0"))
                if company is None or row["Categoria"] not in CATEGORIES:
                    continue
                if row["Tipo"].startswith(EXCLUDED_TYPE_PREFIX):
                    continue
                delivered = _date(row["Data_Entrega"])
                if delivered is None:
                    continue
                filing = Filing(
                    protocol=row["Protocolo_Entrega"].strip(),
                    version=int(row["Versao"]),
                    cvm_code=company.cvm_code,
                    company_key=company.key,
                    category=row["Categoria"],
                    type=row["Tipo"],
                    subject=row["Assunto"],
                    reference_date=_date(row["Data_Referencia"]),
                    delivered=delivered,
                    url=row["Link_Download"].strip(),
                )
                kept = latest.get(filing.protocol)
                if kept is None or filing.version > kept.version:
                    latest[filing.protocol] = filing
    return sorted(latest.values(), key=lambda f: (f.delivered, f.protocol))
