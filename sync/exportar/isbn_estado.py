"""Solo lectura: libros cuyo ISBN de Metadatos no coincide con el código de barras."""
import csv, os, sys, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"]]])
def ok(b):
    b = (b or "").strip()
    if not re.fullmatch(r"97[89]\d{10}", b):
        return False
    return (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(b[:12])) % 10) % 10 == int(b[12])
os.makedirs("salida", exist_ok=True)
n = {}
with open("salida/isbn_estado.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["id", "plu", "nombre", "barras", "isbn_meta", "exist", "caso"])
    for i in range(0, len(ids), 3000):
        for p in o.call("product.template", "read", [ids[i:i + 3000]], {"fields": ["name", "barcode", "x_studio_isbn", "default_code", "qty_available"], "context": {"lang": "es_GT"}}):
            b, m = (p["barcode"] or "").strip(), (p["x_studio_isbn"] or "").strip()
            if b == m:
                continue
            caso = "a" if ok(b) and not ok(m) else "b" if ok(b) and ok(m) else "c" if ok(m) else "d"
            k = caso + ("+" if p["qty_available"] > 0 else "0")
            n[k] = n.get(k, 0) + 1
            w.writerow([p["id"], p["default_code"] or "", p["name"], b, m, p["qty_available"], caso])
print("CONTROL", n)
