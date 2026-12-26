"""Descuentos en caja: cuánto se descuenta, en qué tienda, quién lo da y con qué motivo.

Solo LEE Odoo. Toma las líneas de venta de los últimos días con descuento (campo "discount" del punto de venta) y el
motivo que escribe el cajero (campo "Motivo del descuento" del módulo de descuentos). El motivo es texto libre, así
que aquí se agrupa (distintas formas de escribir un mismo banco). El valor se mide a PVP: precio unitario de la línea × cantidad.

Publica cifrado (clave CLAVE_EXISTENCIAS) en site/descuentos/datos.enc para el app Descuentos (Gerencia).
En el registro de GitHub solo salen conteos (el repo es público).

Uso: python sync/descuentos.py --out site [--dias 90]
"""
import argparse
import collections
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bazar  # noqa: E402
from sync_odoo import Odoo, as_text  # noqa: E402
from existencias import cifrar  # noqa: E402
from tiendas import nombre  # noqa: E402

UTC = dt.timezone.utc
GT = dt.timezone(dt.timedelta(hours=-6))

# Grupos de motivo: (grupo, expresión sobre el texto sin acentos y en minúsculas). El primero que coincide gana.
GRUPOS = [
    ("Club de lectores", r"lect|lector|club de lec|lib de lectura"),
    ("Colaborador / empleado", r"colabor|emplead|trabajador|laboral|administraci|personal|prc\b"),
    ("Mayoreo", r"mayor"),
    ("Cambio de mercadería", r"cambio|devol|reemb"),
    ("Producto dañado", r"dan[oa]|desperfect|defect|golpe|roto|manch"),
    ("Bazar / liquidación", r"bazar|liquida|outlet|remate"),
    ("Promo incienso 6x5", r"\d\s*\*\s*\d|hexa|\bhex\b|\bhem\b|\bsq\b"),
    ("BAC Credomatic", r"\bba?c\b|\bbqc\b|credo|\bbac\d|\d\s*bac"),
    ("Bantrab", r"ba[nm]t?ra?b|bantra|\bbant\b|bntrab|banrrab"),
    ("Banco GTC", r"g ?[&y5]? ?t\b|\bgy\b|\bgyt|g y t|b&t|continental"),
    ("Promerica", r"pro?e?m?e?ri|prome|peome|proem|\bpro \d"),
    ("BAM", r"\bbam\b"),
    ("Banco Industrial / Club BI", r"\bb[iu]\b|bi\d|\d\s*club|c[lo]?u?b+[\s.,/]*[bh]?[iuo]?\b|club|c,ubi|ckubi|clu|\blubi|cub bi|clbbi|coubi|clhbi|puntos? ?bi|pts bi"),
    ("Promoción", r"promo|prom\b|prommo|pomo|black|noviembre|nov\b|finde|dogviembre|des\. en todo|multicolor|\bpro\b|descuento"),
    ("Cortesía / autorizado", r"cortes|autoriz|regalo|obsequ|donaci|marketing|certificado|causa|vecino|santuario|cupon|cupón|telus"),
]


def sin_acentos(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def grupo(texto, bazar):
    t = sin_acentos((texto or "").strip().lower())
    if not t:
        return "Bazar (sin motivo)" if bazar else "Sin motivo"
    for g, rx in GRUPOS:
        if re.search(rx, t):
            return g
    return "Otro"


def m2o(v):
    return (v[0], as_text(v)) if isinstance(v, (list, tuple)) and v else (None, "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--dias", type=int, default=90)
    a = ap.parse_args()
    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY", "CLAVE_EXISTENCIAS")}
    if not all(env.values()):
        raise SystemExit("Faltan los secretos de conexión o CLAVE_EXISTENCIAS.")
    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()
    desde = (dt.datetime.now(UTC) - dt.timedelta(days=a.dias)).strftime("%Y-%m-%d %H:%M:%S")

    # Tienda de cada caja: la bodega de donde sale su mercadería (MIRAF/Stock → MIRAF)
    cajas = o.call("pos.config", "search_read", [[]], {"fields": ["name", "picking_type_id"], "context": {"active_test": False}})
    tipos = {t["id"]: t for t in o.call("stock.picking.type", "read", [[c["picking_type_id"][0] for c in cajas if c.get("picking_type_id")]],
                                         {"fields": ["default_location_src_id"]})}
    tienda_de = {}
    for c in cajas:
        t = tipos.get((c.get("picking_type_id") or [None])[0])
        cod = as_text(t and t.get("default_location_src_id")).split("/")[0].strip().upper() if t else ""
        tienda_de[c["id"]] = cod or (c["name"] or "?")

    of = o.call("pos.order", "fields_get", [], {"attributes": ["type"]})
    lf = o.call("pos.order.line", "fields_get", [], {"attributes": ["type"]})
    f_emp = "employee_id" if "employee_id" in of else None
    f_mot_o = "custom_discount_reason" if "custom_discount_reason" in of else None
    f_mot_l = "custom_discount_reason" if "custom_discount_reason" in lf else None

    # Ventas totales por tienda y día (para el % de la venta que se va en descuentos)
    pedidos = o.search_read_all("pos.order", [["date_order", ">=", desde], ["state", "not in", ["cancel", "draft"]]],
                                ["config_id", "date_order", "user_id", "amount_total"] + [f for f in (f_emp, f_mot_o) if f])
    info = {}
    venta = collections.defaultdict(float)
    for p in pedidos:
        cid, _ = m2o(p["config_id"])
        tienda = tienda_de.get(cid, "?")
        dia = dt.datetime.strptime(p["date_order"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).astimezone(GT).strftime("%Y-%m-%d")
        quien = (m2o(p.get(f_emp))[1] if f_emp else "") or m2o(p["user_id"])[1] or "—"
        info[p["id"]] = (tienda, dia, quien, (p.get(f_mot_o) or "") if f_mot_o else "")
        venta[(tienda, dia)] += float(p.get("amount_total") or 0)

    campos = ["order_id", "product_id", "qty", "price_unit", "discount"] + ([f_mot_l] if f_mot_l else [])
    lineas = o.search_read_all("pos.order.line", [["order_id.date_order", ">=", desde], ["discount", ">", 0]], campos)

    # Categoría de cada producto con descuento (para saber si es bazar)
    pids = sorted({l["product_id"][0] for l in lineas if l.get("product_id")})
    cat = {}   # producto → ¿está en bazar?
    etq_bazar = bazar.leer_etiquetas(o)
    for i in range(0, len(pids), 2000):
        for p in o.call("product.product", "read", [pids[i:i + 2000], ["categ_id", bazar.CAMPO]]):
            cat[p["id"]] = bool(bazar.pct(p, etq_bazar))

    cubo = collections.defaultdict(lambda: [0, 0.0, 0.0])   # (tienda, día, quién, grupo, %) → [líneas, unidades, Q descontado a PVP]
    textos = collections.Counter()
    regalos = []
    for l in lineas:
        oid, _ = m2o(l["order_id"])
        if oid not in info:
            continue
        tienda, dia, quien, mot_o = info[oid]
        pid, pnom = m2o(l["product_id"])
        en_bazar = cat.get(pid, False)
        mot = ((l.get(f_mot_l) if f_mot_l else "") or mot_o or "").strip()
        g = grupo(mot, en_bazar)
        pct = round(float(l["discount"] or 0), 1)
        q = float(l["qty"] or 0)
        pvp = float(l["price_unit"] or 0)
        q_desc = q * pvp * pct / 100
        c = cubo[(tienda, dia, quien, g, pct)]
        c[0] += 1
        c[1] += q
        c[2] += q_desc
        if g == "Otro" and mot:
            textos[mot[:60]] += 1
        if pct >= 100 and q > 0:
            regalos.append([dia, tienda, quien, pnom, q, round(pvp, 2), mot[:80]])

    filas = [[t, d, w, g, p, n, round(u, 2), round(v, 2)] for (t, d, w, g, p), (n, u, v) in cubo.items()]
    datos = {
        "v": time.strftime("%Y-%m-%d %H:%M", time.gmtime()), "dias": a.dias,
        "nombres": {t: nombre(t) for t in {k[0] for k in cubo} | {k[0] for k in venta}},
        "cols": ["tienda", "dia", "quien", "grupo", "pct", "lineas", "unidades", "descontado"],
        "filas": filas,
        "venta": [[t, d, round(v, 2)] for (t, d), v in venta.items()],
        "otros": textos.most_common(200),
        "regalos": sorted(regalos, reverse=True)[:3000],
    }
    sobre = cifrar(gzip.compress(json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9), env["CLAVE_EXISTENCIAS"])
    sobre["v"] = datos["v"]
    os.makedirs(os.path.join(a.out, "descuentos"), exist_ok=True)
    with open(os.path.join(a.out, "descuentos", "datos.enc"), "w", encoding="utf-8") as fh:
        json.dump(sobre, fh, separators=(",", ":"))
    print(f"Descuentos: {len(lineas):,} líneas con descuento en {a.dias} días; {len(filas):,} filas resumidas; {len(regalos):,} al 100 %.")


if __name__ == "__main__":
    main()
