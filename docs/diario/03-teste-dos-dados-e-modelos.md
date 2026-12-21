# 03 · Teste dos dados da CVM e de 6 modelos locais (21/12/2026)

Antes de escrever código, meio dia para testar as duas suposições mais arriscadas do plano: **os documentos rendem
eventos interessantes?** e **um modelo local consegue extrair esses eventos?** Os scripts estão em
[`experimentos/01-teste-cvm/`](../../experimentos/01-teste-cvm/).

## Dados: a suposição se confirmou

Índice de documentos da CVM (`ipe_cia_aberta_2024.csv`, Portal de Dados Abertos):

| Empresa | Documentos em 2024 | Fatos relevantes |
|---|---|---|
| Taesa | 172 | 6 |
| ISA Energia | 168 | 3 |
| Alupar | 127 | 8 |

- Os **fatos relevantes** são eventos de verdade: leilões ganhos (Alupar: 9 projetos no Peru e no Chile), reorganização societária
  da Taesa, venda das ações da ISA pela Eletrobras, primeiro programa de recompra da Alupar.
- Os **comunicados ao mercado** trazem eventos operacionais (licença obtida, entrada em operação) e emissões de debêntures.
- **42 de 42 PDFs** baixaram direto da CVM, sem bloqueio, e **todos têm texto** (nenhum é digitalizado).
- Tabelas viram texto desalinhado com `pdftotext`: no leilão da Taesa, a receita anual e o deságio trocam de lugar.

**A surpresa:** os comunicados de debênture trazem a **taxa da dívida**. Alupar, 8ª emissão (out/2024): **IPCA + 6,4986%**.
Taesa, 15ª emissão: **CDI + 0,63%** e **IPCA + 5,8438%**. Isso dá ao projeto uma pergunta melhor: *quanto a mais que o
Tesouro as transmissoras pagam para pegar dinheiro emprestado?*

## Modelos: comparativo em 5 documentos

Mesmo pedido, mesmo esquema JSON (`response_format` com `json_schema`), temperatura 0, LM Studio numa RTX 5060 Ti de 16 GB.
Documentos: debênture IPCA (Alupar), debênture CDI + IPCA em duas séries (Taesa), leilão ANEEL (Taesa), oferta
secundária (ISA) e proposta de proventos (Taesa).

| Modelo | Tipo certo | Taxas da dívida (2 docs) | Inventou ou trocou campo | Tempo por documento* |
|---|---|---|---|---|
| **Qwen3 14B** | **5/5** | Taesa completa; Alupar sem o indexador | não | ~16 s (pensa antes: ~600 tokens) |
| gpt-oss 20B | 4/5 | as duas, com séries misturadas | **sim**: "CDI" em 3 docs sem dívida; trocou o vendedor da oferta | **~3 s** |
| Qwen2.5-Coder 32B | 3/5 | Alupar sem o indexador | não (mas chamou a receita do leilão de "deságio") | ~35 s |
| Mistral Small 3.2 24B | 3/5 | nenhuma | não | ~18 s |
| Gemma 3 12B | 3/5 | Taesa completa; Alupar sem o indexador | **sim**: pôs o deságio do leilão em "spread" | ~5 s |
| Qwen2.5 14B | 2/5 | só as taxas, sem indexador | não | ~10 s |

\* Com o modelo já carregado; o primeiro documento de cada modelo leva de 25 a 90 s a mais para carregar.

**Isto é um teste de 5 documentos com julgamento à mão, não uma avaliação.** Serve para escolher a direção, não para
publicar um ranking.

## O que o teste ensinou

1. **O erro mais comum é do esquema, não do modelo.** Quatro dos seis modelos chamaram a debênture de `oferta_acoes`: o texto
   diz "oferta pública de distribuição de debêntures", e o nome do tipo induz ao erro. Campos de dívida existindo em todo
   evento convidam o modelo a preenchê-los (o "CDI" inventado).
   → **Esquema por tipo de evento**: campos de dívida só em evento de dívida, com uma lista de séries.
2. **Tabela de PDF precisa de leitura própria**, não de texto corrido.
3. **Modelo menor ganhou dos maiores.** O Qwen3 14B, que raciocina antes de responder, foi o único com 5/5 no tipo.
   O gpt-oss 20B é 5 vezes mais rápido, mas inventa campos.
4. **O comparativo vira parte do projeto**: a avaliação da semana 2 repete este teste com gabarito marcado à mão,
   em mais documentos, medindo acerto por campo, dado inventado e tempo.
