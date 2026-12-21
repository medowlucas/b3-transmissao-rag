"""The three listed transmission companies covered by the project, keyed by their CVM code."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Company:
    key: str
    cvm_code: str
    name: str


COMPANIES: dict[str, Company] = {
    "TAESA": Company("TAESA", "20257", "Transmissora Aliança de Energia Elétrica S.A."),
    "ISA": Company("ISA", "18376", "ISA Energia Brasil S.A."),
    "ALUPAR": Company("ALUPAR", "21490", "Alupar Investimento S.A."),
}
