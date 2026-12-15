"""Solo lectura: libros con existencia donde el autor de Metadatos no coincide con «Autor (lista)»."""
import collections, csv, os, re, sys, unicodedata
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

META = "x_studio_char_field_6jq_1jakal40e"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
prods = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0]],
                          ["name", "x_autor_id", META, "qty_available"])

def base(s):
    s = "".join(c if c in "ñÑ" else unicodedata.normalize("NFD", c)[0] for c in (s or "")).upper()
    return re.sub(r"[^A-ZÑ0-9 ]", " ", s)

def pal(s):
    return frozenset(w for w in base(s).split() if len(w) > 1 or w.isdigit())

MIN = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "VAN", "VON", "DER", "DA", "DI", "DU", "LE", "EL", "E", "I"}

def capital(w):
    if w in MIN:
        return w.lower()
    if re.fullmatch(r"([A-ZÑ]\.)+[A-ZÑ]?\.?", w):          # iniciales: J.K. / J. J.
        return w
    out = "-".join(x[:1] + x[1:].lower() for x in w.split("-"))
    out = re.sub(r"^(Mc)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r"^(O')([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
    return out

def publica(autor, variantes):
    """Nombre como lo escribe el cliente: «Miguel Ángel Asturias», con tildes tomadas de Metadatos."""
    tild = {}
    for v in variantes:
        for w in re.findall(r"[^\s,;/]+", v.upper()):
            tild.setdefault(base(w).strip(), w) if w != base(w).strip() else None
    partes = []
    for a in autor.split(" / "):
        if "," in a:
            ap, no = [x.strip() for x in a.split(",", 1)]
            a = f"{no} {ap}"
        ws = [tild.get(base(w).strip(), w) for w in a.split()]
        nombre = " ".join(capital(w) for w in ws)
        partes.append(nombre[:1].upper() + nombre[1:])
    return " / ".join(partes)

grupos = collections.defaultdict(lambda: collections.defaultdict(list))
for p in prods:
    if not p["x_autor_id"]:
        continue
    grupos[p["x_autor_id"][1]][(p.get(META) or "").strip()].append(p)

filas, resumen = [], collections.Counter()
for autor, formas in grupos.items():
    pa = pal(autor)
    if autor in ("SIN AUTOR", "VARIOS AUTORES"):
        continue
    prop = publica(autor, [m for m in formas if m and pal(m) == pa])
    if len(formas) == 1 and next(iter(formas)) == prop:
        continue
    for m, ps in formas.items():
        if m == prop:
            continue
        pm = pal(m)
        if not m or base(m).strip() in ("DESCONOCIDO", "ANONIMO", "S A", "N A", "SIN AUTOR"):
            tipo = "Metadatos sin autor"
        elif pm == pa:
            tipo = "Solo la forma de escribirlo"
        elif pa <= pm:
            tipo = "Metadatos trae más autores"
        elif pm and pm <= pa:
            tipo = "Metadatos trae menos palabras"
        else:
            tipo = "Otro autor: revisar"
        resumen[tipo] += len(ps)
        filas.append([tipo, autor, m, prop, len(ps), sum(p["qty_available"] for p in ps),
                      "; ".join(p["name"][:60] for p in ps[:3]), " ".join(str(p["id"]) for p in ps)])
orden = {"Otro autor: revisar": 0, "Metadatos trae menos palabras": 1, "Metadatos trae más autores": 2, "Metadatos sin autor": 3, "Solo la forma de escribirlo": 4}
filas.sort(key=lambda r: (orden[r[0]], -r[4], r[1]))
os.makedirs("salida", exist_ok=True)
with open("salida/autores_metadatos.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Qué pasa", "Autor (lista interna)", "Autor en Metadatos hoy", "Autor público propuesto (como lo escribe el cliente)", "Libros", "Existencia", "Ejemplos", "IDs Odoo"])
    w.writerows(filas)
print(len(filas), "filas;", dict(resumen))
