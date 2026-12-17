"""Exporta (solo lectura) los libros cuyo título trae escrito el formato, con el formato propuesto y el título limpio."""
import csv, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

TIT = "x_studio_char_field_49b_1jakalh9u"
REGLAS = [  # (formato, patrón)
    ("TD", r"\(TD\)|\bTD\b|TAPA DURA|PASTA DURA|\bHARDCOVER\b|\bCARTON[EÉ]\b"),
    ("CARTONE", r"BOARD ?BOOK|LIBRO DE CART[OÓ]N|\bDE CART[OÓ]N\b"),
    ("BOLSILLO", r"\(BOLSILLO\)|\bBOLSILLO\b|\bPOCKET\b"),
    ("ESTUCHE", r"ESTUCHE|BOX ?SET|\bPACK\b"),
    ("POP-UP", r"POP.?UP"),
    ("+CD", r"\+ ?CD\b|CON CD\b|\+ ?DVD\b|CON DVD\b"),
    ("INTERACTIVO", r"CON SONIDOS?|\bSONIDOS\b|TEXTURAS|STICKERS?|PEGATINAS|IMANES|MAGN[EÉ]TIC"),
]

def limpiar(t, pat):
    s = re.sub(r"\s*[\(\[]\s*(" + pat + r")\s*[\)\]]", " ", t, flags=re.I)        # (TAPA DURA)
    s = re.sub(r"\s*[-–,/]\s*(" + pat + r")\s*(?=$|[-–,/])", " ", s, flags=re.I)   # - TAPA DURA
    s = re.sub(r"\s+(" + pat + r")\s*$", " ", s, flags=re.I)                      # ... TAPA DURA (al final)
    s = re.sub(r"\s*[-–,/]\s*$", "", s)
    return re.sub(r"\s+", " ", s).strip(" -–,")

o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
prods = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"]],
                          ["name", TIT, "x_studio_variedad", "qty_available"])
filas = []
for p in prods:
    t = (p.get(TIT) or "").strip()
    if not t:
        continue
    T = t.upper()
    hallados = [(f, pat) for f, pat in REGLAS if re.search(pat, T, re.I)]
    if not hallados:
        continue
    f, pat = hallados[0]
    limpio = limpiar(t, pat)
    quedo = re.search(pat, limpio.upper(), re.I) is not None
    revisar = "Sí" if (len(hallados) > 1 or quedo or limpio == t or len(limpio) < 3 or f == "TD" and re.search(r"CARTON", T)) else ""
    filas.append([p["name"].strip(), t, f, limpio, revisar, p.get("x_studio_variedad") or "", p["qty_available"], p["id"]])
filas.sort(key=lambda r: (r[2], -r[6], r[1]))
os.makedirs("salida", exist_ok=True)
with open("salida/formatos.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Nombre actual en el sistema", "Nombre del libro (Metadatos)", "Formato propuesto", "Título limpio propuesto", "Revisar", "Autor", "Existencia", "ID Odoo"])
    w.writerows(filas)
print(len(filas), "libros con formato en el título")
