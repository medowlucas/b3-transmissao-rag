# 01 · Ideia e escopo (21/12/2026)

## O ponto de partida

Quero um projeto de portfólio para vaga de **engenheiro de IA no Brasil**, usando Langfuse, LangChain, MCP e RAG.
O risco óbvio: "chat com PDF usando LangChain" é o projeto que todo mundo tem. O que ainda chama atenção é o que separa
demo de produção: **avaliação com números, observabilidade, decisões justificadas e algo que roda com um comando**.

## Como o escopo foi afunilando

| Passo | Decisão | Por quê |
|---|---|---|
| 1 | Domínio **financeiro** | Fintech e banco são quem mais contrata IA no Brasil; perguntas financeiras têm resposta verificável |
| 2 | Só dados **públicos** (CVM, Tesouro, Bacen) | Reproduzível por qualquer pessoa que clonar o repositório; sem problema de licença |
| 3 | Setor de **energia**, depois só **transmissão** | Nicho dá profundidade; transmissoras são as empresas mais parecidas com um título de renda fixa |
| 4 | Eixo: **empresa contra Tesouro IPCA+**, com **eventos no gráfico** | É a comparação clássica que todo analista de utilities faz |
| 5 | Simplificação: **a IA primeiro**, cálculo de dividend yield depois | O que mais pesava era a parte de dados financeiros (cotações, units, IFRS contra contabilidade regulatória), que pouco conta para uma vaga de IA e abre espaço para número errado |

## O que ficou de fora (de propósito)

- Login e múltiplos usuários.
- Recomendação de investimento: o projeto responde o que está nos documentos, não diz o que comprar.
- Ajuste fino de modelo e deploy pago.
- Agente com várias ferramentas e SQL gerado pelo modelo: um pipeline direto basta para a primeira versão.

## Prazo

2 a 3 semanas. Gráfico com dados certos e avaliação são obrigatórios; o servidor MCP é o primeiro a sair se atrasar.
