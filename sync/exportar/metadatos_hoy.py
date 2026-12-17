"""Solo lectura: cómo están hoy los datos públicos de los libros con existencia."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
T, A, E, P = "x_studio_char_field_49b_1jakalh9u", "x_studio_char_field_6jq_1jakal40e", "x_studio_char_field_5p6_1jakala7o", "x_studio_char_field_29i_1jakakkfm"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0]]])
os.makedirs("salida", exist_ok=True)
n = 0
with open("salida/metadatos_hoy.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["PLU", "Nombre interno", "NOMBRE DEL LIBRO", "AUTOR", "EDITORIAL", "SERIE", "TOMO", "TIPO PORTADA", "ISBN", "Existencia", "Estado"])
    filas = []
    for i in range(0, len(ids), 3000):
        for p in o.call("product.template", "read", [ids[i:i + 3000]], {"fields": ["name", "default_code", "x_titulo", T, A, E, P, "x_meta_serie", "x_meta_tomo", "x_studio_isbn", "qty_available"], "context": {"lang": "es_GT"}}):
            filas.append([p["default_code"] or "", p["name"], p.get(T) or "", p.get(A) or "", p.get(E) or "", p.get("x_meta_serie") or "", p.get("x_meta_tomo") or "", p.get(P) or "",
                          p.get("x_studio_isbn") or "", int(p["qty_available"]), "Listo" if p["x_titulo"] else "Pendiente de revisar"])
    filas.sort(key=lambda r: (r[10] != "Listo", r[2]))
    w.writerows(filas)
print("CONTROL", len(filas), sum(1 for r in filas if r[10] == "Listo"))
