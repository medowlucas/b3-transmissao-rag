import csv, sys, collections
arq = sys.argv[1]
rows = list(csv.DictReader(open(arq, encoding="latin-1"), delimiter=";"))
print("colunas:", list(rows[0].keys()))
alvos = {"TAESA":"TRANSMISSORA ALIAN", "ISA":"ISA ENERGIA", "ISA2":"TRANSMISS", "ALUPAR":"ALUPAR"}
nomes = collections.Counter(r["Nome_Companhia"] for r in rows if any(k in r["Nome_Companhia"].upper() for k in ["TRANSMISS","ALUPAR","ISA "]))
print(nomes.most_common(30))
