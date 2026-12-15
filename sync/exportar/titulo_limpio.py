"""Exporta (solo lectura) el título limpio propuesto de los libros con existencia: sin sello, género, autor ni formato."""
import collections, csv, os, re, sys, unicodedata
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

TIT = "x_studio_char_field_49b_1jakalh9u"
FORMATOS = [("TD", r"\(TD\)|\bTD\b|\(?TAPA DURA\)?|\(?PASTA DURA\)?|\bHARDCOVER\b|\bCARTON[EÉ]\b"),
            ("BOLSILLO", r"\(BOLSILLO\)|\bBOLSILLO\b"),
            ("ESTUCHE", r"\(ESTUCHE\)|\bESTUCHE\b"),
            ("POP-UP", r"\(POP.?UP\)"),
            ("+CD", r"\+ ?CD\b|\bCON CD\b|\+ ?DVD\b|\bCON DVD\b")]

def sin_tildes(s):
    return "".join(ch if ch in "ñÑ" else unicodedata.normalize("NFD", ch)[0] for ch in (s or "")).upper()

def norm(s):
    return re.sub(r"\s+", " ", sin_tildes(s)).strip(" .,-/")

o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
todos = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"]],
                          ["name", TIT, "brand_id", "x_studio_variedad", "categ_id", "qty_available"])

# Géneros: frases que aparecen justo antes del autor en muchos nombres
suf = collections.Counter()
for p in todos:
    n, a = norm(p["name"]), norm(p["x_studio_variedad"])
    if a and a not in ("SIN AUTOR", "VARIOS AUTORES") and n.endswith(" " + a):
        palabras = n[: -len(a)].split()
        for k in range(1, 6):
            if len(palabras) > k:
                suf[" ".join(palabras[-k:])] += 1
cats = {norm(re.sub(r"^\d+\s*", "", p["categ_id"][1].split(" / ")[-1])) for p in todos}
ART = {"EL", "LA", "LOS", "LAS", "UN", "UNA", "UNOS", "UNAS", "THE", "Y", "DE", "DEL"}
generos = {g for g, c in suf.items() if c >= 25 and not re.search(r"\d", g) and g.split()[0] not in ART and not g.endswith(",")} | {c for c in cats if c}
generos = sorted(generos, key=len, reverse=True)

def limpiar(p):
    t, notas = norm(p["name"]), []
    t = re.sub(r"\s+-\s*\d{3,7}$", "", t)          # sufijo de PLU de nombres estilo web («... - 150699»)
    sello = norm((p["brand_id"] or [0, ""])[1])
    autor = norm(p["x_studio_variedad"])
    if sello and t.startswith(sello + " "):
        t = t[len(sello) + 1:]
    if autor and autor not in ("SIN AUTOR", "VARIOS AUTORES", "S/V") and t.endswith(" " + autor):
        t = t[: -len(autor) - 1].strip(" .")
    elif autor and autor not in ("SIN AUTOR", "VARIOS AUTORES", "S/V") and autor in t:
        notas.append("el autor aparece en medio")
    t = re.sub(r"\s*\b(V\.?\s?V\.?\s?A\.?\s?A\.?|VV\.?\s?AA\.?|VARIOS AUTORES|VARIOS)$", "", t).strip(" .,-")
    for g in generos:
        if t.endswith(" " + g):
            t = t[: -len(g) - 1].strip(" .")
            break
    formato = ""
    for f, pat in FORMATOS:
        if re.search(pat, t):
            formato = f
            # dentro de un paréntesis con más texto se quita solo la palabra del formato: «(INCLUYE POSTER - TAPA DURA)»
            t = re.sub(r"\(([^()]*?)\s*[-,/+]?\s*(?:" + pat + r")\s*[-,/+]?\s*([^()]*)\)",
                       lambda m: "(" + " ".join(x for x in (m.group(1).strip(" -,/+"), m.group(2).strip(" -,/+")) if x) + ")", t)
            t = re.sub(r"\s*[\[]?\s*(" + pat + r")\s*[\]]?", " ", t)
            t = re.sub(r"\(\s*\)", "", t)
            break
    t = re.sub(r"\s*\(\s*(TAPA BLANDA|RUSTICA|PASTA BLANDA)\s*\)|\s*\b(TAPA BLANDA|PASTA BLANDA)\b", "", t)  # es lo normal: no se indica
    t = re.sub(r"\s+", " ", t).strip(" .,-/")
    m0 = re.match(r"^(EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE)\s+(.+)$", t)   # artículo al final, como en todo el sistema
    if m0 and "," not in m0.group(2)[-6:]:
        t = f"{m0.group(2)}, {m0.group(1)}"
    # ¿El título de Metadatos está limpio y coincide?
    m = norm(p.get(TIT))
    if m and not (sello and m.startswith(sello + " ")) and not (autor and len(autor) > 4 and autor in m):
        mf = m
        for f, pat in FORMATOS:
            mf = re.sub(r"\s*[\(\[]?\s*(" + pat + r")\s*[\)\]]?", " ", mf)
        mf = re.sub(r"\s+", " ", mf).strip(" .,-/")
        m1 = re.match(r"^(EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE)\s+(.+)$", mf)
        if m1:
            mf = f"{m1.group(2)}, {m1.group(1)}"
        if mf == t:
            notas.append("coincide con Metadatos")
        elif len(mf) >= 3:
            notas.append("Metadatos dice: " + mf)
    if len(t) < 3:
        notas.append("quedó muy corto")
    return t, formato, notas

filas = []
for p in todos:
    if (p["qty_available"] or 0) <= 0:
        continue
    t, f, notas = limpiar(p)
    a = norm(p["x_studio_variedad"])
    nombre = t + (f" ({f})" if f else "") + (f" — {a}" if a and a not in ("S/V", "SIN AUTOR") else "")
    rev = "" if "coincide con Metadatos" in notas else "Revisar"
    filas.append([p["name"].strip(), t, f, a, nombre, rev, "; ".join(notas), p["qty_available"], p["id"]])
filas.sort(key=lambda r: (r[5] == "", r[0]))
os.makedirs("salida", exist_ok=True)
with open("salida/titulo_limpio.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Nombre actual", "Título limpio propuesto", "Formato", "Autor", "Nombre nuevo propuesto", "Revisar", "Notas", "Existencia", "ID Odoo"])
    w.writerows(filas)
print(len(filas), "libros con existencia;", sum(1 for f in filas if not f[5]), "coinciden con Metadatos;", len(generos), "géneros detectados")
