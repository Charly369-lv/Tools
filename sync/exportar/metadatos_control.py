"""Solo lectura: cuántos libros tienen lleno cada campo de la pestaña Metadatos."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
C = {"ISBN": "x_studio_isbn", "NOMBRE DEL LIBRO": "x_studio_char_field_49b_1jakalh9u", "AUTOR": "x_studio_char_field_6jq_1jakal40e",
     "EDITORIAL": "x_studio_char_field_5p6_1jakala7o", "SERIE": "x_meta_serie", "TOMO": "x_meta_tomo", "TIPO PORTADA": "x_studio_char_field_29i_1jakakkfm",
     "GENERO": "x_studio_char_field_1j6_1jakaldk6", "SINOPSIS": "x_studio_sinopsis", "PAGINAS": "x_studio_no_de_pginas", "URL PORTADA": "x_studio_char_field_2jn_1jakakg4u",
     "codigo de barras": "barcode", "Titulo interno": "x_titulo"}
L = [["categ_id.complete_name", "=like", "2006 LIBROS%"]]
S = L + [["qty_available", ">", 0]]
n = lambda d: o.call("product.template", "search_count", [d])
print("CONTROL total", n(L), "con existencia", n(S))
for k, f in C.items():
    print("CONTROL", k, "| todos", n(L + [[f, "!=", False]]), "| con existencia", n(S + [[f, "!=", False]]))
ps = o.search_read_all("product.template", S, ["barcode", "x_studio_isbn"])
dif = sum(1 for p in ps if p["barcode"] and p["x_studio_isbn"] and "".join(c for c in p["x_studio_isbn"] if c.isdigit()) != p["barcode"])
print("CONTROL isbn distinto del codigo de barras (con existencia):", dif, "| con barras y sin isbn:", sum(1 for p in ps if p["barcode"] and not p["x_studio_isbn"]))
os.makedirs("salida", exist_ok=True); open("salida/ok.txt", "w").write("ok")
