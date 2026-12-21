"""Ventas de mayoreo en porcentaje, para el app Mayoreo (site/mayoreo/ventas.enc, clave CLAVE_EXISTENCIAS).

Qué publica: SOLO porcentajes de cambio contra el mismo periodo del año anterior (por año, por mes y día a día),
del total de la cadena. Los montos y las unidades nunca salen de aquí: se calculan en memoria y se descartan.

Qué lee del sistema (solo lectura): pedidos de venta confirmados y ventas de caja del equipo de ventas de mayoreo
(config.json → ventas_mayoreo.equipo, o la variable EQUIPO_MAYOREO). El valor se mide a PVP: unidades × PVP actual.

Además publica site/mayoreo/llegadas.enc (misma clave): la fecha de la primera entrega de cada título al mayoreo,
por código de barras y por PLU. Solo fechas, sin montos ni unidades. El app la usa para no dar por parado
un título que llegó hace poco.
Uso: python sync/ventas_mayoreo.py --out site
"""
import re
import argparse
import collections
import datetime as dt
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

GT = dt.timedelta(hours=-6)   # hora de Guatemala


def pct(act, ant):
    """Cambio en %, con un decimal. None si el año anterior no hubo venta en ese periodo."""
    if ant <= 0:
        return None
    return round((act - ant) / ant * 100, 1)


def mismo_dia(d, anios=1):
    """La misma fecha del calendario, años atrás (29 de febrero → 28)."""
    try:
        return d.replace(year=d.year - anios)
    except ValueError:
        return d.replace(year=d.year - anios, day=28)


def calcular(dia, corte, dias=45):
    """dia: {date: valor a PVP}. corte: último día completo. Devuelve solo porcentajes."""
    def suma(a, b):
        return sum(v for d, v in dia.items() if a <= d <= b)

    primero = min(dia) if dia else corte
    anios = []
    for k in (0, 1):
        y = corte.year - k
        ini, fin = dt.date(y, 1, 1), (corte if k == 0 else dt.date(y, 12, 31))
        if dt.date(y - 1, 1, 1) < primero - dt.timedelta(days=31):   # no hay historia del año de comparación
            continue
        anios.append({"a": y, "p": pct(suma(ini, fin), suma(mismo_dia(ini), mismo_dia(fin))), "parcial": k == 0,
                      "hasta": fin.isoformat()})
    meses = []
    y, m = corte.year, corte.month
    for _ in range(24):
        ini = dt.date(y, m, 1)
        fin = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
        parcial = fin > corte
        fin = min(fin, corte)
        if mismo_dia(ini) >= primero - dt.timedelta(days=31):
            act, ant = suma(ini, fin), suma(mismo_dia(ini), mismo_dia(fin))
            meses.append({"m": f"{y:04d}-{m:02d}", "p": pct(act, ant), "parcial": parcial, "hubo": act > 0})
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    lista = []
    for k in range(dias - 1, -1, -1):
        d = corte - dt.timedelta(days=k)
        sem = d - dt.timedelta(days=364)                 # mismo día de la semana del año anterior
        act, ant = dia.get(d, 0), dia.get(sem, 0)
        ini = d.replace(day=1)
        lista.append({"d": d.isoformat(), "p": pct(act, ant), "hubo": act > 0, "antes": ant > 0,
                      "ac": pct(suma(ini, d), suma(mismo_dia(ini), mismo_dia(d)))})
    return {"anios": anios, "meses": meses, "dias": lista}


def fecha_gt(s):
    return (dt.datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S") + GT).date()


def main():
    from sync_odoo import Odoo  # noqa: E402
    from existencias import cifrar  # noqa: E402

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY", "CLAVE_EXISTENCIAS")}
    if not all(env.values()):
        raise SystemExit("Faltan los secretos de conexión o CLAVE_EXISTENCIAS.")
    cfg = {}
    try:
        cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8")).get("ventas_mayoreo") or {}
    except Exception:
        pass
    equipo = os.environ.get("EQUIPO_MAYOREO", "").strip() or cfg.get("equipo") or ""
    if not equipo:
        raise SystemExit("Falta el secreto EQUIPO_MAYOREO.")

    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()
    hoy = (dt.datetime.utcnow() + GT).date()
    corte = hoy - dt.timedelta(days=1)
    desde = f"{corte.year - 2}-01-01 06:00:00"          # 1 de enero de hace dos años, hora de Guatemala

    equipos = o.call("crm.team", "search", [[["name", "ilike", equipo]]], {"context": {"active_test": False}})
    if not equipos:
        raise SystemExit("No se encontró el equipo de ventas de mayoreo en el sistema.")

    lineas = []   # (fecha, product_id, unidades)
    # Pedidos de venta confirmados del equipo
    peds = o.search_read_all("sale.order", [["team_id", "in", equipos], ["state", "in", ["sale", "done"]], ["date_order", ">=", desde]], ["date_order"])
    f_ped = {p["id"]: fecha_gt(p["date_order"]) for p in peds}
    ids = list(f_ped)
    for i in range(0, len(ids), 2000):
        for l in o.search_read_all("sale.order.line", [["order_id", "in", ids[i:i + 2000]], ["display_type", "=", False]],
                                   ["order_id", "product_id", "product_uom_qty", "qty_delivered"]):
            if not l.get("product_id"):
                continue
            f = f_ped[l["order_id"][0]]
            # Lo entregado; un pedido reciente que todavía no sale cuenta por lo pedido
            q = l.get("qty_delivered") or 0
            if not q and (corte - f).days <= 15:
                q = l.get("product_uom_qty") or 0
            lineas.append((f, l["product_id"][0], q))
    n_ped = len(lineas)
    # Ventas de caja (punto de venta) ligadas al mismo equipo; las devoluciones restan solas
    try:
        cajas = o.call("pos.config", "search", [[["crm_team_id", "in", equipos]]], {"context": {"active_test": False}})
        if cajas:
            tick = o.search_read_all("pos.order", [["config_id", "in", cajas], ["state", "in", ["paid", "done", "invoiced"]], ["date_order", ">=", desde]], ["date_order"])
            f_t = {p["id"]: fecha_gt(p["date_order"]) for p in tick}
            ids = list(f_t)
            for i in range(0, len(ids), 2000):
                for l in o.search_read_all("pos.order.line", [["order_id", "in", ids[i:i + 2000]]], ["order_id", "product_id", "qty"]):
                    if l.get("product_id"):
                        lineas.append((f_t[l["order_id"][0]], l["product_id"][0], l.get("qty") or 0))
    except Exception as e:
        print("Aviso: no se pudieron leer las ventas de caja del equipo.", type(e).__name__)

    # PVP actual de cada producto (solo mercadería: sin servicios)
    pids = sorted({p for _, p, _ in lineas})
    pvp, codigos, temas, grupo, nombres = {}, {}, {}, {}, {}
    for i in range(0, len(pids), 2000):
        for p in o.call("product.product", "read", [pids[i:i + 2000]], {"fields": ["lst_price", "type", "barcode", "default_code", "categ_id", "name"], "context": {"active_test": False}}):
            if p.get("type") != "service":
                pvp[p["id"]] = float(p.get("lst_price") or 0)
                codigos[p["id"]] = (str(p.get("barcode") or "").strip(), str(p.get("default_code") or "").strip())
                nombres[p["id"]] = re.sub(r"\s+[—-]\s+.*$", "", str(p.get("name") or "")).strip()[:60]
                cat = (p.get("categ_id") or [0, ""])[1] or ""
                temas[p["id"]] = re.sub(r"^\d+\s*", "", cat.split("/")[-1].strip()).strip().capitalize()
                raiz = cat.split("/")[0].upper()
                grupo[p["id"]] = "lib" if "LIBRO" in raiz else ("aro" if "AROMA" in raiz else "otro")
    dia = collections.defaultdict(float)
    por_grupo = {"lib": collections.defaultdict(float), "aro": collections.defaultdict(float)}
    for f, p, q in lineas:
        if p in pvp and f <= corte:
            dia[f] += q * pvp[p]
            g = grupo.get(p)
            if g in por_grupo:
                por_grupo[g][f] += q * pvp[p]

    if not dia:
        raise SystemExit("El equipo de mayoreo no tiene ventas en el periodo: no se publica nada.")
    datos = calcular(dia, corte)
    datos.update({"v": 1, "corte": corte.isoformat(), "gen": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M")})
    # Lo mismo separado: libros y aromas (incienso). Solo porcentajes, igual que el total.
    datos["grupos"] = {g: calcular(d, corte) for g, d in por_grupo.items() if d}
    sobre = cifrar(gzip.compress(json.dumps(datos, separators=(",", ":")).encode("utf-8"), 9), env["CLAVE_EXISTENCIAS"])
    sobre["v"] = 1
    os.makedirs(os.path.join(a.out, "mayoreo"), exist_ok=True)
    with open(os.path.join(a.out, "mayoreo", "ventas.enc"), "w", encoding="utf-8") as fh:
        json.dump(sobre, fh, separators=(",", ":"))
    # Primera entrega de cada título (solo la fecha). Lo entregado antes del inicio del periodo leído queda con esa primera fecha.
    primera = {}
    for f, p, q in lineas:
        if q > 0 and p in codigos and (p not in primera or f < primera[p]):
            primera[p] = f
    lleg = {"v": 1, "gen": datos["gen"], "desde": desde[:10], "b": {}, "p": {}, "t": {}}
    for p, t in temas.items():
        if t and codigos.get(p, ("", ""))[0]:
            lleg["t"][codigos[p][0]] = t
    lleg["n"] = {codigos[p][1]: n for p, n in nombres.items() if n and codigos.get(p, ("", ""))[1]}
    for p, f in primera.items():
        barra, plu = codigos[p]
        if barra:
            lleg["b"][barra] = f.isoformat()
        if plu:
            lleg["p"][plu] = f.isoformat()
    sobre2 = cifrar(gzip.compress(json.dumps(lleg, separators=(",", ":")).encode("utf-8"), 9), env["CLAVE_EXISTENCIAS"])
    sobre2["v"] = 1
    with open(os.path.join(a.out, "mayoreo", "llegadas.enc"), "w", encoding="utf-8") as fh:
        json.dump(sobre2, fh, separators=(",", ":"))
    print(f"Primera entrega: {len(primera):,} títulos con fecha. Grupos: {len(datos['grupos'])}.")
    # En el registro (público) solo salen conteos, nunca montos ni nombres
    print(f"Ventas de mayoreo: {n_ped:,} líneas de pedidos y {len(lineas) - n_ped:,} de caja; {len(dia):,} días con venta; "
          f"{len(datos['anios'])} años, {len(datos['meses'])} meses y {len(datos['dias'])} días publicados en porcentaje.")


if __name__ == "__main__":
    main()
