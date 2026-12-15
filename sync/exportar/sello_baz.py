"""Exporta (solo lectura) los libros con sello BAZ y propone su sello original por el prefijo del ISBN o el proveedor."""
import collections, csv, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

ED = "x_studio_char_field_5p6_1jakala7o"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
prods = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["active", "in", [True, False]]],
                          ["name", "barcode", "brand_id", "qty_available", "proveedor", ED, "categ_id", "active"])
malo = {"BAZ", "S/M", "SM"}
isbn = lambda b: bool(re.fullmatch(r"97[89]\d{10}", b or ""))
sello = lambda p: (p["brand_id"] or [0, ""])[1]
buenos = [p for p in prods if sello(p) and sello(p) not in malo and isbn(p["barcode"])]
pref = collections.defaultdict(collections.Counter)
for p in buenos:
    for L in range(7, 11):
        pref[p["barcode"][:L]][sello(p)] += 1
prov_sellos = collections.defaultdict(collections.Counter)
for p in prods:
    if sello(p) and sello(p) not in malo and p["proveedor"]:
        prov_sellos[p["proveedor"][1]][sello(p)] += 1
meta_ed = collections.defaultdict(collections.Counter)   # forma de EDITORIAL en Metadatos por sello
for p in prods:
    e = (p.get(ED) or "").strip()
    if sello(p) and sello(p) not in malo and e and e.upper() != "BAZ":
        meta_ed[sello(p)][e] += 1

filas = []
for p in prods:
    if sello(p) != "BAZ":
        continue
    prop, via = "", ""
    if isbn(p["barcode"]):
        for L in range(10, 6, -1):
            c = pref.get(p["barcode"][:L])
            if c:
                s, n = c.most_common(1)[0]
                tot = sum(c.values())
                if tot >= 3 and n / tot >= 0.8:
                    prop, via = s, f"ISBN {p['barcode'][:L]}… ({n} de {tot} libros)"
                    break
    if not prop and p["proveedor"]:
        c = prov_sellos.get(p["proveedor"][1])
        if c:
            s, n = c.most_common(1)[0]
            if n / sum(c.values()) >= 0.9:
                prop, via = s, f"Proveedor con un solo sello ({p['proveedor'][1]})"
    meta = meta_ed[prop].most_common(1)[0][0] if prop and meta_ed.get(prop) else ""
    filas.append([p["name"].strip(), p["barcode"] or "", prop, via or "Sin pista: buscar ISBN", (p.get(ED) or ""), meta,
                  p["qty_available"], (p["proveedor"] or [0, ""])[1], p["categ_id"][1], "Sí" if p["active"] else "Archivado", p["id"]])
filas.sort(key=lambda r: (-(r[6] > 0), r[2] == "", r[2], r[0]))
os.makedirs("salida", exist_ok=True)
with open("salida/sello_baz.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Libro", "ISBN", "Sello propuesto", "Cómo se encontró", "Editorial en Metadatos hoy", "Editorial en Metadatos propuesta",
                "Existencia", "Proveedor", "Categoría (no se toca)", "Activo", "ID Odoo"])
    w.writerows(filas)
print(len(filas), "libros BAZ;", sum(1 for f in filas if f[2]), "con sello propuesto")
