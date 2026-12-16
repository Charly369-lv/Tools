"""Solo lectura: campos de una ficha en los dos idiomas (prueba de sincronización)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
C = ["name", "x_titulo", "x_studio_variedad", "x_studio_char_field_49b_1jakalh9u", "x_studio_char_field_6jq_1jakal40e", "x_studio_char_field_5p6_1jakala7o",
     "x_studio_char_field_1j6_1jakaldk6", "x_studio_no_de_pginas", "x_studio_isbn", "x_studio_sinopsis", "x_studio_char_field_2jn_1jakakg4u", "x_studio_nombre_del_libro", "write_date"]
for lg in ("es_GT", "en_US"):
    p = o.call("product.template", "read", [[75364]], {"fields": C, "context": {"lang": lg}})[0]
    for k in C:
        print("CONTROL", lg, k, "=", str(p.get(k))[:110])
os.makedirs("salida", exist_ok=True); open("salida/ok.txt", "w").write("ok")
