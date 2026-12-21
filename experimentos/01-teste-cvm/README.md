# Experimento 01 · Teste dos dados da CVM e de modelos locais

Protótipo descartável (21/12/2026). Resultados e conclusões em
[`docs/diario/03-teste-dos-dados-e-modelos.md`](../../docs/diario/03-teste-dos-dados-e-modelos.md).

Os dados não vão para o repositório: os comandos abaixo baixam tudo de novo das fontes públicas.

```sh
mkdir -p dados docs saidas
curl -o dados/ipe2024.zip https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2024.zip
unzip dados/ipe2024.zip -d dados

python tipos.py dados/ipe_cia_aberta_2024.csv dados/sel2024.json        # documentos por empresa e categoria
python comunicados.py dados/sel2024.json                                 # assuntos dos comunicados ao mercado
python amostra.py dados/sel2024.json dados/amostra.json                  # fatos relevantes + comunicados de dívida e operação
# baixar cada Link_Download de dados/amostra.json como docs/d<N>.bin e extrair com: pdftotext -layout -enc UTF-8
python -X utf8 extrair.py . openai/gpt-oss-20b 32,3,18,29,16             # extração via LM Studio (127.0.0.1:1234)
```

| Script | O que faz |
|---|---|
| `contar.py` | colunas do índice e nomes das companhias do setor |
| `tipos.py` | documentos por categoria das três transmissoras; salva a seleção |
| `comunicados.py` | assuntos dos comunicados ao mercado |
| `amostra.py` | escolhe os documentos para baixar |
| `extrair.py` | extrai um evento por documento com um esquema JSON, num modelo do LM Studio |
