# 02 · Pre-mortem e advogado do diabo (21/12/2026)

Antes de escrever código, imaginei o projeto dando errado e pedi que alguém atacasse o plano como um concorrente.

## Como o projeto poderia falhar

| Risco | Como evitar |
|---|---|
| **Número errado** pego por um entrevistador. Em transmissora, o lucro IFRS (CPC 47) não é caixa | Nada de rendimento sobre lucro contábil; metodologia explicada no README |
| **Poucas empresas**: só três transmissoras puras na B3 (Taesa, ISA Energia, Alupar) | A profundidade vem da linha do tempo, não da quantidade de empresas |
| **Infraestrutura comendo a semana 1** (Langfuse v3 hospedado pede Postgres, ClickHouse, Redis, armazenamento) | Langfuse Cloud no plano gratuito; versões travadas desde o primeiro commit |
| **Ninguém consegue rodar**: recrutador não cria chave de API | Modo demonstração com respostas gravadas, GIF no README |
| **Avaliação de fachada**: 40 perguntas fáceis, juiz LLM nunca conferido | ~100 perguntas revisadas à mão, juiz calibrado contra marcação humana, intervalo de confiança |
| **Escopo crescendo** | Ordem de corte explícita |
| **Parecer projeto de finanças, não de IA** | README abre com a engenharia: diagrama, avaliação, traces |

## As 3 suposições mais fracas (visão do concorrente)

1. **"Os documentos rendem uma linha do tempo interessante."** Transmissora é uma empresa sem surpresas: a linha do tempo pode virar
   uma sequência de "dividendo pago".
2. **"RAG com avaliação diferencia o candidato."** Em 2026 todo mundo tem um. O que diferencia: explicar cada decisão, um histórico de
   commits que conta a evolução e **uma descoberta**, não só uma ferramenta.
3. **"A avaliação vai ter credibilidade."** Com 40 perguntas, cada uma vale 2,5 pontos: diferenças de 4 pontos entre métodos são ruído.

## O que mudou no plano

- **Teste de dados antes de qualquer código** (entrada 03).
- O projeto precisa responder **uma pergunta**, não só exibir uma ferramenta.
- Este diário e um `DECISOES.md` registram o porquê de cada escolha.
- Publicar cedo, com o README pela metade, em vez de tudo no fim.
