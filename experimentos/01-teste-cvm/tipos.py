import csv, sys, collections, json
rows = list(csv.DictReader(open(sys.argv[1], encoding="latin-1"), delimiter=";"))
alvo = {"TAESA":"TRANSMISSORA ALIAN","ISA":"ISA ENERGIA BRASIL","ALUPAR":"ALUPAR INVESTIMENTO"}
sel = {k:[r for r in rows if r["Nome_Companhia"].upper().startswith(v)] for k,v in alvo.items()}
tot = collections.Counter()
for k, rs in sel.items():
    c = collections.Counter(r["Categoria"] for r in rs); tot.update(c)
    print(f"\n== {k} ({len(rs)})"); [print(f"  {n:4} {cat}") for cat,n in c.most_common()]
print("\n== TOTAL", sum(tot.values())); [print(f"  {n:4} {cat}") for cat,n in tot.most_common()]
fr = [r for rs in sel.values() for r in rs if r["Categoria"].startswith("Fato")]
print("\n== Assuntos dos fatos relevantes:")
for r in fr: print(" ", r["Nome_Companhia"][:12], r["Data_Entrega"], "|", r["Assunto"][:110])
json.dump({k:rs for k,rs in sel.items()}, open(sys.argv[2],"w",encoding="utf-8"), ensure_ascii=False)
