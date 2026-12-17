#!/usr/bin/env python3
"""
Ranking mensual de ventas del Bazar de Descuentos por tienda.

Fuente: líneas de venta del punto de venta del sistema (lo que realmente se cobró).
  - Tienda: la ubicación de la caja (configuración del punto de venta → tipo de operación →
    ubicación de origen, ej. MIRAF/Stock → MIRAF).
  - Solo las tiendas físicas de config.json ("ranking_tiendas", o si no existe, la lista de "resurtido.tiendas").
  - Venta de bazar (24/11/2026): el producto está HOY en una categoría de bazar ("BAZAR 40%"…) y se cobró con
    descuento real (20% o más). Así no cuentan los descuentos sueltos a productos normales ni las ventas de ese
    libro a precio completo antes de entrar al bazar. El % es el de su categoría.

El ranking ordena las tiendas por UNIDADES de bazar vendidas en el mes (no por dinero): su objetivo es motivar
a las tiendas a vender más libros de bazar. El correo de cada tienda muestra solo unidades y cuánto le falta
para alcanzar a la de arriba; ingreso y % de liquidación van solo para gerencia y en el Excel.

Métricas por tienda (mes cerrado anterior):
  - Unidades e ingreso del bazar (con IVA, como en el ticket).
  - % de liquidación = unidades vendidas / (unidades vendidas + existencia actual de bazar).
  - Comparación con el mes anterior y acumulado del año.
Las tiendas sin ventas de bazar en el mes salen aparte ("aún sin ventas de bazar").

Uso:
  python sync/ranking_bazar.py --vista-previa carpeta/
"""
import argparse
import collections
import datetime as dt
import os
import re
import subprocess
import sys
from html import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tiendas import nombre  # noqa: E402
from sync_odoo import Odoo, as_text, clean, find_field, fields_get_es  # noqa: E402

LOGO_URL = os.environ.get("LOGO_URL", "https://charly369-lv.github.io/Tools/checador/logo.png")
BAZAR = re.compile(r"BAZAR\D{0,3}(\d{1,2})\s*%", re.I)
UTC = dt.timezone.utc
GT = dt.timezone(dt.timedelta(hours=-6))
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
UMBRAL = 0.20   # descuento mínimo cobrado para contar como venta de bazar (el producto además debe estar en una categoría de bazar)
S = "Arial, Helvetica, sans-serif"


def q(x):
    return f"Q{x:,.0f}"


def sucursal(loc):
    return as_text(loc).split("/")[0].strip()


def utc_str(d):
    return d.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def mes_ini(y, m):
    return dt.datetime(y, m, 1, tzinfo=GT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vista-previa", default="vista-previa-ranking")
    ap.add_argument("--mes", help="AAAA-MM a reportar (por omisión, el mes anterior)")
    a = ap.parse_args()

    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")}
    if not all(env.values()):
        raise SystemExit("Faltan los secretos de conexión.")
    import json
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"), encoding="utf-8"))
    FISICAS = [str(t).upper() for t in (cfg.get("ranking_tiendas") or (cfg.get("resurtido") or {}).get("tiendas") or [])]
    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()

    ahora = dt.datetime.now(GT)
    if a.mes:
        y, m = map(int, a.mes.split("-"))
    else:
        y, m = (ahora.year, ahora.month - 1) if ahora.month > 1 else (ahora.year - 1, 12)
    ini, fin = mes_ini(y, m), (mes_ini(y + (m == 12), 1 if m == 12 else m + 1))
    ini_ant = mes_ini(y - (m == 1), 12 if m == 1 else m - 1)
    ini_ano = mes_ini(y, 1)
    desde = min(ini_ant, ini_ano)
    nombre_mes = f"{MESES[m - 1]} {y}"
    print(f"Mes reportado: {nombre_mes} · ventas desde {desde.date()}")

    # Caja → tienda
    configs = o.search_read_all("pos.config", [], ["name", "picking_type_id"])
    tipos = {t["id"]: t for t in o.search_read_all("stock.picking.type", [["id", "in", [c["picking_type_id"][0] for c in configs if c.get("picking_type_id")]]],
                                                     ["default_location_src_id"])} if configs else {}
    tienda_de = {}
    for c in configs:
        t = tipos.get(c["picking_type_id"][0]) if c.get("picking_type_id") else None
        tienda_de[c["id"]] = sucursal(t["default_location_src_id"]) if t and t.get("default_location_src_id") else clean(c["name"])
    print(f"  {len(configs)} cajas: " + ", ".join(sorted(set(tienda_de.values()))))

    # Pedidos del punto de venta del periodo (fecha y caja)
    pedidos = {p["id"]: p for p in o.search_read_all("pos.order", [["date_order", ">=", utc_str(desde)], ["date_order", "<", utc_str(fin)],
                                                                     ["state", "in", ["paid", "done", "invoiced"]]], ["date_order", "config_id"])}
    print(f"  {len(pedidos):,} tickets")
    lineas = []
    ids_ped = sorted(pedidos)
    for i in range(0, len(ids_ped), 3000):
        lineas += o.search_read_all("pos.order.line", [["order_id", "in", ids_ped[i:i + 3000]]], ["order_id", "product_id", "qty", "price_subtotal_incl"])
    print(f"  {len(lineas):,} líneas de venta")

    # Productos vendidos: precio normal, categoría, datos para el top
    pids = sorted({l["product_id"][0] for l in lineas if l.get("product_id")})
    pf = fields_get_es(o, "product.product", ["string", "type"])
    tt = ("char", "text", "many2one", "many2many", "selection")
    f_aut, f_edi = find_field(pf, ["Autor", "AUTOR"], tt), find_field(pf, ["Editorial"], tt)
    price_field = "lst_price" if "lst_price" in pf else "list_price"
    prods = {}
    for i in range(0, len(pids), 2000):
        for p in o.search_read_all("product.product", [["id", "in", pids[i:i + 2000]], ["active", "in", [True, False]]],
                                   ["id", "default_code", "barcode", "name", "categ_id", price_field] + f_aut[:1] + f_edi[:1]):
            prods[p["id"]] = p
    pcts = sorted({int(mt.group(1)) for p in prods.values() for mt in [BAZAR.search(as_text(p.get("categ_id")))] if mt}) or [40, 60, 75]

    # Clasificar ventas de bazar
    V = collections.defaultdict(lambda: collections.defaultdict(lambda: {"u": 0.0, "q": 0.0}))  # V[mes][tienda]
    POR_PCT = collections.defaultdict(lambda: collections.defaultdict(float))   # [tienda][pct] unidades del mes
    TOP = collections.defaultdict(collections.Counter)                          # [tienda][pid] unidades del mes
    for l in lineas:
        ped = pedidos.get(l["order_id"][0]) if l.get("order_id") else None
        p = prods.get(l["product_id"][0]) if l.get("product_id") else None
        qty = float(l.get("qty") or 0)
        if not ped or not p or qty == 0:
            continue
        mb = BAZAR.search(as_text(p.get("categ_id")))
        if not mb:   # no está en una categoría de bazar: no es venta de bazar
            continue
        normal = float(p.get(price_field) or 0)
        if normal <= 0:
            continue
        cobrado = float(l.get("price_subtotal_incl") or 0) / qty
        desc = 1 - cobrado / normal
        if desc < UMBRAL or desc > 0.99:
            continue
        f = dt.datetime.strptime(ped["date_order"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).astimezone(GT)
        clave = f"{f.year}-{f.month:02d}"
        t = tienda_de.get(ped["config_id"][0]) if ped.get("config_id") else "?"
        if FISICAS and t.upper() not in FISICAS:
            continue
        V[clave][t]["u"] += qty
        V[clave][t]["q"] += float(l.get("price_subtotal_incl") or 0)
        if ini <= f < fin:
            pct = int(mb.group(1))
            POR_PCT[t][pct] += qty
            TOP[t][p["id"]] += qty

    # Existencia actual de bazar por tienda (para el % de liquidación)
    bz_ids = [p["id"] for p in o.search_read_all("product.product", [["active", "=", True], ["categ_id.complete_name", "ilike", "BAZAR"]], ["id"])]
    EXB = collections.Counter()
    CON_EX = collections.defaultdict(set)   # tienda → productos de bazar distintos con existencia
    for i in range(0, len(bz_ids), 3000):
        for qd in o.search_read_all("stock.quant", [["product_id", "in", bz_ids[i:i + 3000]], ["location_id.usage", "=", "internal"], ["quantity", ">", 0]],
                                    ["location_id", "quantity", "product_id"]):
            EXB[sucursal(qd["location_id"])] += float(qd.get("quantity") or 0)
            CON_EX[sucursal(qd["location_id"])].add(qd["product_id"][0])

    km, ka = f"{y}-{m:02d}", f"{ini_ant.year}-{ini_ant.month:02d}"
    meses_ano = [f"{y}-{i:02d}" for i in range(1, m + 1)]
    tiendas = sorted(t for t in set(tienda_de.values()) if not FISICAS or t.upper() in FISICAS)
    faltan = [t for t in FISICAS if t not in tiendas]
    print(f"  Tiendas del ranking ({len(tiendas)}): {', '.join(tiendas)}" + (f" · sin caja en el sistema: {', '.join(faltan)}" if faltan else ""))
    en_tiendas = set().union(*[CON_EX[t] for t in tiendas]) if tiendas else set()
    en_todas = set().union(*CON_EX.values()) if CON_EX else set()
    print(f"  Productos de bazar distintos CON existencia: {len(en_tiendas):,} en las {len(tiendas)} tiendas · {len(en_todas):,} en todas las ubicaciones (incluye bodegas)")
    print(f"  Productos en categorías de bazar (con y sin existencia): {len(bz_ids):,} · piezas de bazar en las tiendas: {sum(EXB.get(t, 0) for t in tiendas):,.0f}")

    def fila(t):
        u, ing = V[km][t]["u"], V[km][t]["q"]
        ex = EXB.get(t, 0)
        liq = u / (u + ex) if (u + ex) > 0 else 0
        return dict(tienda=t, u=int(round(u)), q=ing, ex=int(round(ex)), liq=liq,
                    u_ant=int(round(V[ka][t]["u"])), q_ant=V[ka][t]["q"],
                    u_ano=int(round(sum(V[k][t]["u"] for k in meses_ano))), q_ano=sum(V[k][t]["q"] for k in meses_ano))

    filas = [fila(t) for t in tiendas]
    # Gana la tienda que más libros de bazar vende (unidades, no dinero): el ranking es para motivar a vender bazar
    activas = sorted([f for f in filas if f["u"] > 0], key=lambda f: (-f["u"], -f["liq"]))
    sin = sorted([f for f in filas if f["u"] <= 0], key=lambda f: f["tienda"])
    # posición del mes anterior (para ▲▼)
    prev = sorted([t for t in tiendas if V[ka][t]["u"] > 0], key=lambda t: -V[ka][t]["u"])
    pos_ant = {t: i + 1 for i, t in enumerate(prev)}
    for i, f in enumerate(activas, 1):
        f["pos"] = i
        f["tend"] = (pos_ant[f["tienda"]] - i) if f["tienda"] in pos_ant else None

    def ficha(pid):
        p = prods[pid]
        ref = clean(p.get("default_code") or "")
        name = clean(p.get("name") or "")
        if ref and name.startswith(f"[{ref}]"):
            name = name[len(ref) + 2:].strip()
        edi = next((as_text(p.get(x)) for x in f_edi if as_text(p.get(x))), "")
        if edi and name.upper().startswith(edi.upper() + " "):
            name = name[len(edi) + 1:]
        return name, next((as_text(p.get(x)) for x in f_aut if as_text(p.get(x))), ""), edi, ref

    out = a.vista_previa
    os.makedirs(out, exist_ok=True)
    tot = dict(u=sum(f["u"] for f in filas), q=sum(f["q"] for f in filas), u_ant=sum(f["u_ant"] for f in filas), q_ano=sum(f["q_ano"] for f in filas))
    with open(os.path.join(out, "gerencia.html"), "w", encoding="utf-8") as fh:
        fh.write(correo_gerencia(nombre_mes, activas, sin, tot, V, meses_ano, tiendas, POR_PCT, pcts))
    for f in activas + sin:
        top = [(ficha(pid), int(round(n))) for pid, n in TOP[f["tienda"]].most_common(10)]
        fn = re.sub(r"[^A-Za-z0-9]", "_", f["tienda"])
        with open(os.path.join(out, f"tienda_{fn}.html"), "w", encoding="utf-8") as fh:
            fh.write(correo_tienda(nombre_mes, f, activas, sin, len(tiendas), POR_PCT[f["tienda"]], pcts, top))
    excel(os.path.join(out, f"Ranking_bazar_{km}.xlsx"), nombre_mes, activas, sin, V, meses_ano, tiendas, POR_PCT, pcts, TOP, ficha)
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(indice(nombre_mes, activas, sin, km))
    print(f"\nListo: {len(activas)} tiendas con ventas de bazar, {len(sin)} sin ventas. Total {tot['u']:,} unidades, {q(tot['q'])}.")
    for f in activas:
        print(f"  #{f['pos']} {f['tienda']}: {f['u']:,} u. · {f['liq']:.0%} liquidación · {q(f['q'])}")


def tend(t):
    """Cambio de posición contra el mes anterior: dato, no adorno."""
    if t is None:
        return '<span style="color:#112369">nueva</span>'
    if t > 0:
        return f'<span style="color:#157a3d">▲{t}</span>'
    if t < 0:
        return f'<span style="color:#c42318">▼{-t}</span>'
    return '<span style="color:#5b6386">igual</span>'


def var(a, b):
    if not b:
        return ""
    d = (a - b) / b
    color = "#157a3d" if d >= 0 else "#c42318"
    return f'<span style="color:{color};font-size:12px">{"▲" if d >= 0 else "▼"}{abs(d):.0%}</span>'


TITULO = "'Bodoni Moda', Georgia, 'Times New Roman', serif"   # Bodoni de la marca; Georgia si el correo no la carga


def marco(titulo, sub, cuerpo, como):
    return f'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(titulo)}</title>
<link href="https://fonts.googleapis.com/css2?family=Bodoni+Moda:opsz,wght@6..96,700&display=swap" rel="stylesheet"></head>
<body style="margin:0;background:#f3f4f9"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f9"><tr><td align="center" style="padding:16px 8px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#fff;border-radius:10px;overflow:hidden">
<tr><td style="background:#0b1748;padding:22px 24px"><img src="{LOGO_URL}" width="200" alt="De Museo" style="display:block;width:200px;height:auto;border:0">
<div style="font:bold 26px {TITULO};color:#fff;margin-top:14px">{escape(sub[0])}</div><div style="font:14px {S};color:#c9cfe8;margin-top:4px">{escape(sub[1])}</div></td></tr>
{cuerpo}
<tr><td style="padding:16px 24px;font:12px {S};color:#5b6386;line-height:1.5"><b>Cómo se calcula.</b> {como}</td></tr>
<tr><td style="background:#f3f4f9;padding:14px 24px;font:11px {S};color:#5b6386;text-align:center">Correo automático de De Museo, de uso interno.</td></tr>
</table></td></tr></table></body></html>'''


def cifras(items):
    """Recuadros de cifras, todos en navy: vender bazar es bueno, así que nada va en rojo."""
    tds = "".join(f'<td align="center" style="background:#e9ecf6;border-radius:8px;padding:10px 4px;font:12px {S};color:#112369"><div style="font:bold 24px {S}">{v}</div>{lab}</td><td width="4"></td>'
                  for v, lab in items)
    return f'<tr><td style="padding:16px 24px 8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{tds}</tr></table></td></tr>'


def subtitulo(t):
    return f'<tr><td style="padding:18px 24px 6px;font:bold 14px {S};color:#111a3d">{t}</td></tr>'


def tabla_cadena(activas, sin, resaltar=None, con_dinero=False):
    """Ranking de las tiendas por unidades de bazar vendidas."""
    def fila(f, i):
        mia = f["tienda"] == resaltar
        bg = "#fff3d1" if mia else ("#fff" if i % 2 else "#f3f4f9")
        extra = (f'<td align="right" style="padding:8px 4px;font:13px {S};color:#111a3d">{f["liq"]:.0%}</td>'
                 f'<td align="right" style="padding:8px 10px 8px 4px;font:13px {S};color:#111a3d">{q(f["q"])}</td>') if con_dinero else ""
        return (f'<tr style="background:{bg}"><td style="padding:8px 4px 8px 10px;font:bold 16px {S};color:#112369;width:34px">{f["pos"]}</td>'
                f'<td style="padding:8px 4px;font:{"bold " if mia else ""}14px {S};color:#111a3d">{escape(nombre(f["tienda"]))}{" (tu tienda)" if mia else ""}<br><span style="font-size:12px">{tend(f["tend"])}</span></td>'
                f'<td align="right" style="padding:8px {"4" if con_dinero else "10"}px 8px 4px;font:bold 16px {S};color:#111a3d">{f["u"]:,}<br>{var(f["u"], f["u_ant"])}</td>{extra}</tr>')
    cab_extra = (f'<td align="right" style="padding:7px 4px;font:bold 12px {S};color:#fff">Liquidación</td>'
                 f'<td align="right" style="padding:7px 10px 7px 4px;font:bold 12px {S};color:#fff">Ingreso</td>') if con_dinero else ""
    filas = "".join(fila(f, i) for i, f in enumerate(activas, 1))
    filas += "".join(f'<tr style="background:{"#fff3d1" if f["tienda"] == resaltar else "#fff"}"><td style="padding:8px 4px 8px 10px;font:14px {S};color:#5b6386">–</td>'
                     f'<td colspan="{4 if con_dinero else 2}" style="padding:8px 10px 8px 4px;font:14px {S};color:#5b6386">{escape(nombre(f["tienda"]))}: aún sin ventas de bazar este mes</td></tr>' for f in sin)
    return (f'<tr><td style="padding:0 12px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">'
            f'<tr style="background:#112369"><td style="padding:7px 4px 7px 10px;font:bold 12px {S};color:#fff">#</td><td style="padding:7px 4px;font:bold 12px {S};color:#fff">Tienda</td>'
            f'<td align="right" style="padding:7px {"4" if con_dinero else "10"}px 7px 4px;font:bold 12px {S};color:#fff">Libros vendidos</td>{cab_extra}</tr>{filas}</table></td></tr>')


COMO_TIENDA = ("Gana la tienda que más libros de bazar vende en el mes: cuentan las unidades, no el dinero. "
               "Son libros que hoy están en bazar y que se cobraron con su descuento en la caja. Participan las 12 tiendas físicas.")
COMO_GERENCIA = ("El ranking ordena por libros de bazar vendidos en el mes (unidades). Cuentan los libros que hoy están en bazar y se cobraron "
                 "con descuento real en la caja; ingreso con IVA. Liquidación = vendidos ÷ (vendidos + existencia de bazar actual).")


def correo_gerencia(mes, activas, sin, tot, V, meses_ano, tiendas, POR_PCT, pcts):
    cab = "".join(f'<td align="right" style="padding:6px 4px;font:bold 12px {S};color:#5b6386">{MESES[int(k[5:]) - 1][:3].capitalize()}</td>' for k in meses_ano[-6:])
    evol = "".join(f'<tr><td style="padding:5px 4px 5px 10px;font:13px {S};color:#111a3d">{escape(nombre(t))}</td>' +
                   "".join(f'<td align="right" style="padding:5px 4px;font:13px {S};color:#111a3d">{int(round(V[k][t]["u"])):,}</td>' for k in meses_ano[-6:]) + "</tr>"
                   for t in [f["tienda"] for f in activas])
    pct_tot = collections.Counter()
    for t in POR_PCT:
        for p, n in POR_PCT[t].items():
            pct_tot[p] += n
    pct_txt = ", ".join(f"{int(round(pct_tot[p])):,} al {p}%" for p in pcts if pct_tot[p])
    cuerpo = cifras([(f'{tot["u"]:,}', "libros vendidos"), (f'{len(activas)} de {len(tiendas)}', "tiendas con ventas"), (q(tot["q"]), "ingreso")]) + f'''
<tr><td style="padding:4px 24px;font:14px {S};color:#111a3d;line-height:1.5">El mes anterior se vendieron {tot["u_ant"]:,} {var(tot["u"], tot["u_ant"])}. En el año van {q(tot["q_ano"])}.{(" Por descuento: " + pct_txt + ".") if pct_txt else ""}</td></tr>
{subtitulo("Ranking de tiendas")}
{tabla_cadena(activas, sin, con_dinero=True)}
{subtitulo("Libros de bazar vendidos por mes")}
<tr><td style="padding:0 12px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">
<tr style="background:#e9ecf6"><td style="padding:6px 4px 6px 10px;font:bold 12px {S};color:#5b6386">Tienda</td>{cab}</tr>{evol}</table></td></tr>
<tr><td style="padding:12px 24px 0;font:13px {S};color:#5b6386">Adjunto: Excel con el ranking, la evolución mensual (unidades e ingreso), las ventas por descuento y el top 10 de cada tienda.</td></tr>'''
    titulo = f"Ranking del Bazar de {mes}: {tot['u']:,} libros vendidos" + (f", ganó {nombre(activas[0]['tienda'])}" if activas else "")
    return marco(titulo, ("Ranking del Bazar", f"{mes[0].upper() + mes[1:]}, las {len(tiendas)} tiendas"), cuerpo, COMO_GERENCIA)


def correo_tienda(mes, f, activas, sin, n_tiendas, por_pct, pcts, top):
    t = f["tienda"]
    nt = nombre(t)
    if f["u"] > 0:
        i = f["pos"] - 1
        if f["pos"] == 1:
            seg = activas[1] if len(activas) > 1 else None
            reto = (f"Le sacas {f['u'] - seg['u']:,} libros a {escape(nombre(seg['tienda']))}, que va en segundo lugar. ¡A mantenerlo!"
                    if seg else "Eres la única tienda con ventas de bazar este mes.")
            frase = f"¡{escape(nt)} quedó en primer lugar!"
            titulo = f"{nt}: ¡primer lugar en el Bazar de {mes}!"
        else:
            arriba = activas[i - 1]
            falta = arriba["u"] - f["u"] + 1
            reto = (f"Te faltan {falta:,} libro{'s' if falta != 1 else ''} para pasar a {escape(nombre(arriba['tienda']))} (#{arriba['pos']}). "
                    f"La tienda #1, {escape(nombre(activas[0]['tienda']))}, vendió {activas[0]['u']:,}.")
            frase = f"{escape(nt)} quedó en el lugar {f['pos']} de {n_tiendas} {tend(f['tend'])}"
            titulo = f"{nt}: lugar {f['pos']} de {n_tiendas} en el Bazar de {mes}"
        lugar = (f'<tr><td style="padding:20px 24px 0;font:bold 24px {TITULO};color:#112369">{frase}</td></tr>'
                 f'<tr><td style="padding:8px 24px 0;font:15px {S};color:#111a3d;line-height:1.5">{reto}</td></tr>')
        recuadros = cifras([(f'{f["u"]:,}', "libros de bazar vendidos"), (f'{f["u_ant"]:,}', "el mes anterior"), (f'{f["ex"]:,}', "te quedan por vender")])
    else:
        lider = activas[0] if activas else None
        lugar = (f'<tr><td style="padding:20px 24px 0;font:15px {S};color:#111a3d;line-height:1.5">Este mes {escape(nt)} todavía no registró ventas de bazar. '
                 f'Tienes {f["ex"]:,} libros de bazar para vender.' + (f' La tienda #1, {escape(nombre(lider["tienda"]))}, vendió {lider["u"]:,}.' if lider else "") + '</td></tr>')
        recuadros, titulo = "", f"{nt}: el Bazar de {mes} te espera"
    filas = "".join(f'''<tr style="background:{"#fff" if i % 2 else "#f3f4f9"}"><td style="padding:8px 4px 8px 10px;font:bold 15px {S};color:#112369;width:28px">{i}</td>
<td style="padding:8px 4px;font:14px {S};color:#111a3d"><b>{escape(ti)}</b><br><span style="font-size:12px;color:#5b6386">{escape(au)}{(", " + escape(ed)) if ed else ""}. Ref. {escape(ref)}</span></td>
<td align="right" style="padding:8px 10px 8px 4px;font:bold 15px {S};color:#111a3d">{n:,}</td></tr>''' for i, ((ti, au, ed, ref), n) in enumerate(top, 1))
    cuerpo = lugar + recuadros + subtitulo("Así va la cadena") + tabla_cadena(activas, sin, resaltar=t) + (
        subtitulo("Tus libros de bazar más vendidos") +
        f'<tr><td style="padding:0 12px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">{filas}</table></td></tr>' if top else "")
    return marco(titulo, ("Ranking del Bazar", f"{mes[0].upper() + mes[1:]}, {nt}"), cuerpo, COMO_TIENDA)


def excel(path, mes, activas, sin, V, meses_ano, tiendas, POR_PCT, pcts, TOP, ficha):
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl"])
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()

    def hoja(ws, titulo, head, rows, fmts=None):
        ws["A1"] = titulo
        ws["A1"].font = Font(bold=True, size=13, color="112369")
        ws.append([])
        ws.append(head)
        for c in ws[3]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="112369")
        for r in rows:
            ws.append(r)
        for col, fmt in (fmts or {}).items():
            for c in ws[col][3:]:
                c.number_format = fmt
        for i in range(1, len(head) + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 14 if i > 1 else 18
        ws.freeze_panes = "B4"

    ws = wb.active
    ws.title = "Ranking"
    hoja(ws, f"Ranking del Bazar · {mes}", ["Posición", "Tienda", "Unidades", "Unid. mes ant.", "% liquidación", "Ingreso (Q)", "Exist. bazar", "Unid. año", "Ingreso año (Q)"],
         [[f["pos"], nombre(f["tienda"]), f["u"], f["u_ant"], f["liq"], round(f["q"], 2), f["ex"], f["u_ano"], round(f["q_ano"], 2)] for f in activas]
         + [["Sin ventas", nombre(f["tienda"]), 0, f["u_ant"], 0, 0, f["ex"], f["u_ano"], round(f["q_ano"], 2)] for f in sin],
         {"E": "0%", "F": '"Q"#,##0', "I": '"Q"#,##0'})
    nm = [MESES[int(k[5:]) - 1].capitalize() for k in meses_ano]
    hoja(wb.create_sheet("Unidades por mes"), "Unidades de bazar por mes", ["Tienda"] + nm,
         [[nombre(t)] + [int(round(V[k][t]["u"])) for k in meses_ano] for t in tiendas])
    hoja(wb.create_sheet("Ingreso por mes"), "Ingreso de bazar por mes (Q, con IVA)", ["Tienda"] + nm,
         [[nombre(t)] + [round(V[k][t]["q"], 2) for k in meses_ano] for t in tiendas])
    hoja(wb.create_sheet("Por descuento"), f"Unidades por descuento · {mes}", ["Tienda"] + [f"{p}%" for p in pcts],
         [[nombre(t)] + [int(round(POR_PCT[t].get(p, 0))) for p in pcts] for t in tiendas])
    rows = []
    for f in activas:
        for i, (pid, n) in enumerate(TOP[f["tienda"]].most_common(10), 1):
            t, au, ed, ref = ficha(pid)
            rows.append([nombre(f["tienda"]), i, t, au, ed, ref, int(round(n))])
    hoja(wb.create_sheet("Top 10 por tienda"), f"Top 10 de bazar por tienda · {mes}", ["Tienda", "#", "Título", "Autor", "Editorial", "Ref.", "Unidades"], rows)
    wb.save(path)


def indice(mes, activas, sin, km):
    filas = "".join(f'<tr><td>#{f["pos"]}</td><td><a href="tienda_{re.sub(r"[^A-Za-z0-9]", "_", f["tienda"])}.html">{escape(nombre(f["tienda"]))}</a></td><td>{f["u"]:,}</td><td>{f["liq"]:.0%}</td><td>{q(f["q"])}</td></tr>' for f in activas)
    filas += "".join(f'<tr><td>—</td><td><a href="tienda_{re.sub(r"[^A-Za-z0-9]", "_", f["tienda"])}.html">{escape(nombre(f["tienda"]))}</a></td><td colspan="3">Aún sin ventas de bazar</td></tr>' for f in sin)
    return f'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Vista previa · Ranking del Bazar</title>
<style>body{{font:15px Arial,sans-serif;color:#111a3d;max-width:900px;margin:24px auto;padding:0 16px}}h1{{font-family:Georgia,serif}}table{{border-collapse:collapse;width:100%}}td,th{{padding:8px;border-bottom:1px solid #d9dcea;text-align:left}}th{{background:#112369;color:#fff}}a{{color:#112369}}</style></head>
<body><h1>Vista previa · Ranking del Bazar · {escape(mes)}</h1><p><b>Datos reales del sistema.</b> No se envió ningún correo.</p>
<p><a href="gerencia.html">Correo de gerencia</a>, <a href="Ranking_bazar_{km}.xlsx">Excel</a></p>
<table><tr><th>#</th><th>Tienda (clic para ver su correo)</th><th>Unidades</th><th>% liquidación</th><th>Ingreso</th></tr>{filas}</table></body></html>'''


if __name__ == "__main__":
    main()
