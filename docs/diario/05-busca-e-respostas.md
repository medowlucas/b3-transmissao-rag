# 05 · Busca e respostas com citação (22/12/2026)

Fim do [plano 2](../plano/2026-12-22-plano-2-busca-e-respostas.md): o `b3tx ask` busca nos 570 documentos que têm texto (um dos 571 não gerou trecho) e responde com
citação obrigatória, e duas avaliações medem a busca e as respostas. São 227 testes. O retrato da base (trechos e vetores,
8 MB) está no repositório, e o CI refaz as duas avaliações a partir das gravações e confere se os números publicados batem.

## Como funciona

- **Trechos:** cada página vira trechos de 900 caracteres com 150 de sobreposição, num total de 3.743.
- **Busca:** a lexical é um BM25 escrito aqui, com radical de 4 letras e sem acento. A vetorial usa o bge-m3 rodando no
  LM Studio. A híbrida junta as duas por fusão de rankings (RRF, k = 60).
- **Resposta:** o modelo recebe os 5 melhores trechos e precisa citar `[n]`. A resposta é trocada por "Não encontrei essa
  informação nos documentos." em três casos: o modelo não cita nada válido, não encontra a informação, ou a busca não traz
  trecho (aí nem chama o modelo). O texto do sistema proíbe recomendar compra ou venda.

## As perguntas

O Qwen3 gerou 100 perguntas a partir de trechos sorteados, equilibrados por empresa e ano. Somei 10 que os documentos não
respondem: cotação, Selic, recomendação de compra e outras empresas. Subagentes do Claude conferiram cada pergunta contra o
texto da página, e eu aprovei. Das 100 geradas: **30 mantidas, 57 corrigidas e 13 excluídas.**

- **Excluídas:** cotação e oscilação de mercado, aviso legal repetido em toda oferta, contato do RI e o eixo de um gráfico
  lido como número.
- **Corrigidas:**
  - datas erradas na pergunta;
  - "1.079" que era número de propriedades e não milhões de reais;
  - um desmentido lido como confirmação;
  - perguntas que pediam "a data do comunicado", cuja resposta era só a data de entrega.

As perguntas se dividem em `dev` (22) e `test` (75), por sorteio fixo. Tamanho do trecho e modelo de embeddings foram
escolhidos só no dev, e os números abaixo são todos do test. A exceção é o juiz: as 30 respostas usadas para ajustá-lo
são do test (ver abaixo).

## Ajuste no dev

Testei trechos de 600, 900 e 1.200 caracteres com dois modelos de embeddings, nomic (inglês) e bge-m3 (multilíngue). O dev
tem só 19 perguntas respondíveis, e tudo ficou dentro do ruído: o BM25 sozinho acertou 100% nos tamanhos de 600 e 900.
Fiquei com 900 e bge-m3, o único modelo com que a busca híbrida acertou as 19.

O BM25 tão alto no dev é um aviso: **as perguntas foram geradas a partir do trecho e repetem as palavras dele.** Isso
favorece a busca lexical, e uma pergunta escrita por uma pessoa deve ser mais difícil.

## Busca (68 perguntas do test)

| Busca | Acerto nos 5 primeiros | MRR@10 |
|---|---|---|
| BM25 | 0,85 | 0,70 |
| Vetorial (bge-m3) | 0,91 | 0,79 |
| **Híbrida** | **0,93** | **0,80** |

A híbrida ganha do BM25 por **+0,07 [+0,01–+0,15]**. Um acerto é trazer a página de onde a pergunta saiu, sem filtro de
empresa ou período. Detalhes em [`docs/resultados/busca.md`](../resultados/busca.md).

## Respostas (75 perguntas do test)

| Modelo | Respondidas | Cita a página certa | Fiéis (juiz) | Recusa fora do acervo |
|---|---|---|---|---|
| Qwen3 14B | 0,93 | 0,92 | 0,94 | 1,00 |
| gpt-oss 20B | 0,88 | 0,90 | 0,90 | 1,00 |

- **Fidelidade quase igual:** nas perguntas que os dois responderam, o gpt-oss fica 0,02 abaixo, com intervalo de −0,05 a
  0,00. O intervalo encosta no zero, então é uma vantagem pequena do Qwen3, não um empate firme. O Qwen3 também responde um
  pouco mais.
- **Nenhum dos dois inventou resposta fora do acervo:** nas 7 do test (cotação, P/L, lucro da Eletrobras, "vale mais a pena comprar Taesa ou Alupar?"), os dois deram
  "Não encontrei".

Detalhes em [`docs/resultados/respostas.md`](../resultados/respostas.md).

## O juiz

A fidelidade é julgada pelo Mistral Small 24B, que não responde nenhuma pergunta. Para saber se dá para confiar nele, 30
respostas foram marcadas como fiéis ou não: subagentes do Claude marcaram, e eu aprovei. Deram 28 fiéis e 2 infiéis, as
duas com datas que não estão nos trechos.

| Rodada | Concordância | Kappa |
|---|---|---|
| 1 | 0,90 | 0,53 |
| 2 | **0,97** | **0,65** |

Na rodada 1, as 3 discordâncias eram o juiz rigoroso demais:

- não sabia que ISA Energia é o novo nome da CTEEP;
- tratava resposta incompleta como inventada;
- não achou "23 de março de 2021" num texto de PDF com espaços quebrados.

O texto do juiz passou a cobrir os três casos, e o kappa passou do mínimo de 0,6 do plano. Ressalvas:

- **O juiz foi ajustado contra as mesmas 30 marcações que medem a concordância**, o que tende a inflar o número. E essas
  30 são respostas do Qwen3 no test: a coluna "Fiéis" do test também saiu de um juiz ajustado em parte nelas.
- **Com só 2 infiéis, o kappa é frágil:** o intervalo vai de 0 a 1.
- **O juiz não vê o cabeçalho dos trechos** (empresa, data de entrega, assunto), e quem responde vê. Na discordância que
  sobrou, a resposta trocou "nesta data" pela data de entrega do documento, o que é justo para quem viu o cabeçalho. Fica
  para corrigir.

## O que ainda falta

- **Langfuse ao vivo.** O envio dos experimentos está escrito e testado com um cliente falso, mas ainda não rodou numa conta
  de verdade. Todos os números acima saíram com `--no-langfuse`.
- **Perguntas escritas por pessoas**, para medir a busca sem o viés das perguntas geradas a partir do trecho.

## Próximo

Plano 3: a tela (gráfico da dívida com os eventos, e a pergunta com resposta citada), o modo demonstração, o servidor MCP
e o README com GIF.
