"""Solo lectura: título publicado de cada libro pendiente, buscado por ISBN en catálogos abiertos."""
import concurrent.futures as cf, csv, html, json, os, re, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402
o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "=", False], ["qty_available", ">", 0]]])
ps = o.call("product.template", "read", [ids], {"fields": ["barcode", "x_studio_isbn"]})
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36", "Accept-Language": "es-MX,es;q=0.9"}
def get(u, t=20):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return getattr(e, "code", 0), ""
isbn = lambda b: b if re.fullmatch(r"97[89]\d{10}", b or "") else ""
lista = sorted({isbn(p["barcode"]) or isbn(p.get("x_studio_isbn")) for p in ps} - {""})
res = {i: {} for i in lista}
for k in range(0, len(lista), 50):
    st, t = get("https://openlibrary.org/api/books?format=json&jscmd=data&bibkeys=" + ",".join("ISBN:" + i for i in lista[k:k + 50]), 40)
    try:
        for kk, v in json.loads(t or "{}").items():
            res[kk[5:]]["ol"] = (v.get("title") or "") + ((": " + v["subtitle"]) if v.get("subtitle") else "")
            res[kk[5:]]["ol_ed"] = "; ".join(x.get("name", "") for x in v.get("publishers", []))
    except Exception:  # noqa: BLE001
        pass
    time.sleep(1)
cod = {"gb": {}, "bl": {}}
def gb(i):
    st, t = get("https://www.googleapis.com/books/v1/volumes?q=isbn:" + i + "&fields=items(volumeInfo(title,subtitle,publisher))&maxResults=1")
    cod["gb"][st] = cod["gb"].get(st, 0) + 1
    try:
        v = json.loads(t)["items"][0]["volumeInfo"]
        res[i]["gb"] = v.get("title", "") + ((": " + v["subtitle"]) if v.get("subtitle") else ""); res[i]["gb_ed"] = v.get("publisher", "")
    except Exception:  # noqa: BLE001
        pass
def bl(i):
    st, t = get("https://www.buscalibre.com.mx/libros/search?q=" + i)
    cod["bl"][st] = cod["bl"].get(st, 0) + 1
    m = re.search(r"<title>(.*?)</title>", t, re.S)
    if m:
        res[i]["bl"] = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:300]
    m = re.search(r'"bookFormat"\s*:\s*"([^"]+)"', t)
    if m:
        res[i]["bl_fmt"] = m.group(1)
with cf.ThreadPoolExecutor(3) as ex:
    list(ex.map(gb, lista))
with cf.ThreadPoolExecutor(4) as ex:
    list(ex.map(bl, lista))
os.makedirs("salida", exist_ok=True)
with open("salida/isbn_fuentes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["isbn", "ol", "ol_ed", "gb", "gb_ed", "bl", "bl_fmt"])
    for i in lista:
        r = res[i]; w.writerow([i] + [r.get(k, "") for k in ("ol", "ol_ed", "gb", "gb_ed", "bl", "bl_fmt")])
print("CONTROL isbn:", len(lista), "| ol:", sum(1 for r in res.values() if r.get("ol")), "| gb:", sum(1 for r in res.values() if r.get("gb")),
      "| bl:", sum(1 for r in res.values() if r.get("bl")), "| codigos:", cod)
