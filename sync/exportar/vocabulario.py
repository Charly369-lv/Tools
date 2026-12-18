"""Solo lectura: palabras que aparecen en los títulos internos, con su frecuencia."""
import collections, csv, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
c = collections.Counter(); n = 0
for p in o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False]], ["x_titulo"]):
    n += 1
    c.update(re.findall(r"[^\W\d_]+", p["x_titulo"].upper()))
os.makedirs("salida", exist_ok=True)
with open("salida/vocabulario.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    for k, v in c.most_common():
        w.writerow([k, v])
print("CONTROL titulos", n, "palabras", len(c))
