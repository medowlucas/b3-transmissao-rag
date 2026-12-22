# 08 · As pendências pequenas dos três planos (22/12/2026)

As revisões finais dos planos 1, 2 e 3 deixaram uma lista de problemas pequenos: nenhum quebrava a demonstração, mas
cada um era um jeito de o projeto mentir ou falhar em silêncio. Foram corrigidos em três commits, cada correção com um
teste que falhava antes. São 287 testes, e as conferências do CI continuam batendo com os números publicados.

## Tela e MCP

- Pergunta só com espaços volta 422, e resposta do modelo fora do formato volta 502 com mensagem, não erro 500.
- A citação que a conferência descartou (um `[7]` com 5 trechos) some do texto, em vez de virar um selo que não abre nada.
- Uma pergunta por vez: as gravações e o cache de vetores guardam estado por chamada.
- `b3tx serve` em modo de gravação grava em `DATA_DIR`, fora do repositório: o que alguém digita na tela não entra nas
  gravações versionadas.
- Link que não é http(s) nunca vira link clicável, na API e na página.
- O MCP aceita "taesa", "Taesa" ou "TAESA", e diz quando a empresa ou o tipo de evento não existe, em vez de devolver uma
  lista vazia que parece resposta.

## Busca e avaliações

- **O vetor de pergunta gravado agora é o mesmo que a repetição lê.** Quem gravava usava o valor exato, e quem relia usava
  o arredondado em 6 casas: um quase empate podia mudar de ordem entre a máquina e o CI.
- Os vetores e o `.json` ao lado são gravados inteiros, e a leitura recusa os dois quando não concordam.
- Marcações do juiz de modelos ou perguntas que não rodaram ficam de fora, em vez de contar como "a resposta mudou".
- Sem juiz, a coluna de fidelidade mostra um traço, não 0,00.
- Erro ao criar o dataset no Langfuse não é mais engolido; a versão mínima do SDK passou a ser a testada (5.3).

## Dados e extração

- **A conferência da citação aceita uma letra trocada, nunca um número trocado.** "6,4721%" conferia com "6,4712%".
- **A revisão da dívida dependia da posição do evento.** Uma extração nova que mudasse a ordem aplicaria a revisão na
  série errada, sem aviso. Agora uma revisão que não aponta para uma série extraída, ou que foi feita para outra emissão,
  é um erro. As 171 revisões aprovadas ganharam o número da emissão; nenhuma decisão mudou e o `spreads.csv` sai idêntico.
  Apareceu uma série sem revisão (8ª emissão da ISA, de 24/11/2023), mas ela não tem taxa e não vira ponto.
- **E-mails pessoais saem dos trechos.** Os documentos são públicos, mas três endereços eram de pessoas. Os de cargo
  (`ri@`, `investor.relations@`) ficam. Só os 3 trechos alterados tiveram o vetor refeito; os outros 3.740 ficaram
  idênticos, byte a byte.
- O `.env.example` mandava copiar para um `.env` que nada lê. Agora diz como definir as variáveis e lista todas.

## O GIF

O GIF do README mostrava os selos "Clicked" do gravador. Foi regravado sem selos, círculos nem marca d'água, com 6 quadros
(de 4 MB para 1,3 MB).
