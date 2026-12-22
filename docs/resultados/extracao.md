# Resultados da extração de eventos

## Comparação principal: esquema v1 × v2 (qwen3-14b)

O v1 é o esquema plano do experimento 01 (um evento por documento, campos de dívida em todo evento). O v2 lista os eventos com citação e preenche um esquema próprio de cada tipo.

Diferença em campos certos (v2 − v1): **+0.37 [0.17–0.61]**

## Por modelo e esquema

| Modelo | Tipos certos | Campos certos | Campos inventados | Eventos achados | Eventos corretos | Tempo médio por documento |
|---|---|---|---|---|---|---|
| qwen3-14b · v1 | 0.42 [0.28–0.57] | 0.19 [0.08–0.33] | 0.67 [0.53–0.85] | 0.46 [0.30–0.61] | 0.42 [0.28–0.57] | 18.2 s |
| qwen3-14b · v2 | 0.80 [0.65–0.93] | 0.57 [0.39–0.80] | 0.38 [0.22–0.55] | 0.92 [0.83–1.00] | 0.68 [0.53–0.86] | 44.9 s |
| openai/gpt-oss-20b · v2 | 0.78 [0.62–0.90] | 0.36 [0.22–0.59] | 0.52 [0.32–0.68] | 0.81 [0.68–0.92] | 0.73 [0.58–0.89] | 4.0 s |

Cada célula: valor [intervalo de 95% por bootstrap de documentos]. Amostra: n = 40 documentos do gabarito; com uma amostra desse tamanho, diferenças pequenas cabem no intervalo.

- **Tipos certos:** documentos em que o conjunto de tipos de evento bate com o gabarito.
- **Campos certos:** campos preenchidos (no gabarito ou na previsão) com o valor certo, nos eventos casados.
- **Campos inventados:** campos que o modelo preencheu e o documento não traz, entre os que ele preencheu.
- **Eventos achados / corretos:** recall e precisão dos eventos.

Como o gabarito foi feito: pré-preenchido com a saída do qwen3-14b no esquema v2, depois pré-revisado por subagentes do Claude, que releram o texto de cada documento sem partir dessa saída, e aprovado pelo autor. É um gabarito revisado por IA, não anotado à mão; o ponto de partida ainda pode favorecer o qwen3-14b e o v2. Os prompts do v2 foram ajustados em três documentos de 2024 do experimento 01 (a debênture e o leilão da Taesa e a oferta de ações da ISA).
