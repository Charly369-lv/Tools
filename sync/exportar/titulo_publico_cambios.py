"""Solo lectura: cómo cambiaría el título público con la regla actual."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
import publico  # noqa: E402
T = "x_studio_char_field_49b_1jakalh9u"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False]], ["x_titulo", "x_formato", T, "qty_available"])
os.makedirs("salida", exist_ok=True)
n = 0
with open("salida/cambios.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["id", "antes", "despues", "exist"])
    for p in ps:
        t = publico.titulo({"titulo": p["x_titulo"], "formato": p["x_formato"] or ""})
        if t != (p.get(T) or ""):
            n += 1; w.writerow([p["id"], p.get(T) or "", t, p["qty_available"]])
print("CONTROL libros", len(ps), "cambian", n)
