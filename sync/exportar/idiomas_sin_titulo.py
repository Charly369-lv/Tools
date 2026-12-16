"""Solo lectura: ¿el nombre del producto es igual en todos los idiomas activos?"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
langs = [l["code"] for l in o.call("res.lang", "search_read", [[["active", "=", True]]], {"fields": ["code"]})]
print("CONTROL idiomas activos:", langs)
dom = [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "=", False]]
ids = o.call("product.template", "search", [dom])
print("CONTROL libros SIN titulo:", len(ids))
nombres = {}
for lg in langs:
    d = {}
    for i in range(0, len(ids), 3000):
        for p in o.call("product.template", "read", [ids[i:i + 3000]], {"fields": ["name"], "context": {"lang": lg}}):
            d[p["id"]] = p["name"]
    nombres[lg] = d
base = langs[0]
for lg in langs[1:]:
    dif = [i for i in ids if nombres[lg].get(i) != nombres[base].get(i)]
    print(f"CONTROL nombre distinto entre {base} y {lg}:", len(dif))
    for i in dif[:40]:
        print("CONTROL   ", base, "=", nombres[base][i][:70], "|", lg, "=", nombres[lg][i][:70])
for lg in langs:
    print("CONTROL con raya (formato nuevo) en", lg, ":", sum(1 for v in nombres[lg].values() if " — " in (v or "") or "[" in (v or "")))
os.makedirs("salida", exist_ok=True); open("salida/ok.txt", "w").write("ok")
