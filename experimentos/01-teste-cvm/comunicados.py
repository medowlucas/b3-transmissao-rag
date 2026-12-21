import json, sys
sel = json.load(open(sys.argv[1], encoding="utf-8"))
for k, rs in sel.items():
    for r in rs:
        if r["Categoria"].startswith("Comunicado"):
            print(k, r["Data_Entrega"], "|", (r["Tipo"] or "")[:40], "|", r["Assunto"][:90])
