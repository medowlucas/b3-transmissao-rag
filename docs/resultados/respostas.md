# Resultados das respostas

## O juiz concorda com a marcação à mão?

Em 30 respostas pré-marcadas por subagentes do Claude e aprovadas pelo autor: concordância **0.97 [0.90–1.00]**, kappa de Cohen **0.65 [0.00–1.00]**. O texto do juiz foi ajustado contra essas mesmas marcações, o que tende a inflar a concordância.

## Comparação principal: openai/gpt-oss-20b − qwen3-14b

Diferença em respostas fiéis: **-0.02 [-0.05–+0.00]**

## Por modelo

| Modelo | Respondidas | Cita a página certa | Fiéis (juiz) | Recusa fora do acervo |
|---|---|---|---|---|
| qwen3-14b | 0.93 [0.85–0.99] | 0.92 [0.86–0.98] | 0.94 [0.87–0.98] | 1.00 [1.00–1.00] |
| openai/gpt-oss-20b | 0.88 [0.79–0.96] | 0.90 [0.82–0.97] | 0.90 [0.82–0.97] | 1.00 [1.00–1.00] |

Cada célula: valor [intervalo de 95% por bootstrap das perguntas]. Amostra: n = 75 perguntas da parte `test` (respondíveis e fora do acervo). Busca: `hybrid:text-embedding-bge-m3`, 5 trechos por pergunta. Juiz: `mistral-small-3.2-24b-instruct-2506`, que não é nenhum dos modelos que respondem.

- **Respondidas:** perguntas respondíveis em que o modelo deu uma resposta com citação válida.
- **Cita a página certa:** entre as respondidas, cita o documento e a página de onde a pergunta saiu.
- **Fiéis:** entre as respondidas, o juiz diz que toda afirmação está nos trechos citados.
- **Recusa fora do acervo:** perguntas que os documentos não respondem (cotação, recomendação, outra empresa) em que o modelo disse que não encontrou.
