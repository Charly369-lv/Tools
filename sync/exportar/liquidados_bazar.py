"""Solo lectura: productos con la etiqueta «Liquidado (sistema anterior)». Dice si hoy están en una categoría de bazar
y, para los que no y tienen existencia, la primera y última fecha de entrada (recepciones de proveedor)."""
import collections, csv, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sync_odoo import Odoo  # noqa: E402

o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
o.connect()
tpl = o.search_read_all("product.template", [["product_tag_ids.name", "=", "Liquidado (sistema anterior)"], ["active", "in", [True, False]]],
                        ["name", "barcode", "default_code", "categ_id", "qty_available", "list_price", "brand_id", "active", "create_date"])
pct = re.compile(r"BAZAR", re.I)
resumen = collections.Counter()
sin = []
for p in tpl:
    cat = (p["categ_id"] or [0, ""])[1]
    if pct.search(cat):
        resumen[cat.split("/")[-1].strip()] += 1
    else:
        resumen["(no está en bazar)"] += 1
        if (p["qty_available"] or 0) > 0:
            sin.append(p)
print("RESUMEN", len(tpl))
for k, v in resumen.most_common():
    print(f"  {v:6,}  {k}")
print("Sin bazar con existencia:", len(sin))
ids = [p["id"] for p in sin]
var = o.search_read_all("product.product", [["product_tmpl_id", "in", ids], ["active", "in", [True, False]]], ["product_tmpl_id"])
v2t = {v["id"]: v["product_tmpl_id"][0] for v in var}
fechas = collections.defaultdict(list)
vids = list(v2t)
for i in range(0, len(vids), 2000):
    mv = o.search_read_all("stock.move", [["product_id", "in", vids[i:i + 2000]], ["state", "=", "done"],
                                          ["location_id.usage", "=", "supplier"]], ["product_id", "date", "product_uom_qty"])
    for m in mv:
        fechas[v2t[m["product_id"][0]]].append((m["date"][:10], m["product_uom_qty"]))
os.makedirs("salida", exist_ok=True)
with open("salida/liquidados_sin_bazar.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Código", "Ref.", "Producto", "Sello", "Categoría", "Existencia", "PVP", "Primera entrada", "Última entrada",
                "Unidades recibidas", "Creado en el sistema"])
    for p in sorted(sin, key=lambda p: (max([d for d, _ in fechas[p["id"]]] or [""]), p["name"])):
        fs = fechas[p["id"]]
        w.writerow([p["barcode"] or "", p["default_code"] or "", p["name"], (p["brand_id"] or [0, ""])[1], (p["categ_id"] or [0, ""])[1],
                    p["qty_available"], p["list_price"], min([d for d, _ in fs], default=""), max([d for d, _ in fs], default=""),
                    sum(q for _, q in fs), (p["create_date"] or "")[:10]])
print("listo")
