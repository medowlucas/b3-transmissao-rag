# Resultados da busca

## Comparação principal: hybrid:text-embedding-bge-m3 × bm25

Diferença em acerto nos 5 primeiros: **+0.07 [+0.01–+0.15]**

## Por busca

| Busca | Acerto nos 5 primeiros | MRR@10 |
|---|---|---|
| bm25 | 0.85 [0.76–0.93] | 0.70 [0.61–0.78] |
| vector:text-embedding-bge-m3 | 0.91 [0.84–0.97] | 0.79 [0.71–0.87] |
| hybrid:text-embedding-bge-m3 | 0.93 [0.87–0.99] | 0.80 [0.72–0.87] |

Cada célula: valor [intervalo de 95% por bootstrap das perguntas]. Amostra: n = 68 perguntas da parte `test`, geradas pelo modelo local a partir de trechos sorteados, pré-revisadas por subagentes do Claude contra o texto da página e aprovadas pelo autor. A busca roda sem filtro de empresa ou período; um resultado conta como certo quando vem do mesmo documento e da mesma página.

- **Acerto nos 5 primeiros:** a página de onde a pergunta saiu está entre os 5 primeiros trechos.
- **MRR@10:** média de 1/posição dessa página nos 10 primeiros (0 se não aparece).
