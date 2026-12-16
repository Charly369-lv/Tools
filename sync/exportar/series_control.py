"""Solo lectura: título, autor, serie y tomo de los libros con Título."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False]],
                       ["x_titulo", "x_studio_variedad", "x_serie", "x_tomo", "categ_id", "qty_available", "default_code"])
os.makedirs("salida", exist_ok=True)
with open("salida/series.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "plu", "titulo", "autor", "serie", "tomo", "seccion", "exist"])
    for p in ps:
        w.writerow([p["id"], p["default_code"] or "", p["x_titulo"], p["x_studio_variedad"] or "", p["x_serie"] or "", p["x_tomo"] or "", p["categ_id"][1].split(" / ")[-1], p["qty_available"]])
print("CONTROL", len(ps))
