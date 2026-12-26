# Decisões

Por que o projeto é do jeito que é. Cada decisão traz o que escolhi, o que deixei de lado e o que ela custa. Os números
vêm de [`docs/resultados/`](docs/resultados/) e o caminho completo está nos [diários](docs/diario/).

## Escopo

### Três transmissoras, documentos da CVM, a IA primeiro

Escolhi Taesa, ISA Energia e Alupar, os fatos relevantes e comunicados ao mercado de 2019 até hoje, e o foco na parte de
IA: extração, busca, respostas e avaliação.

- **Deixei de lado** um projeto de dividendos contra o Tesouro, que seria mais bonito para quem é de finanças, mas exigiria
  cotações, units e a diferença entre lucro IFRS e regulatório. Também deixei de lado um agente com várias ferramentas
  cruzando CVM, B3 e Bacen: não cabia em 2 a 3 semanas.
- **Por quê:** o objetivo é uma vaga de engenheiro de IA. Cada hora precisava render prova de IA, não de planilha.
  Transmissão é um setor pequeno e estável, com documentos públicos e sem PDF digitalizado.
- **Custo:** só três empresas. A profundidade vem da linha do tempo, não da quantidade.

### Testar os dados antes de escrever código

Antes do primeiro commit de código, fiz um pre-mortem e passei meio dia testando 42 PDFs e 6 modelos locais.

- **Por quê:** as duas suposições mais arriscadas eram "os documentos rendem eventos interessantes" e "um modelo local
  consegue extrair esses eventos". Se alguma falhasse, o plano inteiro mudava.
- **O que mudou:** o teste achou a taxa das debêntures nos comunicados. Daí saiu a pergunta central do projeto (abaixo),
  e o esquema de extração foi refeito por tipo de evento.

### A pergunta central: a dívida contra o Tesouro IPCA+

Quanto as transmissoras pagam acima da NTN-B quando emitem dívida em IPCA, e como isso mudou desde 2019.

- **Por quê:** um RAG com avaliação não diferencia ninguém em 2026. Uma descoberta, sim. E essa pergunta não precisa de
  cotação, só dos documentos e do Tesouro Direto.
- **Resultado:** as transmissoras passaram de cerca de +1,2 ponto acima da NTN-B (2019–2021) para cerca de −0,5 (2024–2026).
- **Custo:** a comparação é aproximada em 22 das 35 séries (sem vencimento registrado, usam a NTN-B mais próxima de 10
  anos; são 14 das 16 séries de 2024–2026), e o
  gráfico ainda não separa as debêntures incentivadas, isentas de IR, que são a explicação provável da queda. As duas
  ressalvas estão no README e na tela.

## Modelos

### Só modelos locais

Tudo roda no LM Studio, numa placa de 16 GB, um modelo por vez.

- **Deixei de lado** as APIs pagas (Claude, GPT).
- **Por quê:** custo zero, nenhuma chave no repositório e nenhum dado saindo da máquina. Também obriga a lidar com o que
  modelo pequeno faz de errado, que é metade do trabalho de verdade.
- **Custo:** a extração dos 571 documentos levou cerca de 8 h e meia de placa. Modelos maiores provavelmente errariam menos.

### Qwen3 14B para extrair e responder, gpt-oss 20B como comparação

- **Por quê:** o Qwen3 acerta mais campos (0,57 contra 0,36) e responde um pouco melhor. O gpt-oss é 11 vezes mais
  rápido e inventa mais campos. Para um gráfico que mostra números, acerto vale mais que velocidade.
- **Custo:** com 40 documentos, os intervalos se encostam. É tendência, não prova.

## Extração

### Um esquema por tipo de evento, em duas etapas

O modelo primeiro lista os eventos do documento (tipo e trecho), depois extrai cada um com o esquema daquele tipo.

- **Deixei de lado** o esquema único com todos os campos, que usei no teste.
- **Por quê:** no teste, campos de dívida existindo em todo evento convidavam o modelo a preenchê-los, e 4 de 6 modelos
  chamaram debênture de oferta de ações por causa do nome do tipo.
- **Resultado:** com o mesmo Qwen3, os campos certos subiram de 0,19 para 0,57 (+0,37, intervalo de 0,17 a 0,61). É a
  principal lição do projeto: **o esquema valeu mais que o modelo.**
- **Custo:** 38% dos campos preenchidos ainda não estão no documento. A próxima aposta é mostrar ao modelo só o trecho do
  evento.

### Todo campo de texto livre tem tamanho máximo

82 documentos falharam porque o modelo repetia a mesma frase no resumo até bater no limite de tokens. Em vez de aumentar o
limite, pus `maxLength` no próprio esquema: o LM Studio obedece o esquema na geração e o modelo é obrigado a fechar o campo.
Refiz só os 82, e todos passaram.

## Busca e respostas

### Sem banco vetorial

São 3.743 trechos. Os vetores cabem em 8 MB e a busca é um produto de matrizes em numpy.

- **Deixei de lado** Chroma, Pinecone e similares.
- **Por quê:** um banco acrescentaria um serviço para subir e manter, sem ganho nesse tamanho, e tiraria os vetores do
  retrato versionado que o CI usa.
- **Quando mudaria:** com centenas de milhares de trechos, ou com atualização contínua.

### Três buscas comparadas: BM25, vetorial e híbrida

O BM25 é escrito no projeto, com radical de 4 letras e sem acento. A vetorial usa o bge-m3. A híbrida junta as duas por
fusão de rankings (RRF).

- **Por quê:** comparar só faz sentido com uma linha de base, e o BM25 é a linha de base honesta. A híbrida ganhou do
  BM25 por +0,07 no acerto entre os 5 primeiros (intervalo de 0,01 a 0,15).
- **Ressalva:** as perguntas foram geradas a partir dos trechos e repetem as palavras deles, o que favorece o BM25. Com
  perguntas escritas por pessoas, a diferença provavelmente cresce.

### Ajustar no dev, publicar o test

As perguntas foram sorteadas em `dev` e `test`. Tamanho do trecho e modelo de embeddings foram escolhidos só no dev.

- **Por quê:** escolher a configuração olhando a própria tabela publicada infla o número.
- **Custo:** o dev ficou com só 19 perguntas respondíveis, e todas as combinações deram resultado parecido. A escolha de
  900 caracteres e bge-m3 se apoia em pouca evidência.

### Citação obrigatória e "não encontrei"

O modelo recebe os 5 melhores trechos e precisa citar `[n]`. Se não cita nada válido, se diz que não achou, ou se a busca
não traz trecho (aí o modelo nem é chamado), a resposta vira "Não encontrei essa informação nos documentos." O texto do
sistema proíbe recomendar compra ou venda.

- **Por quê:** num domínio financeiro, número errado sem fonte é o pior resultado possível. Prefiro uma resposta a menos.
- **Resultado:** nas perguntas fora do acervo (cotação, recomendação, outra empresa), os dois modelos recusaram todas.

## Avaliação

### Gabarito, perguntas e marcações versionados no repositório

- **Por quê:** qualquer pessoa pode refazer as contas. O CI refaz as avaliações a partir das gravações e falha se os
  números publicados não baterem. O Langfuse serve para ver os experimentos, não para guardar o que o CI confere.

### Pré-revisão por IA, aprovação minha

O gabarito da extração, as perguntas e as marcações do juiz partiram da saída de um modelo, foram conferidos por
subagentes do Claude contra o texto de cada PDF, e eu aprovei.

- **Deixei de lado** marcar tudo à mão do zero.
- **Por quê:** o prazo. Conferir é mais rápido que escrever, e a conferência achou erros de verdade (valores errados por um
  fator de 1.000, um desmentido lido como confirmação, uma incorporação fatiada em 6 eventos).
- **Custo:** não é anotação humana independente, e os relatórios dizem isso com essas palavras.

### Um juiz de outro modelo, calibrado contra marcação

A fidelidade das respostas é julgada pelo Mistral Small 24B, que não responde nenhuma pergunta, então não julga a si mesmo.
Antes de usar o número, medi a concordância dele com 30 respostas marcadas: kappa 0,53 na primeira rodada, 0,65 depois de
ajustar o texto do juiz.

- **Custo:** ajustei o juiz contra as mesmas 30 marcações que medem a concordância, o que tende a inflar o número. Com só
  2 respostas infiéis entre as 30, o intervalo do kappa vai de 0 a 1.

### Intervalo de confiança em toda tabela, uma comparação principal por parte

- **Por quê:** com 40 documentos, cada um vale 2,5 pontos. Diferença pequena entre métodos é ruído, e a tabela precisa
  mostrar isso em vez de esconder.

## Demonstração e tela

### Gravação e repetição das chamadas ao modelo

Cada chamada ao LLM e aos embeddings é gravada num arquivo com chave pelo hash do pedido. No modo `replay`, nada chama o
modelo.

- **Por quê:** quem avalia o projeto não vai instalar o LM Studio. Com as gravações, `uv run demo` funciona num clone novo,
  e o CI roda as avaliações sem placa e sem chave.
- **Custo:** uma pergunta nova no modo demonstração não tem resposta gravada. A tela mostra os trechos do BM25, que não
  precisa de modelo, e avisa que a resposta escrita precisa do modelo local.

### FastAPI e ECharts, sem etapa de build

Um processo só serve a página e uma API JSON pequena. O ECharts está copiado no repositório.

- **Deixei de lado** React ou Streamlit.
- **Por quê:** a tela é uma peça de demonstração, não um produto. Sem build, ela funciona sem internet e não envelhece.
- **Uma escala por gráfico:** a NTN-B fica num painel acima do spread, com o mesmo eixo de tempo, em vez de dois eixos no
  mesmo gráfico. Os eventos ficam em faixas por tipo, embaixo.
- **Segurança:** o texto dos PDFs entra na página só como texto puro, e um teste proíbe `innerHTML`.

### Servidor MCP por último

Três ferramentas (`search_documents`, `list_events`, `debt_spread`) sobre o mesmo retrato, sem modelo.

- **Por quê:** era o primeiro item a cortar se atrasasse. O núcleo do projeto é a extração, a busca e a avaliação.

### Langfuse rodando na máquina, alimentado pelas gravações

O Langfuse sobe pelo `docker-compose.yml` oficial, com as portas presas ao `127.0.0.1`. As avaliações são enviadas a
partir das gravações, sem modelo ligado.

- **Deixei de lado** o Langfuse Cloud.
- **Por quê:** sem conta e sem dado saindo da máquina, como o resto do projeto. E como o envio parte das gravações, o
  que aparece no Langfuse é exatamente o que o CI confere.
- **Custo:** latência e custo das rodadas não aparecem, porque são repetições. E o Langfuse completo são 7 contêineres
  (Postgres, ClickHouse, Redis, MinIO e os serviços dele) para ver três datasets.

## O que eu faria diferente

- **Perguntas escritas por pessoas** para a busca, para medir sem o viés das perguntas geradas a partir do trecho.
- **Separar as debêntures incentivadas** no gráfico da dívida antes de tirar conclusão sobre a queda do spread.
- **Mostrar ao juiz o cabeçalho dos trechos** (empresa, data, assunto), que quem responde vê e ele não.
- **Langfuse desde a primeira semana**, em vez de deixar para o fim: o envio ficou semanas testado só com um cliente
  falso, e a primeira rodada de verdade achou uma descrição errada no dataset da extração.
