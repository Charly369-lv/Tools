"""Solo lectura: autores internos de libros con existencia escritos sin coma, con el orden propuesto «APELLIDO, NOMBRE»."""
import collections, csv, os, re, sys, unicodedata
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

META = "x_studio_char_field_6jq_1jakal40e"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
todos = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["active", "in", [True, False]]],
                          ["x_studio_variedad", META, "qty_available"])
T, S, M = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter)
for p in todos:
    a = (p["x_studio_variedad"] or "").strip()
    if not a:
        continue
    T[a] += 1
    if (p["qty_available"] or 0) > 0:
        S[a] += 1
        if p.get(META):
            M[a][p[META]] += 1

def st(s):
    return re.sub(r"\s+", " ", "".join(c if c in "ñÑ" else unicodedata.normalize("NFD", c)[0] for c in s)).upper().strip()

def palabras(s):
    return " ".join(sorted(st(s).replace(",", " ").replace(".", " ").split()))

NO = re.compile(r"&|\bY\b|\bAND\b|S\.A|\d|^(LAS|LOS|EL|LA|LE|DR\.?|DRA\.?|PAPA|SAN|SANTA|PEPPA|ESTUDIO|EDITORIAL|GRUPO|EQUIPO|INSTITUTO|SOCIEDAD|ASOCIACION|REAL|CLINICA|MADRE|PRINCIPE|LORD|SWAMI|SRI|LAMA|HERMANO|HERMANOS|HERMANAS|PROFESOR|MASTER|YOGI|RABI|BHANTE|SAINT|MARQUES|BARON|DOÑA)\b|\bLAMA\b|\bTV\b|PANAMERICANA|DISNEY|POKEMON|STAR WARS|CARTOON|COMPANY|NETWORK|CINEMA|GAMES|NOT SPECIFIED|\bII\b|\(")
filas = []
for a, n in S.items():
    if "," in a or len(a.split()) < 2 or a in ("SIN AUTOR", "VARIOS AUTORES"):
        continue
    w = a.split()
    prop = como = ""
    if "/" in a or ";" in a:
        como = "Varios autores: revisar"
    else:
        c = []
        for k in range(1, len(w)):
            c += [" ".join(w[k:]) + ", " + " ".join(w[:k]), " ".join(w[:k]) + ", " + " ".join(w[k:])]
        ex = sorted({x for x in c if T.get(x)}, key=lambda x: -T[x])
        if ex:
            prop, como = ex[0], f"Ya existe en la lista ({T[ex[0]]} libros)"
        else:
            m = next((x for x, _ in M[a].most_common() if "," in x and "/" not in x and palabras(x) == palabras(a)), None)
            if m:
                prop, como = st(m), "Según Metadatos"
            else:
                prop, como = w[-1] + ", " + " ".join(w[:-1]), "Propuesta: invertir (revisar)"
    cambiar = "Revisar" if not prop else ("No" if NO.search(a) else "Sí")
    filas.append([cambiar, a, prop, como, n, T[a]])
filas.sort(key=lambda r: (-r[4], r[1]))
os.makedirs("salida", exist_ok=True)
with open("salida/autores_orden.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["¿Cambiar?", "Autor actual", "Autor propuesto", "Cómo se encontró", "Libros con existencia", "Libros en total"])
    w.writerows(filas)
print(len(filas), "autores;", collections.Counter(r[0] for r in filas))
