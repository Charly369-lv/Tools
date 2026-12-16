"""Solo lectura: libros con existencia cuyo ISBN de Metadatos no coincide con el código de barras."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0]],
                       ["default_code", "x_titulo", "name", "barcode", "x_studio_isbn", "x_studio_char_field_49b_1jakalh9u", "qty_available", "list_price"])
os.makedirs("salida", exist_ok=True)
n = 0
with open("salida/isbn_distinto.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["PLU", "Título interno", "Título en Metadatos", "Código de barras", "ISBN en Metadatos", "Existencia", "PVP"])
    for p in ps:
        b, i = (p["barcode"] or "").strip(), "".join(c for c in (p["x_studio_isbn"] or "") if c.isdigit() or c in "xX")
        if b and i and b != i:
            n += 1
            w.writerow([p["default_code"] or "", p["x_titulo"] or p["name"], p.get("x_studio_char_field_49b_1jakalh9u") or "", b, p["x_studio_isbn"], p["qty_available"], p["list_price"]])
print("CONTROL", n)
