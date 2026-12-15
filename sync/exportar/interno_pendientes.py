"""Solo lectura: libros con existencia (datos internos y de Metadatos) y propuesta de sello para los que no lo tienen."""
import collections, csv, os, re, sys, unicodedata
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
TIT, AUT, ED = "x_studio_char_field_49b_1jakalh9u", "x_studio_char_field_6jq_1jakal40e", "x_studio_char_field_5p6_1jakala7o"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["active", "in", [True, False]]],
                       ["name", "x_titulo", "x_formato", TIT, AUT, ED, "x_studio_variedad", "brand_id", "barcode", "default_code",
                        "categ_id", "qty_available", "list_price", "active"])
malo = {"BAZ", "S/M", "SM", "S/E"}
norm = lambda s: re.sub(r"[^A-Z0-9Ñ]", "", "".join(c for c in unicodedata.normalize("NFD", (s or "").upper().replace("Ñ", "\0")) if unicodedata.category(c) != "Mn").replace("\0", "Ñ"))
isbn = lambda b: bool(re.fullmatch(r"97[89]\d{10}", b or ""))
sello = lambda p: (p["brand_id"] or [0, ""])[1].strip()
bueno = lambda p: sello(p) and sello(p) not in malo and "LIQ" not in sello(p)
pref = collections.defaultdict(collections.Counter)
for p in ps:
    if bueno(p) and isbn(p["barcode"]):
        for L in range(7, 12):
            pref[p["barcode"][:L]][sello(p)] += 1
marcas = {norm(r["name"]): r["name"].strip() for r in o.search_read_all("product.brand", [], ["name"])}
os.makedirs("salida", exist_ok=True)
n = 0
with open("salida/libros.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "nombre", "titulo", "formato", "autor", "sello", "isbn", "plu", "seccion", "exist", "pvp", "meta_titulo", "meta_autor", "meta_editorial", "sello_isbn", "isbn_n", "isbn_pct", "sello_meta"])
    for p in ps:
        if not p["active"] or p["qty_available"] <= 0:
            continue
        si, sn, sp, sm = "", "", "", ""
        if not bueno(p):
            n += 1
            if isbn(p["barcode"]):
                for L in range(11, 6, -1):
                    c = pref.get(p["barcode"][:L])
                    if c and sum(c.values()) >= 5:
                        s, k = c.most_common(1)[0]
                        si, sn, sp = s, sum(c.values()), round(100 * k / sum(c.values()))
                        break
            sm = marcas.get(norm(p.get(ED)), "")
        w.writerow([p["id"], p["name"], p["x_titulo"] or "", p["x_formato"] or "", p["x_studio_variedad"] or "", sello(p), p["barcode"] or "",
                    p["default_code"] or "", p["categ_id"][1].split(" / ")[-1], p["qty_available"], p["list_price"], p.get(TIT) or "", p.get(AUT) or "", p.get(ED) or "", si, sn, sp, sm])
print("CONTROL sin sello válido con existencia:", n)
