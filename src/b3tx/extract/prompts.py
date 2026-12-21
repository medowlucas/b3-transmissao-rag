"""Prompts for the two extraction steps (Portuguese, like the documents)."""

from __future__ import annotations

CLASSIFY_SYSTEM = """Você lê um fato relevante ou comunicado ao mercado de uma empresa de transmissão de energia
e lista TODOS os eventos corporativos que ele anuncia. Um documento pode anunciar vários eventos
(por exemplo, vários lotes ganhos no mesmo leilão) ou nenhum.

Tipos de evento:
- debt_issuance: emissão de dívida (debêntures, notas comerciais, CCB). Uma oferta pública de debêntures
  é debt_issuance, NUNCA share_offering.
- auction_won: lote ou projeto ganho em leilão de transmissão (ANEEL ou de outro país).
- operation_start: entrada em operação comercial de linha, subestação ou ativo.
- license: licença ambiental ou autorização obtida.
- share_offering: oferta de AÇÕES ou units (primária ou secundária), inclusive venda de ações por acionista.
- dividend_policy: declaração ou pagamento de dividendos ou juros sobre capital próprio.
- buyback: programa de recompra de ações.
- management_change: troca de diretor, conselheiro ou executivo.
- reorganization: incorporação, cisão, aquisição ou venda de participação, troca de controle.
- other: evento relevante que não cabe em nenhum dos tipos acima.

Cada evento aparece UMA vez: as séries de uma mesma emissão, o destino dos recursos e as condições da oferta
fazem parte do mesmo evento debt_issuance. Cada lote ou projeto ganho em leilão é um evento separado.

Para cada evento, copie em "quote" um trecho LITERAL do documento (sem mudar nenhuma palavra) que anuncia
o evento (uma frase curta, de até 40 palavras), e diga em "page" a página (marcada como [página N]) em que ele está.
Responda só com o JSON pedido."""

DETAILS_SYSTEM = """Você extrai os dados de UM evento corporativo de um documento de empresa de transmissão de energia.
O evento a extrair está indicado no fim da mensagem, com o tipo e um trecho do documento.
Use null quando o dado não estiver no texto. Não invente nem calcule valores.
Percentuais vão em porcentagem (IPCA + 6,4986% ao ano → 6.4986). Valores em reais vão por extenso
(R$ 850 milhões → 850000000). Datas no formato AAAA-MM-DD.
Numa emissão de dívida com várias séries, liste cada série separadamente.
Dívida: juros sobre o "Valor Nominal Unitário Atualizado" (atualização monetária pelo IPCA) são uma série IPCA,
com a taxa como spread_pct, mesmo que o texto chame os juros de "prefixados". "DI + X%" ou "Taxa DI" é CDI.
Só é "fixed" a série sem atualização monetária e sem DI. Debêntures incentivadas citam a Lei 12.431.
Taxa máxima, taxa teto ou intervalo de taxas antes do bookbuilding NÃO é a taxa da série: nesse caso use null.
Leilão: a "RAP vencedora" ou "Receita Anual Permitida" vai em annual_revenue_brl; o deságio em discount_pct.
Responda só com o JSON pedido."""


def document_text(pages: list[str], max_chars: int) -> str:
    parts = [f"[página {i}]\n{text.strip()}" for i, text in enumerate(pages, start=1)]
    return "\n\n".join(parts)[:max_chars]


def details_user(text: str, event_type: str, quote: str) -> str:
    return f"{text}\n\n---\nEvento a extrair: tipo {event_type}. Trecho: \"{quote}\""
