"""Solo lectura: propuesta de título para libros sin Título y sin existencia, desde el nombre en español."""
import csv, hashlib, json, os, sys, time, urllib.request, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
import titulo_es as T  # noqa: E402
TIT = "x_studio_char_field_49b_1jakalh9u"
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "=", False], ["qty_available", "<=", 0]]])
ps = []
for i in range(0, len(ids), 2000):
    ps += o.call("product.template", "read", [ids[i:i + 2000]], {"fields": ["name", "x_formato", TIT, "x_studio_variedad", "brand_id", "barcode", "default_code"], "context": {"lang": "es_GT"}})
isbn = lambda b: b if re.fullmatch(r"97[89]\d{10}", b or "") else ""
lista = sorted({isbn(p["barcode"]) for p in ps} - {""})
ol = {}
for k in range(0, len(lista), 50):
    try:
        with urllib.request.urlopen(urllib.request.Request("https://openlibrary.org/api/books?format=json&jscmd=data&bibkeys=" + ",".join("ISBN:" + i for i in lista[k:k + 50]), headers={"User-Agent": "catalogo-interno/1.0"}), timeout=40) as r:
            for kk, v in json.loads(r.read().decode()).items():
                ol[kk[5:]] = (v.get("title") or "") + ((": " + v["subtitle"]) if v.get("subtitle") else "")
    except Exception:  # noqa: BLE001
        pass
    time.sleep(0.7)
os.makedirs("salida", exist_ok=True)
n = {}
with open("salida/propuesta.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["id", "plu", "barras", "nombre", "titulo", "formato", "autor", "sello", "meta", "ol", "grupo", "por", "h"])
    for p in ps:
        d = {"nombre_es": p["name"], "sello": (p["brand_id"] or [0, ""])[1], "autor": p["x_studio_variedad"] or "", "formato": p["x_formato"] or "", "meta_titulo": p.get(TIT) or ""}
        g, por, t, fm = T.decidir(d, ol.get(p["barcode"] or "", ""), con_meta=False)
        n[por or "revisar"] = n.get(por or "revisar", 0) + 1
        w.writerow([p["id"], p["default_code"] or "", p["barcode"] or "", p["name"], t, fm, d["autor"], d["sello"], d["meta_titulo"], ol.get(p["barcode"] or "", ""), g, por, hashlib.sha1((t + "|" + (fm or "")).encode()).hexdigest()[:12]])
print("CONTROL", len(ps), "isbn", len(lista), "ol", len(ol), n)
