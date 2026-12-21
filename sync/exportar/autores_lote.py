"""Solo lectura: autor publicado (por ISBN) de los libros con existencia en un rango de referencias."""
import json, os, re, sys, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
DESDE, HASTA = 159370, 159420
ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0]]])
ps = o.call("product.template", "read", [ids], {"fields": ["default_code", "barcode", "x_studio_isbn", "x_studio_variedad", "brand_id", "name"]})
ps = [p for p in ps if str(p.get("default_code") or "").isdigit() and DESDE <= int(p["default_code"]) <= HASTA]
UA = {"User-Agent": "Mozilla/5.0"}
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""
isbn = lambda b: b if re.fullmatch(r"97[89]\d{10}", b or "") else ""
for p in ps:
    p["isbn"] = isbn(p["barcode"]) or isbn(p.get("x_studio_isbn"))
L = [p["isbn"] for p in ps if p["isbn"]]
ol = {}
for k in range(0, len(L), 40):
    try:
        for kk, v in json.loads(get("https://openlibrary.org/api/books?format=json&jscmd=data&bibkeys=" + ",".join("ISBN:" + i for i in L[k:k + 40])) or "{}").items():
            ol[kk[5:]] = (v.get("title", ""), "; ".join(a.get("name", "") for a in v.get("authors", [])), "; ".join(x.get("name", "") for x in v.get("publishers", [])))
    except Exception:  # noqa: BLE001
        pass
gb = {}
for i in L:
    try:
        v = json.loads(get("https://www.googleapis.com/books/v1/volumes?q=isbn:" + i + "&maxResults=1"))["items"][0]["volumeInfo"]
        gb[i] = (v.get("title", ""), "; ".join(v.get("authors", [])), v.get("publisher", ""))
    except Exception:  # noqa: BLE001
        pass
out = os.environ.get("SALIDA", "salida")
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "autores_lote.json"), "w") as f:
    json.dump([{"plu": p["default_code"], "isbn": p["isbn"], "nombre": p["name"], "autor": p.get("x_studio_variedad"), "sello": (p.get("brand_id") or [0, ""])[1], "ol": ol.get(p["isbn"]), "gb": gb.get(p["isbn"])} for p in ps], f, ensure_ascii=False)
print("libros", len(ps), "ol", len(ol), "gb", len(gb))
