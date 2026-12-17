"""Solo lectura: libros sin Título, con el nombre en cada idioma activo."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
TIT, AUT, ED = "x_studio_char_field_49b_1jakalh9u", "x_studio_char_field_6jq_1jakal40e", "x_studio_char_field_5p6_1jakala7o"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "=", False]]])
campos = ["name", "x_formato", TIT, AUT, ED, "x_studio_variedad", "brand_id", "barcode", "default_code", "categ_id", "qty_available", "x_studio_isbn"]
filas, en = {}, {}
for i in range(0, len(ids), 2000):
    for p in o.call("product.template", "read", [ids[i:i + 2000]], {"fields": campos, "context": {"lang": "es_GT"}}):
        filas[p["id"]] = p
    for p in o.call("product.template", "read", [ids[i:i + 2000]], {"fields": ["name"], "context": {"lang": "en_US"}}):
        en[p["id"]] = p["name"]
os.makedirs("salida", exist_ok=True)
with open("salida/sin_titulo_es.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "nombre_es", "nombre_en", "formato", "autor", "sello", "barras", "plu", "seccion", "exist", "meta_titulo", "meta_autor", "meta_editorial", "meta_isbn"])
    for i, p in filas.items():
        w.writerow([i, p["name"], en.get(i, ""), p["x_formato"] or "", p["x_studio_variedad"] or "", (p["brand_id"] or [0, ""])[1], p["barcode"] or "",
                    p["default_code"] or "", p["categ_id"][1].split(" / ")[-1], p["qty_available"], p.get(TIT) or "", p.get(AUT) or "", p.get(ED) or "", p.get("x_studio_isbn") or ""])
print("CONTROL sin titulo:", len(filas), "| con existencia:", sum(1 for p in filas.values() if p["qty_available"] > 0),
      "| nombre distinto es/en:", sum(1 for i, p in filas.items() if p["name"] != en.get(i)))
import gzip
d = gzip.compress(open("salida/sin_titulo_es.csv", "rb").read())
os.remove("salida/sin_titulo_es.csv")
for k in range(0, len(d), 300000):
    open("salida/p%02d" % (k // 300000), "wb").write(d[k:k + 300000])
