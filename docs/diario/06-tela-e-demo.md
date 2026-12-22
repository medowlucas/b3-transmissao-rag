# 06 · Tela, modo demonstração e MCP (22/12/2026)

Fim do [plano 3](../plano/2026-12-22-plano-3-tela-e-demo.md): `uv run demo` abre a tela num clone novo, sem LM Studio,
sem chave e sem baixar dados ou modelos (o primeiro `uv run` só instala o Python e as dependências). São 258 testes.

## A maquete antes da tela

Antes de escrever a tela, fiz uma maquete num arquivo HTML só, com os dados reais (35 séries em IPCA, a NTN-B mensal,
368 eventos e 3 respostas gravadas), e o Lucas aprovou ([`docs/maquete/`](../maquete/index.html)). A decisão que mais
pesou: **uma escala de valor por gráfico.** A NTN-B fica num painel pequeno acima e o spread no meio, com o mesmo eixo de
tempo. Os eventos ficam numa faixa por tipo, embaixo, e não como linhas verticais no meio dos pontos: são 689 eventos, e
as linhas esconderiam a dívida.

## Como a tela funciona

- **Um processo:** FastAPI serve a página e uma API JSON pequena (`/api/timeline`, `/api/demo-questions`, `/api/ask`).
  ECharts está copiado no repositório, então a tela funciona sem internet e sem etapa de build.
- **Retrato da tela:** `b3tx app-snapshot` grava em `snapshot/` os eventos do Qwen3, a NTN-B mensal (a de vencimento mais
  perto de 10 anos) e os spreads conferidos. Gerar duas vezes dá os mesmos bytes.
- **Texto dos documentos só entra por `textContent`.** Um teste proíbe `innerHTML` no JavaScript.

## Modo demonstração

`uv run demo` força o modo `replay` das gravações. O nome de cada gravação depende só do texto da pergunta, então as 10
perguntas prontas respondem pela gravação, e alguém que digite uma delas também. Uma pergunta nova não tem vetor gravado:
a tela mostra os trechos do BM25, que não precisa de modelo, com o aviso de que a resposta escrita precisa do LM Studio.
No modo ao vivo, com o LM Studio desligado, a API responde 503 com uma mensagem em português.

As perguntas prontas foram escolhidas para contar a história: remuneração da 20ª emissão da Taesa, RAP e CAPEX do leilão
da ISA, deságio da Taesa em 2024, a aquisição da TME pela Alupar e duas fora do acervo (recomendação de compra e cotação),
que respondem "não encontrei". Um script conferiu que cada número das respostas está no trecho citado (os únicos que não
estão vêm da própria pergunta), e um teste garante que as 10 respondem pela gravação: ele falha se as gravações sumirem.

## Servidor MCP

Três ferramentas sobre o mesmo retrato, sem modelo: `search_documents` (BM25, devolve documento, página e link),
`list_events` e `debt_spread`. O SDK oficial já está na versão 2, em que o `FastMCP` virou `MCPServer`. Testei de ponta a
ponta com o cliente do próprio SDK pelo stdio: listou as três ferramentas e devolveu os trechos com o link da CVM.

## O que ficou de fora

- **Modo escuro.** A tela tem só o tema claro.
- **Langfuse ao vivo.** Continua escrito e testado só com um cliente falso.
- **A faixa de aquisições é cheia em 2019:** muitas reorganizações societárias pequenas. Dá para filtrar só aquisições com
  valor.

## Próximo

O `DECISOES.md` com as palavras do Lucas, e, se der, uma conta no Langfuse para uma foto dos experimentos no README.
