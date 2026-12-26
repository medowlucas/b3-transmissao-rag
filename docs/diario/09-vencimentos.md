# 09 · Os vencimentos que faltavam (26/12/2026)

Uma pergunta no LinkedIn ("você interpolava a taxa ou pegava a NTN-B mais próxima?") mostrou que 22 das 35 séries em IPCA
estavam sem vencimento. Para elas, a comparação usava a NTN-B mais próxima de 10 anos, e isso incluía 14 das 16 séries de
2024–2026. Agora as 35 têm vencimento, e cada uma é comparada com a NTN-B mais próxima do prazo dela.

## De onde veio cada data

O comunicado do bookbuilding quase nunca traz o prazo. Ele está na escritura, no prospecto ou no comunicado de liquidação,
todos na CVM. A primeira busca foi na base pública do SND (debentures.com.br), casando emissão, série e taxa. Mas o SND
mostra o vencimento **atual**: a 8ª da Taesa aparece com 2039 e foi emitida com 2044. Por isso, cada data foi conferida num
documento da época da emissão.

| Emissão | Série | Vencimento | Documento da CVM (protocolo) |
|---|---|---|---|
| ISA 8ª | única | 15/12/2029 | prospecto definitivo (727375) |
| ISA 10ª | única | 15/07/2044 | o próprio fato relevante |
| ISA 17ª | 1ª / 2ª | 15/10/2036 / 15/10/2039 | aditamento à escritura (1295251) |
| ISA 18ª | 1ª / 2ª | 15/06/2033 / 15/03/2033 | escritura (1348122) |
| ISA 19ª | única | 15/06/2035 | escritura (1392004) |
| ISA 20ª | 1ª / 2ª | 15/10/2037 / 15/10/2040 | escritura (1432303) |
| ISA 22ª | 1ª / 2ª | 15/03/2041 / 15/03/2041 | escritura (1493302) |
| Taesa 12ª | 1ª / 2ª / 3ª | 15/04/2029 / 15/04/2032 / 15/04/2037 | escritura pós-bookbuilding (974863) |
| Taesa 14ª | 1ª / 2ª / 3ª | 15/09/2033 / 15/09/2035 / 15/09/2038 | escritura (1137998) |
| Taesa 15ª | 2ª | 15/03/2034 | comunicado de liquidação de 23/04/2024 |
| Taesa 17ª | única | 15/01/2040 | comunicado de liquidação de 23/01/2025 |
| Taesa 20ª | única | 15/12/2040 | comunicado de liquidação de 18/12/2025 |
| Alupar 8ª | única | 15/10/2034 | aditamento à escritura (1293613) |
| TECP 3ª (Alupar) | única | 15/01/2038 | o próprio comunicado: emissão em 15/01/2026, prazo de 12 anos |

## O que mudou no resultado

| Período | Séries | Antes | Agora |
|---|---|---|---|
| 2019–2021 | 11 | +1,15 | **+1,08** |
| 2022–2023 | 8 | +0,51 | **+0,48** |
| 2024–2026 | 16 | −0,50 | **−0,44** |

**A conclusão se mantém, um pouco mais fraca.** Ano a ano, 2021 foi de +1,32 para +0,93 e 2026, de −0,92 para −0,76. As
tabelas do [diário 04](04-dados-e-extracao.md) ficam com os números da época.

Só 2 séries continuam marcadas como aproximadas, porque a NTN-B mais próxima vence a mais de 2 anos delas: a 8ª da ISA e a
1ª série da 20ª da ISA. Continua sem interpolação entre as duas NTN-Bs vizinhas.

## As incentivadas

A mesma conferência mostrou outro erro: 21 das 35 séries estavam como "não incentivada". O comunicado do bookbuilding
muitas vezes não cita a Lei 12.431, e a falta da citação virou "não". No SND, **as 35 são incentivadas**. As escrituras e
prospectos consultados dizem o mesmo; para a ISA 10ª, a TSM 1ª, a TECP 3ª e a Taesa 15ª, a fonte é só o SND.

Isso derruba a explicação que o README dava para a queda. Se todas são isentas de IR, inclusive as de 2019–2021, a isenção
ajuda a explicar uma taxa abaixo do Tesouro, mas não por que o spread caiu. O valor da isenção pode ter crescido com os
juros mais altos, mas isso não foi medido.
