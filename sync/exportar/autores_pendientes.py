"""Solo lectura: autores internos de libros con existencia que siguen sin coma, para revisión manual."""
import collections, csv, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
prods = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0]],
                          ["name", "x_titulo", "default_code", "x_studio_variedad", "brand_id"])
NO = re.compile(r"&|\bY\b|\bAND\b|S\.A|\d|^(LAS|LOS|EL|LA|LE|THE|DR\.?|DRA\.?|PAPA|SAN|SANTA|PEPPA|ESTUDIO|EDITORIAL|GRUPO|EQUIPO|INSTITUTO|SOCIEDAD|ASOCIACION|REAL|CLINICA|MADRE|PRINCIPE|LORD|SWAMI|SRI|LAMA|HERMANO|HERMANOS|HERMANAS|PROFESOR|MASTER|YOGI|RABI|BHANTE|SAINT|MARQUES|BARON|DOÑA)\b|\bLAMA\b|\bTV\b|[/;(]|COMPANY|NETWORK|GAMES|STUDIO|CINEMA|WARS|INSTITUTE|SERVICES")
g = collections.defaultdict(list)
for p in prods:
    a = (p["x_studio_variedad"] or "").strip()
    if a and "," not in a and " " in a and a not in ("SIN AUTOR", "VARIOS AUTORES"):
        g[a].append(p)
filas = []
for a, ps in g.items():
    tipo = "Parece que va así (confirmar)" if NO.search(a) else "Por revisar"
    e = ps[0]
    filas.append([tipo, a, "", len(ps), (e["x_titulo"] or e["name"])[:70], e["default_code"] or "", (e["brand_id"] or [0, ""])[1]])
filas.sort(key=lambda r: (r[0] != "Por revisar", r[1]))
os.makedirs("salida", exist_ok=True)
with open("salida/autores_pendientes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Situación", "Autor como está hoy", "Forma correcta (APELLIDO, NOMBRE)", "Libros con existencia", "Un libro de ejemplo", "PLU del ejemplo", "Sello"])
    w.writerows(filas)
print(len(filas), collections.Counter(r[0] for r in filas))
