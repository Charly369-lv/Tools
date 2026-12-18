"""Solo lectura: libros con existencia cuyo autor interno no coincide con el del catálogo abierto (mismo ISBN y mismo título)."""
import csv, json, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
import titulo_es as T  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False], ["qty_available", ">", 0]],
                       ["default_code", "x_titulo", "x_studio_variedad", "barcode", "brand_id", "qty_available"])
isbn = sorted({p["barcode"] for p in ps if re.fullmatch(r"97[89]\d{10}", p["barcode"] or "")})
ol = {}
for k in range(0, len(isbn), 60):
    for intento in (1, 2):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://openlibrary.org/api/books?format=json&jscmd=data&bibkeys=" + ",".join("ISBN:" + i for i in isbn[k:k + 60]), headers={"User-Agent": "catalogo-interno/1.0"}), timeout=45) as r:
                for kk, v in json.loads(r.read().decode()).items():
                    ol[kk[5:]] = (v.get("title") or "", [a.get("name", "") for a in v.get("authors", [])])
            break
        except Exception:  # noqa: BLE001
            time.sleep(3)
    time.sleep(0.4)
os.makedirs("salida", exist_ok=True)
n = {"con_dato": 0, "titulo_igual": 0, "autor_distinto": 0, "sin_autor_y_hay": 0}
with open("salida/autores.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["plu", "titulo", "autor_interno", "autor_catalogo", "sello", "exist", "caso"])
    for p in ps:
        d = ol.get(p["barcode"] or "")
        if not d or not d[1]:
            continue
        n["con_dato"] += 1
        tk, ck = T.clave(p["x_titulo"]), T.clave(re.split(r"[:.(]", d[0])[0])
        if not (tk and ck and (tk == ck or (min(len(tk), len(ck)) >= 8 and (tk.startswith(ck) or ck.startswith(tk))))):
            continue
        n["titulo_igual"] += 1
        a = T.norm(p["x_studio_variedad"] or "")
        pal = {x for x in re.split(r"[^A-ZÑ]+", a) if len(x) >= 4}
        cat = {x for x in re.split(r"[^A-ZÑ]+", T.norm(" ".join(d[1]))) if len(x) >= 4}
        if a in ("", "SIN AUTOR", "S/V"):
            caso = "sin autor"; n["sin_autor_y_hay"] += 1
        elif a in ("VARIOS AUTORES",) or (pal & cat) or not pal or not cat:
            continue
        else:
            caso = "distinto"; n["autor_distinto"] += 1
        w.writerow([p["default_code"], p["x_titulo"], p["x_studio_variedad"] or "", " / ".join(d[1]), (p["brand_id"] or [0, ""])[1], int(p["qty_available"]), caso])
print("CONTROL libros", len(ps), "isbn", len(isbn), "catalogo", len(ol), n)
