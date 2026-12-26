# 04 · Dados, extração e a primeira avaliação (21–22/12/2026)

Fim do [plano 1](../plano/2026-12-21-plano-1-dados-e-extracao.md): o pacote `b3tx` baixa os documentos da CVM, extrai os
eventos com um modelo local, calcula a dívida contra o Tesouro e mede o acerto contra um gabarito. São 140 testes, e
nenhum usa rede ou modelo: o CI roda com as respostas gravadas em `eval/llm_cache/`.

## Os dados

- **571 documentos** de Taesa, ISA Energia e Alupar (fatos relevantes e comunicados ao mercado, jan/2019 a dez/2026),
  1.031 páginas de texto.
- **689 eventos** extraídos pelo Qwen3 14B no esquema v2, em cerca de 8 h e meia de placa.

## O que quebrou: o modelo que não parava de escrever

**82 dos 571 documentos falharam** com "limite de tokens atingido". Reproduzindo um deles (um aviso de live no YouTube), o
modelo pensava pouco, começava certo e, no campo de resumo, repetia a mesma frase por 14.855 caracteres até bater no limite.

Aumentar o limite de tokens só faria ele repetir por mais tempo. A correção foi um **tamanho máximo no próprio esquema**
(`maxLength: 300` no resumo, 400 na citação): o LM Studio obedece o esquema na geração, então o modelo é obrigado a fechar o
campo. Só os documentos que falharam foram refeitos, e **todos passaram**.

Lição: em saída estruturada, todo campo de texto livre precisa de limite.

## A dívida contra o Tesouro

O modelo achou **171 séries de dívida**. A conferência (pré-revisão minha com o Claude, olhando o texto dos PDFs) manteve
**58** e excluiu **113**:

- avisos de entrada em operação que só citam dívida antiga;
- a mesma emissão anunciada várias vezes (aviso de oferta, bookbuilding, encerramento);
- teto de taxa antes do bookbuilding;
- linhas sem taxa.

Também corrigiu erros que o gráfico mostraria como fato:

- spread de CDI marcado como IPCA;
- CDI + spread marcado como prefixado;
- vencimentos no ano 7842;
- JV contada nas duas sócias.

Ficaram **35 séries em IPCA**, comparadas com a NTN-B de vencimento mais próximo na data do bookbuilding:

| Ano | Séries | Spread médio sobre a NTN-B (pontos) |
|---|---|---|
| 2019 | 7 | +1,06 |
| 2020 | 2 | +1,26 |
| 2021 | 2 | +1,32 |
| 2022 | 3 | +0,18 |
| 2023 | 5 | +0,71 |
| 2024 | 4 | −0,06 |
| 2025 | 9 | −0,55 |
| 2026 | 3 | −0,92 |

![Spread das debêntures sobre a NTN-B](../resultados/spread-vs-ntnb.svg)

**As transmissoras passaram a captar abaixo do Tesouro IPCA+.** Ressalvas:

- **Vencimento:** em 22 das 35 séries, o vencimento não está registrado, e a comparação usa a NTN-B mais próxima de 10
  anos. São 14 das 16 séries de 2024–2026. *(Corrigido em 26/12/2026: antes, este item dizia que eram 20 séries, com a
  NTN-B a mais de 2 anos da série. No mesmo dia, os 22 vencimentos foram completados: ver o
  [diário 09](09-vencimentos.md).)*
- **Data do bookbuilding:** 11 usam a data de entrega do documento, porque ele não trazia essa data.
- **Debêntures incentivadas:** o gráfico ainda não separa as isentas de IR, que são a explicação provável da queda.
  *(Corrigido em 26/12/2026: as 35 séries são incentivadas, então a isenção sozinha não explica a queda. Ver o
  [diário 09](09-vencimentos.md).)*

## A avaliação: 40 documentos com gabarito

O gabarito tem 40 documentos e 37 eventos. Ele partiu da saída do Qwen3, foi refeito por subagentes do Claude a partir do
texto de cada PDF e aprovado por mim. **Não é anotação à mão**, e o relatório diz isso.

A pré-revisão mudou muito: só 17 dos 40 documentos ficaram iguais à saída do Qwen3, que tinha **50 eventos** onde o
gabarito tem 37. O Qwen3:

- fatiou uma incorporação em 6 eventos;
- contou a cópia em inglês como outro fato;
- pegou a RAP máxima do leilão no lugar da vencedora;
- errou valores por um fator de 1.000.

| Modelo · esquema | Tipos certos | Campos certos | Campos inventados | Eventos achados | Tempo por documento |
|---|---|---|---|---|---|
| Qwen3 14B · v1 | 0,42 | 0,19 | 0,67 | 0,46 | 18 s |
| **Qwen3 14B · v2** | **0,80** | **0,57** | **0,38** | **0,92** | 45 s |
| gpt-oss 20B · v2 | 0,78 | 0,36 | 0,52 | 0,81 | **4 s** |

Intervalos de 95% e definições em [`docs/resultados/extracao.md`](../resultados/extracao.md).

1. **O esquema vale mais que o modelo.** Com o mesmo Qwen3, trocar o esquema plano (v1) pelo esquema por tipo de evento (v2)
   sobe os campos certos em **+0,37 [0,17–0,61]**. Os campos inventados caem de 67% para 38%. É o que o
   [teste do diário 03](03-teste-dos-dados-e-modelos.md) sugeria com 5 documentos, agora medido.
2. **Qwen3 acerta mais números, gpt-oss é 11 vezes mais rápido.** Os dois acertam o tipo do evento quase igual. Com 40
   documentos, os intervalos dos campos certos se encostam: é tendência, não prova.
3. **Ainda inventa demais.** Mesmo no melhor caso, 38% dos campos preenchidos não estão no documento. A aposta para o próximo ganho é
   mostrar ao modelo só o trecho do evento, em vez de trocar de modelo.

## Próximo

Plano 2: busca nos documentos e respostas com citação (o RAG), com o Langfuse registrando cada pergunta.
