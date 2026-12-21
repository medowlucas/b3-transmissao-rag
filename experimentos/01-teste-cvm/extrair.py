import json, sys, time, urllib.request
S, modelo, idxs = sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3].split(",")]
schema = {"type":"object","additionalProperties":False,"required":["tipo","data_evento","resumo","valor_brl","indexador","spread_aa_pct","taxa_fixa_aa_pct"],
 "properties":{
  "tipo":{"type":"string","enum":["emissao_divida","leilao_ganho","provento","oferta_acoes","entrada_operacao","licenca","mudanca_gestao","reorganizacao","recompra","outro"]},
  "data_evento":{"type":["string","null"],"description":"AAAA-MM-DD"},
  "resumo":{"type":"string","description":"uma frase em portugues"},
  "valor_brl":{"type":["number","null"],"description":"valor principal em reais (ex.: 850000000)"},
  "indexador":{"type":["string","null"],"enum":["CDI","IPCA","prefixado",None]},
  "spread_aa_pct":{"type":["number","null"],"description":"sobretaxa ao ano em %, so para divida"},
  "taxa_fixa_aa_pct":{"type":["number","null"]}}}
sistema = "Voce extrai UM evento corporativo de um comunicado de empresa de transmissao de energia. Responda so com o JSON pedido. Use null quando o dado nao estiver no texto. Nao invente."
docs = json.load(open(f"{S}/dados/amostra.json", encoding="utf-8"))
for i in idxs:
    texto = open(f"{S}/docs/d{i}.txt", encoding="utf-8", errors="replace").read()[:14000]
    corpo = {"model": modelo, "temperature": 0, "messages":[{"role":"system","content":sistema},{"role":"user","content":texto}],
             "response_format":{"type":"json_schema","json_schema":{"name":"evento","strict":True,"schema":schema}}}
    t = time.time()
    req = urllib.request.Request("http://127.0.0.1:1234/v1/chat/completions", json.dumps(corpo).encode(), {"Content-Type":"application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=600))
    print(f"--- d{i} [{docs[i]['emp']}] {docs[i]['assunto'][:60]}  ({time.time()-t:.1f}s, {r['usage']['completion_tokens']} tok)")
    print(r["choices"][0]["message"]["content"])
