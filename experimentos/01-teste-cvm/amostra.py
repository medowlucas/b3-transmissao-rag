import json, sys, re
sel = json.load(open(sys.argv[1], encoding="utf-8"))
out = []
for k, rs in sel.items():
    for r in rs:
        a = (r["Assunto"] or "").lower()
        if r["Categoria"].startswith("Fato") or ("Comunicado" in r["Categoria"] and re.search(r"deb[eê]ntur|bookbuilding|opera[cç][aã]o|licen", a)):
            out.append({"emp":k,"data":r["Data_Entrega"],"cat":r["Categoria"],"assunto":r["Assunto"],"link":r["Link_Download"],"proto":r["Protocolo_Entrega"]})
json.dump(out, open(sys.argv[2],"w",encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(out)); print(out[0]["link"])
