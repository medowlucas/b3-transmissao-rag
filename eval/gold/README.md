# Gabarito

Aqui ficam as respostas certas, conferidas à mão, contra as quais a extração é medida. Os arquivos são versionados:
quem clonar o repositório roda a avaliação com o mesmo gabarito.

| Arquivo | O que é | Quem preenche |
|---|---|---|
| `extraction.jsonl` | 40 documentos sorteados, com os eventos certos de cada um | gerado por `b3tx gold-template`, revisado à mão |
| `debt_review.jsonl` | cada série de dívida extraída, com a taxa conferida | gerado por `b3tx debt-review-template`, conferido à mão |

## Como a amostra é sorteada

`b3tx gold-template` sorteia 40 documentos com semente fixa (21), então o sorteio se repete igual:

- metade fatos relevantes, metade comunicados ao mercado;
- dentro de cada metade, proporcional ao número de documentos de cada empresa;
- pelo menos 8 documentos cujo assunto fala de debêntures e 4 de leilão, para a dívida e os leilões terem casos suficientes.

Cada linha já vem preenchida com o que o modelo extraiu e com `"reviewed": false`. O comando se recusa a sobrescrever
o arquivo se ele já existir, para não apagar uma revisão.

## Como revisar `extraction.jsonl`

Uma linha por documento. Para cada uma:

1. Abra o documento pelo `url` (link da CVM).
2. Confira cada evento de `events`:
   - **tipo errado:** corrija `type` e também o `type` dentro de `details`;
   - **campo errado:** corrija o valor; **dado que não está no documento** fica `null`;
   - **evento inventado:** apague o evento;
   - **evento que faltou:** acrescente, no mesmo formato.
3. Mude `"reviewed"` para `true`.

Regras de preenchimento, para o gabarito ficar consistente:

- Percentuais em porcentagem: IPCA + 6,4986% ao ano vira `"spread_pct": 6.4986`.
- Valores em reais por extenso: R$ 850 milhões vira `850000000`.
- Datas no formato `AAAA-MM-DD`.
- Juros sobre o "Valor Nominal Unitário Atualizado" são série `IPCA`, mesmo quando o texto fala em "juros prefixados".
- As séries de uma mesma emissão ficam num evento só; cada lote ganho em leilão é um evento separado.
- `summary` não é pontuado: não precisa reescrever.

A avaliação só roda quando todos os documentos estão com `"reviewed": true`.

## Como conferir `debt_review.jsonl`

Uma linha por série de dívida. Confira `corrected` contra o documento (indexador, taxa, vencimento, valor, se é
incentivada pela Lei 12.431), corrija o que estiver errado e mude `"verified"` para `true`. A correção só vale
depois de `"verified": true`.

Uma mesma emissão costuma aparecer em vários documentos (aprovação, resultado do bookbuilding, encerramento). Mantenha
a série do documento com a taxa final e marque as repetições com `"exclude": true`. Faça o mesmo com uma série cuja
taxa é só o teto ou o intervalo anterior ao bookbuilding. No gráfico, só as séries
conferidas aparecem sem o selo "extraído por IA".
