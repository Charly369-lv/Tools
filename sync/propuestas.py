"""Datos para proponer títulos nuevos al mayoreo (site/mayoreo/propuestas.enc, clave CLAVE_EXISTENCIAS).

Solo lectura. Para cada libro con existencia en las bodegas que surten mayoreo publica: datos del título, existencia,
en cuántas tiendas propias está o se vendió, en cuántas se vendió, unidades de 13 y 26 semanas y días desde que llegó.
Así la página distingue un título con poca visibilidad (estuvo en pocas tiendas y ahí se vendió) de uno parado.
No entran bazar, infantil ni erótica. También publica los datos de los títulos que ya están en el mayoreo
(por PLU), para comparar autor, serie, tema y ediciones.
Uso: python sync/propuestas.py --out site
"""
import argparse
import collections
import datetime as dt
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bazar  # noqa: E402
from sync_odoo import Odoo, as_text, clean, fields_get_es  # noqa: E402
from existencias import cifrar  # noqa: E402

GT = dt.timedelta(hours=-6)
ESTADOS = ["paid", "done", "invoiced"]
BODEGAS = ("BOD", "WALLM")          # de aquí se surte el mayoreo
MIN_BODEGA = 6                      # menos que esto no alcanza ni para probar
FUERA = re.compile(r"BAZAR|INFANTIL|EROTIC|PAQUETES ESPECIALES|AUDIOLIBRO|REVISAR|SEXUALIDAD")


def descifrar(sobre, clave):
    import base64
    import hashlib
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    b = base64.b64decode
    k = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), b(sobre["s"]), int(sobre["it"]), 32)
    return AESGCM(k).decrypt(b(sobre["iv"]), b(sobre["d"]), None)


def ventas(o, desde, hasta, cajas, etq_bazar):
    """{producto: {tienda: unidades}} de las cajas de tienda, sumado en el sistema."""
    dom = [["date", ">=", desde], ["date", "<", hasta], ["state", "in", ESTADOS], ["config_id", "in", sorted(cajas)],
           ["product_categ_id.complete_name", "ilike", "LIBRO"], ["product_categ_id.complete_name", "not ilike", "LIBRERIA"],
           ["product_categ_id.complete_name", "not ilike", "BAZAR"],
           bazar.fuera("product_tmpl_id.product_tag_ids", etq_bazar)]
    out = collections.defaultdict(collections.Counter)
    for r in o.call("report.pos.order", "read_group", [], {"domain": dom, "fields": ["product_qty:sum"],
                                                           "groupby": ["product_id", "config_id"], "lazy": False}):
        if r.get("product_id") and r.get("config_id"):
            out[r["product_id"][0]][cajas[r["config_id"][0]]] += r.get("product_qty") or 0
    print(f"  ventas {desde[:10]} a {hasta[:10]}: {len(out):,} libros", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY", "CLAVE_EXISTENCIAS")}
    if not all(env.values()):
        raise SystemExit("Faltan los secretos de conexión o CLAVE_EXISTENCIAS.")
    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    tiendas = set(cfg["resurtido"]["tiendas"])
    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()

    # Cajas de cada tienda propia (las de mayoreo y ferias no cuentan)
    alm = {w["id"]: w["code"] for w in o.call("stock.warehouse", "search_read", [[]], {"fields": ["code"]})}
    tipos = {t["id"]: alm.get((t.get("warehouse_id") or [0])[0]) for t in
             o.call("stock.picking.type", "search_read", [[]], {"fields": ["warehouse_id"], "context": {"active_test": False}})}
    cajas = {c["id"]: tipos.get((c.get("picking_type_id") or [0])[0]) for c in
             o.call("pos.config", "search_read", [[]], {"fields": ["picking_type_id"], "context": {"active_test": False}})}
    cajas = {k: v for k, v in cajas.items() if v in tiendas}
    print(f"Cajas de tienda: {len(cajas)} en {len(set(cajas.values()))} tiendas")
    if len(set(cajas.values())) < len(tiendas) - 2:
        raise SystemExit("Faltan cajas de varias tiendas: no se publica.")

    # Existencia y fecha de llegada
    ex, llego = collections.defaultdict(collections.Counter), {}
    for q in o.search_read_all("stock.quant", [["location_id.usage", "=", "internal"], ["quantity", ">", 0],
                                               ["product_id.categ_id.complete_name", "ilike", "LIBRO"]],
                               ["product_id", "location_id", "quantity", "reserved_quantity", "in_date"]):
        if not q.get("product_id"):
            continue
        p, u = q["product_id"][0], as_text(q["location_id"]).split("/")[0].strip()
        if u in tiendas or u in BODEGAS:
            ex[p][u] += max(0, float(q.get("quantity") or 0) - float(q.get("reserved_quantity") or 0))
            d = str(q.get("in_date") or "")[:10]
            if d and (p not in llego or d < llego[p]):
                llego[p] = d

    ahora = dt.datetime.utcnow()
    f = lambda d: (ahora - dt.timedelta(days=d)).strftime("%Y-%m-%d %H:%M:%S")
    etq_bazar = bazar.leer_etiquetas(o)
    v1, v2 = ventas(o, f(91), f(0), cajas, etq_bazar), ventas(o, f(182), f(91), cajas, etq_bazar)

    # Títulos que ya están en el mayoreo, por PLU
    plus = set()
    ruta = os.path.join(a.out, "mayoreo", "ritmo.enc")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            r = json.loads(gzip.decompress(descifrar(json.load(fh), env["CLAVE_EXISTENCIAS"])))
        k = r["c"].index("plu")
        plus = {str(x[k]).strip() for x in r["f"] if x[k]}
    ruta = os.path.join(a.out, "mayoreo", "articulos.enc")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            plus |= {str(x[0]).strip() for x in json.loads(gzip.decompress(descifrar(json.load(fh), env["CLAVE_EXISTENCIAS"])))["i"].values() if x[0]}
    ya = {p["id"] for p in o.call("product.product", "search_read", [[["default_code", "in", sorted(plus)]]],
                                  {"fields": ["id"], "context": {"active_test": False}})} if plus else set()

    cand = {p for p, c in ex.items() if sum(c[b] for b in BODEGAS) >= MIN_BODEGA}
    ids = sorted(cand | ya)
    pf = fields_get_es(o, "product.product", ["string", "type"])
    campos = ["barcode", "default_code", "name", "categ_id", "lst_price", "active"] + [
        x for x in ("x_titulo", "x_formato", "x_studio_variedad", "brand_id", "x_studio_estilo", "x_serie", "x_tomo", "x_edad", bazar.CAMPO) if x in pf]
    P, Y = {}, {}
    for i in range(0, len(ids), 2000):
        for p in o.call("product.product", "read", [ids[i:i + 2000]], {"fields": campos, "context": {"active_test": False, "lang": "es_GT"}}):
            cat = as_text(p.get("categ_id")).upper()
            t = lambda x: clean(as_text(p.get(x)) if p.get(x) else "")
            sub = re.sub(r"^\d+\s*", "", cat.split("/")[-1].strip())
            tema = t("x_studio_estilo").upper() or sub
            titulo = t("x_titulo") or re.sub(r"\s+—\s+.*$|\s+\[[^\]]*\]\s*$", "", clean(p.get("name") or ""))
            plu, barra = clean(p.get("default_code") or ""), re.sub(r"\D", "", str(p.get("barcode") or ""))
            base = [plu, titulo, t("x_studio_variedad"), t("brand_id"), tema, t("x_serie").upper(), t("x_tomo")]
            pid = p["id"]
            if pid in ya and plu:
                Y[plu] = base[1:] + [round(float(p.get("lst_price") or 0), 2)]
            if pid not in cand or not barra or not p.get("active") or "LIBRO" not in cat or "LIBRERIA" in cat or bazar.pct(p, etq_bazar) or FUERA.search(cat) or FUERA.search(tema):
                continue
            c, a13, b13 = ex[pid], v1.get(pid, {}), v2.get(pid, {})
            vend = {u for u in tiendas if a13.get(u, 0) + b13.get(u, 0) > 0}
            esta = vend | {u for u in tiendas if c[u] > 0}
            dias = (ahora.date() - dt.date.fromisoformat(llego[pid])).days if pid in llego else None
            P[barra] = base + [round(float(p.get("lst_price") or 0), 2), int(c["BOD"]), int(c["WALLM"]), int(sum(c[u] for u in tiendas)),
                               len(esta), len(vend), max(0, round(sum(a13.values()))), max(0, round(sum(a13.values()) + sum(b13.values()))),
                               dias, t("x_edad")]
    print(f"Propuestas: {len(P):,} libros candidatos y {len(Y):,} que ya están en el mayoreo")
    if len(P) < 300:
        raise SystemExit("Muy pocos candidatos: no se publica.")
    datos = {"v": 1, "gen": (ahora + GT).strftime("%Y-%m-%d %H:%M"), "nt": len(tiendas),
             "c": ["plu", "titulo", "autor", "sello", "tema", "serie", "tomo", "pvp", "bod", "may", "entiendas", "tiendas", "vendieron", "v13", "v26", "dias", "edad"],
             "p": P, "y": Y}
    crudo = gzip.compress(json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    os.makedirs(os.path.join(a.out, "mayoreo"), exist_ok=True)
    with open(os.path.join(a.out, "mayoreo", "propuestas.enc"), "w", encoding="utf-8") as fh:
        json.dump(cifrar(crudo, env["CLAVE_EXISTENCIAS"]), fh, separators=(",", ":"))
    # Copia sellada para revisar el cálculo, solo si se pide (se abre únicamente con la llave privada)
    llave = os.environ.get("LLAVE_REVISION", "")
    if llave:
        import base64
        import struct
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        k, iv = os.urandom(32), os.urandom(12)
        ek = serialization.load_pem_public_key(llave.encode()).encrypt(k, padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None))
        s = base64.b64encode(struct.pack(">H", len(ek)) + ek + iv + AESGCM(k).encrypt(iv, crudo, None)).decode()
        for i in range(0, len(s), 3000):
            print("DX:" + s[i:i + 3000])


if __name__ == "__main__":
    main()
