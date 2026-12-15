"""Solo lectura: libros con existencia que aún no tienen Título, y conteos de control."""
import collections, csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
TIT = "x_studio_char_field_49b_1jakalh9u"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0]],
                       ["name", "x_titulo", "x_formato", TIT, "x_studio_variedad", "brand_id", "barcode", "default_code", "categ_id", "qty_available"])
con = [p for p in ps if p["x_titulo"]]
nom = collections.Counter(p["name"] for p in con)
print("CONTROL libros con existencia:", len(ps), "| con Título:", len(con), "| sin Título:", len(ps) - len(con),
      "| nombres repetidos:", sum(1 for v in nom.values() if v > 1), "| sin sello (con Título):", sum(1 for p in con if not p["brand_id"]))
os.makedirs("salida", exist_ok=True)
with open("salida/titulos_pendientes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "nombre", "meta", "autor", "sello", "isbn", "plu", "categoria", "exist"])
    for p in ps:
        if not p["x_titulo"]:
            w.writerow([p["id"], p["name"], p.get(TIT) or "", p["x_studio_variedad"] or "", (p["brand_id"] or [0, ""])[1], p["barcode"] or "",
                        p["default_code"] or "", p["categ_id"][1].split(" / ")[-1], p["qty_available"]])
