"""Solo lectura: segunda fuente para el autor de una lista corta de libros (por ISBN)."""
import csv, json, os, re, sys, time, urllib.request, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
plus = json.load(open(os.path.join(os.path.dirname(__file__), "lista_control.json")))
ps = o.call("product.template", "search_read", [[["default_code", "in", plus]]], {"fields": ["default_code", "barcode", "x_studio_variedad", "x_autor_id", "x_titulo"]})
cod = {}
def gb(i):
    for espera in (0, 20, 60):
        time.sleep(espera)
        try:
            with urllib.request.urlopen("https://www.googleapis.com/books/v1/volumes?q=isbn:" + i + "&fields=items(volumeInfo(title,authors))&maxResults=1", timeout=25) as r:
                cod[200] = cod.get(200, 0) + 1
                v = (json.loads(r.read().decode()).get("items") or [{}])[0].get("volumeInfo", {})
                return v.get("title", ""), " / ".join(v.get("authors", []))
        except urllib.error.HTTPError as e:
            cod[e.code] = cod.get(e.code, 0) + 1
            if e.code != 429:
                return "", ""
        except Exception:  # noqa: BLE001
            cod[0] = cod.get(0, 0) + 1
    return "", "?"
os.makedirs("salida", exist_ok=True)
with open("salida/segunda.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["id", "plu", "barras", "autor", "autor_id", "titulo", "gb_titulo", "gb_autor"])
    fallos = 0
    for p in ps:
        t, a = ("", "?") if fallos >= 8 else gb(p["barcode"] or "")
        fallos = fallos + 1 if a == "?" else 0
        w.writerow([p["id"], p["default_code"], p["barcode"], p["x_studio_variedad"] or "", (p["x_autor_id"] or [0, ""])[1], p["x_titulo"], t, a])
        time.sleep(1.1)
print("CONTROL", len(ps), cod)
