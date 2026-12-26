"""Preventas: historial de ventas de libros para recomendar qué pedir de una preventa de editorial.

Solo LEE Odoo. Junta, por libro (plantilla de producto), las unidades vendidas en punto de venta en los
últimos 3, 12 y 24 meses (sin bazar ni devoluciones), la existencia actual, el autor, la editorial y el tema
(subcategoría del sistema). También incluye los libros con existencia aunque no se hayan vendido, para reconocer
por ISBN lo que ya tenemos.

Publica cifrado (clave CLAVE_EXISTENCIAS) en site/preventa/ventas.enc para el app Preventas (Gerencia).
La página hace el cruce con el Excel de la preventa en el navegador.

Uso: python sync/preventa.py --out site
"""
import argparse
import datetime as dt
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bazar  # noqa: E402
from sync_odoo import Odoo, as_text, norm  # noqa: E402
from existencias import cifrar  # noqa: E402

UTC = dt.timezone.utc
ESTADOS = ["paid", "done", "invoiced"]


def ventas(o, desde, etq_bazar):
    """Unidades vendidas por plantilla desde una fecha (punto de venta, libros sin bazar)."""
    dom = [["date", ">=", desde], ["state", "in", ESTADOS],
           ["product_categ_id.complete_name", "ilike", "LIBRO"],
           ["product_categ_id.complete_name", "not ilike", "LIBRERIA"],
           ["product_categ_id.complete_name", "not ilike", "BAZAR"],
           bazar.fuera("product_tmpl_id.product_tag_ids", etq_bazar)]
    g = o.call("report.pos.order", "read_group", [], {
        "domain": dom, "fields": ["product_qty:sum"], "groupby": ["product_tmpl_id"], "lazy": False})
    out = {}
    for r in g:
        t = r.get("product_tmpl_id")
        if t:
            out[t[0]] = out.get(t[0], 0) + (r.get("product_qty") or 0)
    print(f"  ventas desde {desde}: {len(out):,} libros", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY", "CLAVE_EXISTENCIAS")}
    if not all(env.values()):
        raise SystemExit("Faltan los secretos de conexión o CLAVE_EXISTENCIAS.")
    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()

    hoy = dt.datetime.now(UTC)
    f = lambda d: (hoy - dt.timedelta(days=d)).strftime("%Y-%m-%d")
    etq_bazar = bazar.leer_etiquetas(o)
    v24, v12, v3 = (ventas(o, f(d), etq_bazar) for d in (730, 365, 91))

    # Libros con existencia aunque no se hayan vendido (para reconocerlos por ISBN)
    con_exist = o.call("product.template", "search", [[["categ_id.complete_name", "ilike", "LIBRO"],
                                                       ["categ_id.complete_name", "not ilike", "LIBRERIA"],
                                                       ["categ_id.complete_name", "not ilike", "BAZAR"],
                                                       bazar.fuera(bazar.CAMPO, etq_bazar),
                                                       ["qty_available", ">", 0]]])
    ids = sorted(set(v24) | set(con_exist))
    print(f"  libros a leer: {len(ids):,}", flush=True)

    campos = o.call("product.template", "fields_get", [], {"attributes": ["string", "type"]})
    f_autor = [k for k, v in campos.items() if norm(v.get("string")) == "AUTOR" and v.get("type") == "char"]
    f_edit = [k for k, v in campos.items() if norm(v.get("string")) == "EDITORIAL" and v.get("type") == "char"]
    leer = ["name", "barcode", "categ_id", "qty_available"] + (["brand_id"] if "brand_id" in campos else []) + f_autor + f_edit

    autores, editoriales, temas = {}, {}, {}
    idx = lambda d, s: d.setdefault(s, len(d))
    P = []
    for i in range(0, len(ids), 2000):
        for r in o.call("product.template", "read", [ids[i:i + 2000]], {"fields": leer, "context": {"active_test": False}}):
            autor = next((as_text(r.get(k)) for k in f_autor if as_text(r.get(k))), "")
            edit = as_text(r.get("brand_id")) or next((as_text(r.get(k)) for k in f_edit if as_text(r.get(k))), "")
            tema = as_text(r.get("categ_id")).split("/")[-1].strip()
            t = r["id"]
            P.append([as_text(r.get("barcode")), as_text(r.get("name")), idx(autores, norm(autor)), idx(editoriales, norm(edit)),
                      idx(temas, tema), round(v24.get(t, 0)), round(v12.get(t, 0)), round(v3.get(t, 0)),
                      max(0, round(r.get("qty_available") or 0))])
        print(f"  leídos {min(i + 2000, len(ids)):,}", flush=True)

    inv = lambda d: [k for k, _ in sorted(d.items(), key=lambda x: x[1])]
    version = hoy.strftime("%Y-%m-%d %H:%M")
    datos = json.dumps({"v": version, "a": inv(autores), "e": inv(editoriales), "t": inv(temas),
                        "c": ["isbn", "nombre", "autor", "editorial", "tema", "v24", "v12", "v3", "existencia"], "p": P},
                       ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sobre = cifrar(gzip.compress(datos, 9), env["CLAVE_EXISTENCIAS"])
    os.makedirs(os.path.join(a.out, "preventa"), exist_ok=True)
    with open(os.path.join(a.out, "preventa", "ventas.enc"), "w") as fh:
        json.dump(sobre, fh, separators=(",", ":"))
    print(f"Preventas: {len(P):,} libros, {len(autores):,} autores ({len(datos) / 1e6:.1f} MB sin comprimir)")


if __name__ == "__main__":
    main()
