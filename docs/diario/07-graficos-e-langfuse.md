# 07 · Gráficos das avaliações e Langfuse local (22/12/2026)

Depois do plano 3, faltavam duas coisas para o README: ver as avaliações sem ler tabela, e provar que o envio ao Langfuse
funciona de verdade.

## Gráficos

`scripts/graficos_avaliacao.py` lê os `.json` de `docs/resultados/` e desenha um gráfico por avaliação: cada métrica com
o ponto e o intervalo de 95%. O eixo vai sempre de 0 a 1, para não exagerar diferenças pequenas, e cada ponto leva o valor
escrito ao lado. Um teste falha se os gráficos publicados não baterem com os números publicados.

## Langfuse na máquina

Sem conta na nuvem: o `docker-compose.yml` oficial, com as portas presas ao `127.0.0.1` e senhas aleatórias fora do
repositório. As três avaliações foram enviadas a partir das gravações, com `LLM_CACHE_MODE=replay`, e os números no
Langfuse batem com os publicados.

A primeira rodada de verdade achou um erro que o cliente falso dos testes não pegava: a descrição do dataset da extração
dizia "events reviewed by hand", e o gabarito foi pré-revisado por IA. A descrição foi corrigida, com um teste.

Duas surpresas da versão 4 do Langfuse:

- **A API de leitura está desligada** nesse modo (só entra dado, por OpenTelemetry). A conferência foi pela tela.
- **O usuário criado pela tela não entra na organização criada pelas variáveis de início**, e o banco recusa a ligação
  feita à mão. O caminho é declarar o usuário também nas variáveis `LANGFUSE_INIT_USER_*`.
