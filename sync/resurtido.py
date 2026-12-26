"""Resurtido automático de la bodega (BOD) a las tiendas.

Cada noche calcula, para cada tienda, qué mandarle según lo que vende, lo que tiene, lo que ya va en camino y lo
que hay en bodega. Buenas prácticas de la industria:
  - Clasificación ABC por tienda (por venta en quetzales de las últimas 12 semanas):
      A = productos que hacen el 80% de la venta, B = el siguiente 15%, C = el resto.
  - Cobertura objetivo en semanas de venta (A: 4, B: 3). C: se repone lo vendido en las últimas 4 semanas.
  - Ritmo de venta ponderado: las últimas 4 semanas pesan 50%, las 4 anteriores 30% y las 4 anteriores 20%.
  - Sugerido = objetivo − existencia en tienda − lo que ya va en camino.
  - Si la bodega no alcanza para todas, se reparte unidad por unidad a la tienda con menos semanas de cobertura
    (primero las A).
  - Oportunidades: lo que más se vende en la cadena, hay en bodega y la tienda no tiene → probar 2.
  - Para devolver: lo que la tienda tiene sin ninguna venta en 12 semanas (y con más de 90 días de alta).
  - Ranking de proveedores: venta, existencia, porcentaje vendido y semanas de cobertura.

Opcional: crea el pedido en borrador (BOD → tienda) los días que le tocan a cada tienda, para que el supervisor lo
apruebe en la app. Se enciende en config.json → "resurtido": {"crear_borradores": true, "calendario": {...}}.

El resultado se guarda cifrado en site/resurtido/resurtido.enc (misma clave CLAVE_EXISTENCIAS).

Uso: python sync/resurtido.py --out site
"""
import argparse
import collections
import datetime as dt
import gzip
import heapq
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bazar  # noqa: E402
from sync_odoo import Odoo, as_text, clean, find_field, fields_get_es  # noqa: E402
from existencias import cifrar  # noqa: E402

UTC = dt.timezone.utc
GT = dt.timezone(dt.timedelta(hours=-6))
ORIGEN_TXT = "Resurtido automático"
DIAS = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]

DEF = {
    "origen": "BOD",
    "semanas_A": 4, "semanas_B": 3, "minimo_A": 2,
    "oportunidad_unidades": 2, "oportunidad_min_bodega": 6, "oportunidades_max": 150,
    "devolver_max": 300,
    # Productos que salen de la bodega en caja cerrada: el sugerido se redondea a cajas completas.
    # Primero se usa el empaque del producto en el sistema (Inventario → Empaques); si no tiene, estas reglas por nombre.
    "empaques": [],          # p. ej. [{"contiene": "HEM HEXA", "unidades": 6}, {"contiene": "HEM SQ", "unidades": 25}]
    "empaque_redondeo": 0.5, # se manda una caja más si lo que falta llega a esta fracción de caja
    "excluir": ["BOD", "CDV", "DPROV", "REVIS", "BDAÑA", "TEMPS", "TEMBS", "ALDIS", "BDSA", "FLYS", "BDCS", "SG", "WALLM", "MOVIL"],
    "tiendas": [],   # vacío = todas las que venden (menos las excluidas)
    # Rotación entre tiendas (sync/resurtido.py también la calcula): mover lo que no se vende a donde sí se vende
    "rotacion": {"semanas_objetivo": 4, "semanas_max": 12, "min_unidades": 3, "min_valor": 300, "dias_sin_mover": 60,
                 "probar_unidades": 2, "probar_en_tiendas": 3, "devolver_cedis": True,
                 # Arranque gradual: cada tienda manda a lo sumo a N tiendas y M productos por traslado (los de más valor primero)
                 "max_destinos_por_tienda": 2, "max_lineas_por_traslado": 25, "frecuencia_dias": 30},
    "crear_borradores": False,
    "calendario": {},
}


def pref(loc):
    return as_text(loc).split("/")[0].strip().upper()


def fecha_odoo(d):
    return d.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    clave = os.environ.get("CLAVE_EXISTENCIAS", "").strip()
    if not clave:
        print("No está el secreto CLAVE_EXISTENCIAS: no se genera el resurtido.")
        return
    cfg = dict(DEF)
    if os.path.exists(os.path.join(HERE, "config.json")):
        with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f).get("resurtido", {}))
    ORIG = cfg["origen"].upper()
    excluir = {x.upper() for x in cfg["excluir"]} | {ORIG}

    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")}
    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()

    # ---------------------------------------------------------------- almacenes
    whs = o.search_read_all("stock.warehouse", [], ["code", "name", "lot_stock_id"])
    WH = {w["code"].upper(): w for w in whs if w.get("code")}
    if ORIG not in WH:
        raise SystemExit(f"No existe el almacén de origen {ORIG}.")

    # ---------------------------------------------------------------- ventas 12 semanas
    hoy = dt.datetime.now(GT).replace(hour=0, minute=0, second=0, microsecond=0)
    c4, c8, c12 = hoy - dt.timedelta(days=28), hoy - dt.timedelta(days=56), hoy - dt.timedelta(days=84)
    mf = o.call("stock.move", "fields_get", [], {"attributes": ["type"]})
    qf = next((f for f in ("quantity", "quantity_done", "product_qty", "product_uom_qty") if f in mf), "product_uom_qty")
    base = [["state", "=", "done"], ["date", ">=", fecha_odoo(c12)], ["date", "<", fecha_odoo(hoy)]]
    print("Ventas de las últimas 12 semanas…")
    sal = o.search_read_all("stock.move", base + [["location_dest_id.usage", "=", "customer"], ["location_id.usage", "=", "internal"]], ["product_id", "location_id", "date", qf])
    dev = o.search_read_all("stock.move", base + [["location_id.usage", "=", "customer"], ["location_dest_id.usage", "=", "internal"]], ["product_id", "location_dest_id", "date", qf])
    V = collections.defaultdict(lambda: [0.0, 0.0, 0.0])   # (tienda, pid) → [últimas 4, 5–8, 9–12 semanas]

    def sumar(pid, t, fecha, q):
        f = dt.datetime.strptime(fecha[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        V[(t, pid)][0 if f >= c4 else 1 if f >= c8 else 2] += q
    for m in sal:
        sumar(m["product_id"][0], pref(m["location_id"]), m["date"], float(m.get(qf) or 0))
    for m in dev:
        sumar(m["product_id"][0], pref(m["location_dest_id"]), m["date"], -float(m.get(qf) or 0))
    if cfg.get("tiendas"):   # lista fija: solo estas tiendas se surten desde la bodega central
        tiendas = [t.upper() for t in cfg["tiendas"] if t.upper() in WH and t.upper() != ORIG]
        faltan = [t for t in cfg["tiendas"] if t.upper() not in WH]
        if faltan:
            print("  Aviso: estos códigos no existen como almacén:", ", ".join(faltan))
    else:
        tiendas = sorted({t for (t, _) in V if t in WH and t not in excluir})
    print(f"  {len(sal):,} salidas, {len(dev):,} devoluciones. Tiendas con venta: {', '.join(tiendas)}")

    # ---------------------------------------------------------------- existencias
    print("Existencias…")
    quants = o.search_read_all("stock.quant", [["location_id.usage", "=", "internal"]], ["product_id", "location_id", "quantity", "reserved_quantity"])
    EX = collections.defaultdict(float)     # (tienda, pid) → existencia
    BODD = collections.defaultdict(float)   # pid → disponible en bodega (sin lo apartado)
    for q in quants:
        if not q.get("product_id"):
            continue
        t, pid, qty = pref(q["location_id"]), q["product_id"][0], float(q.get("quantity") or 0)
        if t == ORIG:
            BODD[pid] += qty - float(q.get("reserved_quantity") or 0)
        else:
            EX[(t, pid)] += qty

    # ---------------------------------------------------------------- en camino / ya pedido
    print("Pedidos y traslados en camino…")
    nuestros = {p["id"]: p for p in o.search_read_all("stock.picking", [["origin", "=", ORIGEN_TXT], ["state", "=", "draft"]], ["name", "location_dest_id"])}
    pend_m = o.search_read_all("stock.move", [["state", "not in", ["done", "cancel"]], ["location_dest_id.usage", "=", "internal"],
                                              ["location_id.usage", "in", ["internal", "transit"]]],
                               ["product_id", "location_id", "location_dest_id", "product_uom_qty", "picking_id"])
    PEN = collections.defaultdict(float)
    for m in pend_m:
        if m.get("picking_id") and m["picking_id"][0] in nuestros:
            continue
        d, s = pref(m["location_dest_id"]), pref(m["location_id"])
        if d != s:
            PEN[(d, m["product_id"][0])] += float(m.get("product_uom_qty") or 0)

    # ---------------------------------------------------------------- productos
    vend = sorted({pid for (_, pid) in V})
    con_ex = sorted({pid for (_, pid) in EX} | set(BODD))
    todos = sorted(set(vend) | set(con_ex))
    pf = fields_get_es(o, "product.product", ["string", "type"])
    f_edi = (find_field(pf, ["Editorial"], ("char", "many2one", "selection")) or [None])[0]
    # Localidad del estante en BOD (campo propio "Localidad"); la app de reparto la muestra junto al PLU
    # En el sistema hay dos campos: x_local (Localidad, el que se usa) y x_localidad (LOCALIDAD, de respaldo si el primero está vacío)
    f_locs = find_field(pf, ["Localidad", "Ubicación en estante", "Estante"], ("char", "text", "many2one", "selection"))[:2]
    print("Campos de localidad:", ", ".join(f_locs) or "(no encontrado)")
    campos = ["barcode", "default_code", "name", "list_price", "categ_id", "product_tmpl_id", "create_date", "uom_id", bazar.CAMPO] + ([f_edi] if f_edi else []) + f_locs
    print(f"Datos de {len(todos):,} productos…")
    P = {}
    etq_bazar = bazar.leer_etiquetas(o)
    for i in range(0, len(todos), 5000):
        for p in o.call("product.product", "read", [todos[i:i + 5000]], {"fields": campos, "context": {"active_test": False}}):
            P[p["id"]] = p
    print("Proveedores…")
    prov_t = {}
    for s in o.search_read_all("product.supplierinfo", [], ["partner_id", "product_tmpl_id", "sequence"], order="sequence, id"):
        if s.get("product_tmpl_id") and s.get("partner_id"):
            prov_t.setdefault(s["product_tmpl_id"][0], as_text(s["partner_id"]))
    PROV, PROVI = [], {}

    def prov_de(pid):
        p = P.get(pid) or {}
        n = prov_t.get((p.get("product_tmpl_id") or [0])[0]) or (as_text(p.get(f_edi)) if f_edi else "") or "Sin proveedor"
        n = clean(n).upper()
        if n not in PROVI:
            PROVI[n] = len(PROV)
            PROV.append(n)
        return PROVI[n]
    precio = lambda pid: float((P.get(pid) or {}).get("list_price") or 0)

    # Cajas cerradas: empaque del sistema (el más chico mayor a 1) o regla por nombre
    EMPS = {}
    try:
        for g in o.search_read_all("product.packaging", [["qty", ">", 1]], ["product_id", "qty"]):
            if g.get("product_id"):
                q = int(round(float(g["qty"])))
                EMPS[g["product_id"][0]] = min(q, EMPS.get(g["product_id"][0], q))
        print(f"  Empaques del sistema: {len(EMPS):,} productos")
    except SystemExit as e:
        print("  Aviso: no se pudieron leer los empaques del sistema:", str(e)[:150])
    reglas = [(re.sub(r"\s+", " ", clean(r.get("contiene", "")).upper()), int(r.get("unidades") or 1)) for r in cfg.get("empaques") or [] if r.get("contiene")]
    _emp = {}

    def emp(pid):
        if pid in _emp:
            return _emp[pid]
        u = EMPS.get(pid, 0)
        if not u and reglas:
            nom = re.sub(r"\s+", " ", clean((P.get(pid) or {}).get("name") or "").upper())
            u = next((n for k, n in reglas if k and k in nom), 0)
        _emp[pid] = max(1, u)
        return _emp[pid]
    FR = float(cfg.get("empaque_redondeo", 0.5))

    def a_cajas(n, pid, ex):
        """Redondea lo que falta a cajas completas: sube si llega a la fracción; si la tienda está en 0, al menos una caja."""
        u = emp(pid)
        if u <= 1 or n <= 0:
            return n
        c = int(n // u) + (1 if (n % u) / u >= FR else 0)
        if c == 0 and ex <= 0:
            c = 1
        return c * u
    es_bazar = lambda pid: bool(bazar.pct(P.get(pid) or {}, etq_bazar))

    # ---------------------------------------------------------------- cálculo por tienda
    sA, sB, minA = float(cfg["semanas_A"]), float(cfg["semanas_B"]), int(cfg["minimo_A"])
    CL, NEED, RATE = {}, {}, {}
    for t in tiendas:
        filas = [(pid, v) for (tt, pid), v in V.items() if tt == t and sum(v) > 0]
        filas.sort(key=lambda x: -sum(x[1]) * max(precio(x[0]), 1))
        total = sum(sum(v) * max(precio(pid), 1) for pid, v in filas) or 1
        acum = 0
        for pid, v in filas:
            share = acum / total
            acum += sum(v) * max(precio(pid), 1)
            clase = "A" if share < 0.80 else "B" if share < 0.95 else "C"
            r = 0.5 * v[0] / 4 + 0.3 * v[1] / 4 + 0.2 * v[2] / 4
            ex, pe = max(0.0, EX.get((t, pid), 0)), PEN.get((t, pid), 0)
            if clase == "A":
                obj = max(minA, math.ceil(r * sA))
            elif clase == "B":
                obj = math.ceil(r * sB)
            else:
                obj = max(int(round(v[0])), 1 if ex <= 0 else 0)
            CL[(t, pid)], RATE[(t, pid)] = clase, r
            n = a_cajas(int(obj - ex - pe), pid, ex)
            if n > 0:
                NEED[(t, pid)] = n

    # Reparto de lo que hay en bodega: unidad por unidad a la tienda con menos semanas de cobertura
    print("Repartiendo la existencia de bodega…")
    por_prod = collections.defaultdict(list)
    for (t, pid), n in NEED.items():
        por_prod[pid].append(t)
    ASIG = collections.Counter()
    rango = {"A": 0, "B": 1, "C": 2}
    for pid, ts in por_prod.items():
        disp = int(max(0, BODD.get(pid, 0)))
        if disp <= 0:
            continue
        h = []
        for t in ts:
            r = max(RATE[(t, pid)], 0.05)
            heapq.heappush(h, (rango[CL[(t, pid)]], (EX.get((t, pid), 0) + PEN.get((t, pid), 0)) / r, t))
        u = emp(pid)   # en cajas cerradas se reparte de caja en caja
        while disp >= u and h:
            rg, cob, t = heapq.heappop(h)
            ASIG[(t, pid)] += u
            disp -= u
            if ASIG[(t, pid)] < NEED[(t, pid)]:
                r = max(RATE[(t, pid)], 0.05)
                heapq.heappush(h, (rg, (EX.get((t, pid), 0) + PEN.get((t, pid), 0) + ASIG[(t, pid)]) / r, t))
    REST = {pid: max(0, int(BODD.get(pid, 0))) - sum(ASIG[(t, pid)] for t in tiendas) for pid in BODD}

    # Lo más vendido de la cadena (para oportunidades)
    cadena = collections.Counter()
    nA = collections.Counter()
    for (t, pid), v in V.items():
        if t in tiendas:
            cadena[pid] += sum(v)
            if CL.get((t, pid)) == "A":
                nA[pid] += 1
    top = [pid for pid, u in cadena.most_common(1500) if u > 0]

    usados = set()
    S = {}
    alta_lim = (hoy - dt.timedelta(days=90)).strftime("%Y-%m-%d")
    for t in tiendas:
        L = []
        for (tt, pid), n in NEED.items():
            if tt != t:
                continue
            asg = ASIG[(t, pid)]
            if asg == 0 and CL[(t, pid)] == "C":
                continue   # C sin bodega: no vale la pena listarlo
            v = V[(t, pid)]
            motivo = 0 if asg >= n else (1 if asg > 0 else 2)   # 0 completo, 1 parcial (bodega no alcanza), 2 no hay en bodega
            L.append([pid, CL[(t, pid)], int(v[0]), int(sum(v)), int(EX.get((t, pid), 0)), int(PEN.get((t, pid), 0)),
                      int(max(0, BODD.get(pid, 0))), asg, n, motivo])
            usados.add(pid)
        L.sort(key=lambda x: (rango[x[1]], -x[3]))
        O = []
        for pid in top:
            if len(O) >= int(cfg["oportunidades_max"]):
                break
            if (nA[pid] >= 3 or cadena[pid] >= 20) and EX.get((t, pid), 0) <= 0 and sum(V.get((t, pid), [0, 0, 0])) <= 0 \
                    and PEN.get((t, pid), 0) <= 0 and REST.get(pid, 0) >= int(cfg["oportunidad_min_bodega"]) and not es_bazar(pid):
                O.append([pid, int(cadena[pid]), nA[pid], int(REST[pid]), emp(pid) if emp(pid) > 1 else int(cfg["oportunidad_unidades"])])
                usados.add(pid)
        D = []
        for (tt, pid), ex in EX.items():
            if tt == t and ex > 0 and sum(V.get((t, pid), [0, 0, 0])) <= 0 and str((P.get(pid) or {}).get("create_date") or "9999")[:10] < alta_lim:
                D.append([pid, int(ex)])
        D.sort(key=lambda x: -x[1])
        D = D[:int(cfg["devolver_max"])]
        usados.update(pid for pid, _ in D)
        aA = sum(1 for (tt, pid), c in CL.items() if tt == t and c == "A" and EX.get((t, pid), 0) <= 0)
        # Venta de todo lo que se vendió en la tienda (para los planes personalizados: días a cubrir, proveedor, categoría)
        VV = []
        for (tt, pid), v in V.items():
            if tt == t and sum(v) > 0:
                VV.append([pid, int(round(v[0])), int(round(v[1])), int(round(v[2])), int(max(0, EX.get((t, pid), 0))), int(PEN.get((t, pid), 0))])
                usados.add(pid)
        S[t] = {"l": L, "o": O, "d": D, "v": VV, "agA": aA, "nA": sum(1 for (tt, _), c in CL.items() if tt == t and c == "A")}

    # Ranking de proveedores (cadena y por tienda)
    R = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0])   # unidades, venta Q, existencia tiendas, existencia bodega, productos vendidos
    RS = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0.0]))
    for (t, pid), v in V.items():
        if t not in tiendas:
            continue
        i, u = prov_de(pid), sum(v)
        R[i][0] += u
        R[i][1] += u * precio(pid)
        RS[t][i][0] += u
        RS[t][i][1] += u * precio(pid)
    for pid in {pid for (_, pid), v in V.items() if sum(v) > 0}:
        R[prov_de(pid)][4] += 1
    for (t, pid), ex in EX.items():
        if t in tiendas and ex > 0:
            R[prov_de(pid)][2] += ex
    for pid, d in BODD.items():
        if d > 0:
            R[prov_de(pid)][3] += d
    PR = sorted(([i] + [round(x) for x in r] for i, r in R.items() if r[0] > 0 or r[3] > 0), key=lambda x: -x[2])
    PRS = {t: {str(i): [round(x[0]), round(x[1])] for i, x in m.items() if x[0] > 0} for t, m in RS.items()}

    # ---------------------------------------------------------------- borradores en el sistema
    BOR = {}
    for pk in nuestros.values():
        BOR[pref(pk["location_dest_id"])] = {"id": pk["id"], "nombre": pk["name"]}
    dia = DIAS[dt.datetime.now(GT).weekday()]
    if cfg.get("crear_borradores"):
        tipo = o.call("stock.picking.type", "search_read", [[["code", "=", "internal"], ["warehouse_id", "=", WH[ORIG]["id"]]]], {"fields": ["id"], "limit": 1})
        cal = {k.upper(): [d.lower()[:3] for d in v] for k, v in (cfg.get("calendario") or {}).items()}
        for t in tiendas:
            if dia not in cal.get(t, []):
                continue
            lineas = [(x[0], x[7]) for x in S[t]["l"] if x[7] > 0]
            try:
                if t in BOR:
                    o.call("stock.picking", "unlink", [[BOR[t]["id"]]])
                    del BOR[t]
                if not lineas or not tipo:
                    continue
                desde, hacia = WH[ORIG]["lot_stock_id"][0], WH[t]["lot_stock_id"][0]
                pid_ = o.call("stock.picking", "create", [{
                    "picking_type_id": tipo[0]["id"], "location_id": desde, "location_dest_id": hacia, "origin": ORIGEN_TXT,
                    "move_ids": [[0, 0, {"name": as_text(P[p].get("name"))[:120] or "Producto", "product_id": p, "product_uom_qty": q, "product_uom": P[p]["uom_id"][0],
                                         "location_id": desde, "location_dest_id": hacia}] for p, q in lineas]}])
                nombre = o.call("stock.picking", "read", [[pid_]], {"fields": ["name"]})[0]["name"]
                BOR[t] = {"id": pid_, "nombre": nombre, "nuevo": True}
                print(f"  Borrador {nombre} para {t}: {len(lineas)} productos, {sum(q for _, q in lineas)} unidades")
            except SystemExit as e:
                print(f"  No se pudo crear el borrador de {t}: {str(e)[:300]}")
    else:
        print("Creación de borradores apagada (config.json → resurtido.crear_borradores).")

    # ---------------------------------------------------------------- rotación entre tiendas
    RC = dict(DEF["rotacion"]); RC.update(cfg.get("rotacion") or {})
    print("Rotación entre tiendas…")
    hace = fecha_odoo(hoy - dt.timedelta(days=int(RC["dias_sin_mover"])))
    MOV = set()   # (tienda, pid) que entró o salió por traslado entre tiendas hace poco: no se vuelve a mover
    try:
        for m in o.search_read_all("stock.move", [["state", "=", "done"], ["date", ">=", hace], ["location_id.usage", "=", "internal"],
                                                  ["location_dest_id.usage", "in", ["internal", "transit"]]], ["product_id", "location_id", "location_dest_id"]):
            a_, b_ = pref(m["location_id"]), pref(m["location_dest_id"])
            if a_ != b_ and a_ in tiendas + [ORIG] and b_ in tiendas:
                MOV.add((b_, m["product_id"][0])); MOV.add((a_, m["product_id"][0]))
    except SystemExit as e:
        print("  Aviso: no se pudieron leer los traslados recientes:", str(e)[:150])
    ritmo = lambda t, pid: (lambda v: 0.5 * v[0] / 4 + 0.3 * v[1] / 4 + 0.2 * v[2] / 4)(V.get((t, pid), [0, 0, 0]))
    ventas_en = collections.Counter(pid for (t, pid), v in V.items() if t in tiendas and sum(v) > 0)
    prods_rot = {pid for (t, pid) in EX if t in tiendas}
    ROT, DEV, ROTP = [], [], set()
    sO, sM = float(RC["semanas_objetivo"]), float(RC["semanas_max"])
    for pid in prods_rot:
        alta = str((P.get(pid) or {}).get("create_date") or "9999")[:10]
        don = []
        for t in tiendas:
            e = int(EX.get((t, pid), 0))
            if e <= 0 or (t, pid) in MOV:
                continue
            r = ritmo(t, pid)
            if r <= 0:
                if alta >= alta_lim:
                    continue      # recién dado de alta: todavía no se juzga
                sob = e           # no se vende aquí: todo puede rotar
            else:
                sob = e - math.ceil(r * sM)   # se vende, pero tiene más de N semanas
            u = emp(pid)
            if u > 1:
                sob = (sob // u) * u
            if sob > 0:
                don.append([t, sob, r, e])
        if not don:
            continue
        rec = []
        for t in tiendas:
            if (t, pid) in MOV:
                continue
            e, pe, r = max(0, EX.get((t, pid), 0)), PEN.get((t, pid), 0), ritmo(t, pid)
            if r > 0:
                nec = math.ceil(r * sO) - e - pe
                why = 1   # se vende aquí y le va a faltar
            elif e <= 0 and pe <= 0 and ventas_en[pid] >= int(RC["probar_en_tiendas"]) and not es_bazar(pid):
                nec = int(RC["probar_unidades"]); why = 2   # no lo tiene y se vende en otras tiendas: probar
            else:
                continue
            nec = a_cajas(int(nec), pid, e)
            if nec > 0:
                rec.append([t, nec, r, int(e), why])
        rec.sort(key=lambda x: (x[4], -x[2]))
        don.sort(key=lambda x: (x[2], -x[1]))      # primero las que no lo venden y más tienen
        for d in don:
            for x in rec:
                if d[1] <= 0:
                    break
                if x[1] <= 0 or x[0] == d[0]:
                    continue
                q = min(d[1], x[1])
                u = emp(pid)
                if u > 1:
                    q = (q // u) * u
                if q <= 0:
                    continue
                ROT.append([pid, d[0], x[0], int(q), x[4], round(d[2], 2), d[3], round(x[2], 2), x[3]])
                d[1] -= q; x[1] -= q; ROTP.add(pid)
            if RC.get("devolver_cedis") and d[1] > 0 and d[2] <= 0:
                DEV.append([pid, d[0], int(d[1]), d[3]]); ROTP.add(pid)
    # Mínimo por traslado entre dos tiendas: si no llega a N unidades ni a Q, no vale el viaje
    par = collections.defaultdict(lambda: [0, 0.0])
    for x in ROT:
        par[(x[1], x[2])][0] += x[3]; par[(x[1], x[2])][1] += x[3] * precio(x[0])
    ok = {k for k, (u_, q_) in par.items() if u_ >= int(RC["min_unidades"]) or q_ >= float(RC["min_valor"])}
    ROT = [x for x in ROT if (x[1], x[2]) in ok]
    # Gradual: por tienda que manda, sólo sus mejores destinos y las líneas de más valor
    ROT.sort(key=lambda x: -x[3] * precio(x[0]))
    mejores = collections.defaultdict(list)
    for k in sorted(ok, key=lambda k: -par[k][1]):
        if len(mejores[k[0]]) < int(RC["max_destinos_por_tienda"]):
            mejores[k[0]].append(k[1])
    cuenta, R2 = collections.Counter(), []
    for x in ROT:
        if x[2] in mejores[x[1]] and cuenta[(x[1], x[2])] < int(RC["max_lineas_por_traslado"]):
            cuenta[(x[1], x[2])] += 1; R2.append(x)
    ROT = R2
    DEV.sort(key=lambda x: -x[2] * precio(x[0]))
    ROTP = {x[0] for x in ROT} | {x[0] for x in DEV}
    print(f"  {len(ROT):,} líneas de rotación entre {len(ok):,} pares de tiendas · {len(DEV):,} para devolver al CEDIS")

    # ---------------------------------------------------------------- guardar cifrado
    def prod_fila(pid):
        p = P.get(pid) or {}
        code = re.sub(r"\D", "", str(p.get("barcode") or ""))
        ref = clean(p.get("default_code") or "")
        nom = clean(p.get("name") or "")
        if ref and nom.startswith(f"[{ref}]"):
            nom = nom[len(ref) + 2:].strip()
        pr = precio(pid)
        cat = as_text(p.get("categ_id")) or "Sin categoría"
        if cat not in CATI:
            CATI[cat] = len(CAT)
            CAT.append(cat)
        return [code, ref, nom, prov_de(pid), int(pr) if pr == int(pr) else round(pr, 2), 1 if es_bazar(pid) else 0,
                CATI[cat], int(max(0, BODD.get(pid, 0))), emp(pid), loc_de(pid)]

    def loc_de(pid):
        for f in f_locs:   # el primero con valor; "2345.00" → "2345"
            v = re.sub(r"\.0+$", "", clean(as_text((P.get(pid) or {}).get(f))))
            if v:
                return v
        return ""
    CAT, CATI = [], {}
    PP = {str(pid): prod_fila(pid) for pid in sorted(usados)}
    # Localidad por referencia (PLU) de todos los productos leídos, también los que no están en el resurtido
    LOCREF = {}
    for pid, p in P.items():
        ref, l = clean(p.get("default_code") or ""), loc_de(pid)
        if ref and l:
            LOCREF[ref] = l
    print(f"  Localidades por referencia: {len(LOCREF):,}")
    # Empaques/exhibidores de TODOS los productos (también los nuevos sin venta), por referencia (PLU): los usa la app de reparto
    EMPREF = {}
    try:
        ids = list(EMPS.keys())
        for i in range(0, len(ids), 5000):
            for p in o.call("product.product", "read", [ids[i:i + 5000]], {"fields": ["default_code"], "context": {"active_test": False}}):
                ref = clean(p.get("default_code") or "")
                if ref and EMPS.get(p["id"], 0) > 1:
                    EMPREF[ref] = int(EMPS[p["id"]])
        print(f"  Empaques por referencia para el reparto: {len(EMPREF):,}")
    except SystemExit as e:
        print("  Aviso: no se pudieron leer las referencias de los empaques:", str(e)[:150])
    version = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
    datos = {"v": version, "origen": ORIG, "dia": dia, "tiendas": tiendas, "nombres": {t: WH[t]["name"] for t in tiendas},
             "cfg": {k: cfg[k] for k in ("semanas_A", "semanas_B", "minimo_A", "crear_borradores", "calendario", "empaque_redondeo")},
             "prov": PROV, "cat": CAT, "p": PP, "s": S, "bor": BOR, "pr": PR, "prs": PRS, "emp": EMPREF, "loc": LOCREF}
    sobre = cifrar(gzip.compress(json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9), clave)
    sobre["v"] = version
    os.makedirs(os.path.join(a.out, "resurtido"), exist_ok=True)
    with open(os.path.join(a.out, "resurtido", "resurtido.enc"), "w", encoding="utf-8") as f:
        json.dump(sobre, f, separators=(",", ":"))
    # Rotación (archivo aparte)
    PR2 = {str(pid): prod_fila(pid) for pid in sorted(ROTP)}
    rot = {"v": version, "origen": ORIG, "tiendas": tiendas, "nombres": {t: WH[t]["name"] for t in tiendas}, "cfg": RC,
           "prov": PROV, "cat": CAT, "p": PR2, "r": ROT, "d": DEV}
    sobre2 = cifrar(gzip.compress(json.dumps(rot, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9), clave)
    sobre2["v"] = version
    os.makedirs(os.path.join(a.out, "rotacion"), exist_ok=True)
    with open(os.path.join(a.out, "rotacion", "rotacion.enc"), "w", encoding="utf-8") as f:
        json.dump(sobre2, f, separators=(",", ":"))
    tot = sum(x[7] for t in tiendas for x in S[t]["l"])
    print(f"Resurtido: {len(tiendas)} tiendas, {tot:,} unidades sugeridas, {len(PP):,} productos ({len(sobre['d']) // 1024:,} KB cifrados).")


if __name__ == "__main__":
    main()
