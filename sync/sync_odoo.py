#!/usr/bin/env python3
"""
Sincroniza los datos de las herramientas.

Lee del sistema los productos (variantes), sus precios, autor, editorial, tema y
precio de bazar, y las ubicaciones internas de inventario. Con eso genera los
archivos de datos que usan las dos apps en la carpeta del sitio.

No necesita librerías externas (solo Python 3.9+).

Variables de entorno (en GitHub van como "secretos"):
  ODOO_URL      dirección del servidor
  ODOO_DB       nombre de la base de datos
  ODOO_USER     correo del usuario del sistema dueño de la clave
  ODOO_API_KEY  clave API generada en el sistema (Preferencias > Seguridad de la cuenta)

Uso:
  python sync/sync_odoo.py --out site            # sincroniza y escribe los datos
  python sync/sync_odoo.py --diagnostico         # solo muestra qué campos encontró

Los campos propios (Autor, Editorial, Tema, Precio Bazar) se buscan por su
etiqueta. Si algún día cambia una etiqueta, se puede fijar el nombre técnico en
sync/config.json.
"""
import argparse
import collections
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bazar  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = 5000


# ----------------------------------------------------------------- conexión
IDIOMA_NOMBRES = "es_GT"

class Odoo:
    """Cliente mínimo: intenta la API JSON-2 (Odoo 19+) y, si no está, usa /jsonrpc."""

    def __init__(self, url, db, user, key):
        url = url.strip().rstrip("/")
        if not re.match(r"^https?://", url, re.I):
            url = "https://" + url  # tolera la dirección sin https://
        url = re.sub(r"/(web|odoo)(/.*)?$", "", url)  # tolera ".../web" o ".../odoo"
        self.url, self.db, self.user, self.key = url, db.strip(), user.strip(), key.strip()
        self.mode = None
        self.uid = None

    def _post(self, path, body, headers=None, tries=4):
        """Devuelve (estado_http, respuesta). Si Odoo responde con una página web en vez
        de datos, la respuesta es {"_html": True, ...} para poder dar un mensaje claro."""
        data = json.dumps(body).encode()
        h = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "sync/1.1"}
        h.update(headers or {})

        def parse(txt, final_url, ctype):
            try:
                return json.loads(txt or "null")
            except ValueError:
                return {"_html": True, "url_final": final_url, "tipo": ctype, "inicio": re.sub(r"\s+", " ", txt[:160])}

        for attempt in range(tries):
            req = urllib.request.Request(self.url + path, data=data, headers=h, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    return r.status, parse(r.read().decode(errors="replace"), r.geturl(), r.headers.get("Content-Type", ""))
            except urllib.error.HTTPError as e:
                payload = parse(e.read().decode(errors="replace"), e.geturl(), e.headers.get("Content-Type", "") if e.headers else "")
                if e.code in (429, 502, 503, 504) and attempt < tries - 1:
                    time.sleep(5 * (attempt + 1))
                    continue
                return e.code, payload
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < tries - 1:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise SystemExit(f"No se pudo conectar con {self.url}: {e}")

    def connect(self):
        # 1) API JSON-2 (Odoo 19 o más nuevo). Solo vale si responde datos, no una página web.
        st, res = self._post("/json/2/res.users/context_get", {}, self._j2h())
        if st == 200 and isinstance(res, dict) and not res.get("_html"):
            self.mode = "json2"
            print("Método de conexión: API JSON-2")
            return
        print("La API JSON-2 no está disponible; se usa la conexión clásica (JSON-RPC).")
        # 2) JSON-RPC clásico (todas las versiones)
        st, res = self._post("/jsonrpc", {"jsonrpc": "2.0", "method": "call", "params": {
            "service": "common", "method": "authenticate", "args": [self.db, self.user, self.key, {}]}})
        if st == 200 and isinstance(res, dict) and res.get("result"):
            self.mode, self.uid = "jsonrpc", res["result"]
            return
        if isinstance(res, dict) and res.get("_html"):
            raise SystemExit(
                f"La dirección {self.url} no respondió como Odoo (devolvió una página web).\n"
                f"Revisa el secreto ODOO_URL (dirección completa, con https://).\n"
                f"Detalle: estado {st}, terminó en {res.get('url_final')}, tipo {res.get('tipo')}")
        if isinstance(res, dict) and res.get("result") is False:
            raise SystemExit(
                "Odoo rechazó el usuario o la clave. Revisa:\n"
                "  - ODOO_USER: el correo exacto con el que ese usuario entra al sistema\n"
                "  - ODOO_API_KEY: la clave API completa (genera una nueva si dudas)\n"
                f"  - ODOO_DB: el nombre de la base de datos (ahora: '{self.db}')")
        err = res.get("error", {}) if isinstance(res, dict) else {}
        msg = (err.get("data", {}) or {}).get("message") or err.get("message") or str(res)[:400]
        if "database" in str(msg).lower() or "does not exist" in str(msg).lower():
            raise SystemExit(f"Odoo no encontró la base de datos '{self.db}'. Revisa ODOO_DB.\nDetalle: {msg}")
        raise SystemExit(
            "Odoo rechazó la conexión. Revisa ODOO_URL, ODOO_DB, ODOO_USER y ODOO_API_KEY, "
            f"y que el plan del sistema permita la API externa.\nDetalle (estado {st}): {msg}")

    def _j2h(self):
        return {"Authorization": "bearer " + self.key, "X-Odoo-Database": self.db}

    @staticmethod
    def _motivo(res):
        """Resume un error del sistema: tipo, mensaje y el final del traceback (donde está la causa)."""
        try:
            e = res["error"]; d = e.get("data") or {}
            debug = str(d.get("debug") or "").strip().splitlines()
            return f"{d.get('name') or e.get('message')}: {d.get('message') or ''}\n" + "\n".join(debug[-14:])[-1500:]
        except Exception:
            return json.dumps(res, ensure_ascii=False)[:600]

    def call(self, model, method, args=None, kw=None):
        args, kw = args or [], kw or {}
        # Los nombres de producto se leen en el idioma que usa el personal (el otro idioma puede estar desactualizado).
        if model in ("product.template", "product.product") and method in ("read", "search_read") and "context" not in kw:
            kw = dict(kw, context={"lang": IDIOMA_NOMBRES})
        if self.mode == "json2":
            body = dict(kw)
            if method in ("search_read", "search_count", "search") and args:
                body["domain"] = args[0]
            elif args:
                body["ids"] = args[0]
            st, res = self._post(f"/json/2/{model}/{method}", body, self._j2h())
            if st != 200:
                raise SystemExit(f"Error del sistema en {model}.{method}: {self._motivo({'error': res.get('error', res)} if isinstance(res, dict) else res)}")
            return res
        # En la conexión clásica, los datos de write/create van por posición: algunos módulos
        # redefinen esas funciones con otro nombre de parámetro y fallan con "vals=" por nombre.
        if method == "write" and "vals" in kw:
            kw = dict(kw); args = list(args) + [kw.pop("vals")]
        elif method == "create" and "vals_list" in kw:
            kw = dict(kw); args = list(args) + [kw.pop("vals_list")]
        st, res = self._post("/jsonrpc", {"jsonrpc": "2.0", "method": "call", "params": {
            "service": "object", "method": "execute_kw",
            "args": [self.db, self.uid, self.key, model, method, args, kw]}})
        if st != 200 or not isinstance(res, dict) or "error" in res or res.get("_html"):
            raise SystemExit(f"Error del sistema en {model}.{method}: {self._motivo(res)}")
        return res["result"]

    def search_read_all(self, model, domain, fields, order="id"):
        out, offset = [], 0
        while True:
            batch = self.call(model, "search_read", [domain], {"fields": fields, "limit": PAGE, "offset": offset, "order": order})
            out.extend(batch)
            print(f"  {model}: {len(out):,} registros…", flush=True)
            if len(batch) < PAGE:
                return out
            offset += PAGE


# ----------------------------------------------------------------- utilidades
def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().upper()


def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def as_text(v):
    """Convierte cualquier valor del sistema (char, many2one, many2many, selección) en texto."""
    if v in (None, False):
        return ""
    if isinstance(v, (list, tuple)):
        if len(v) == 2 and isinstance(v[0], int) and isinstance(v[1], str):
            return clean(v[1])
        return clean(", ".join(as_text(x) for x in v))
    if isinstance(v, dict):
        return clean(v.get("display_name") or v.get("name") or "")
    return clean(v)


def round_half_up(x):
    return int(math.floor(x + 0.5 + 1e-9))


def fields_get_es(o, model, attributes):
    """fields_get con las etiquetas también en español.

    El usuario de la conexión puede tener el sistema en inglés, y entonces "Tema" llega con otro nombre.
    Se piden las etiquetas en español y se guardan como alias para poder buscar por cualquiera de los dos."""
    pf = o.call(model, "fields_get", [], {"attributes": attributes})
    for lang in ("es_419", "es_ES", "es_MX", "es_GT"):
        try:
            alt = o.call(model, "fields_get", [], {"attributes": ["string"], "context": {"lang": lang}})
        except SystemExit:
            continue
        dif = 0
        for n, f in alt.items():
            if n in pf and f.get("string") and f.get("string") != pf[n].get("string"):
                pf[n].setdefault("alias", []).append(f["string"])
                dif += 1
        if dif:
            break
    return pf


def etiquetas(f):
    return [norm(f.get("string"))] + [norm(a) for a in f.get("alias", [])]


def find_field(fields, labels, types=None, exclude=()):
    """Busca un campo por su etiqueta visible, en inglés o en español (sin importar mayúsculas ni acentos)."""
    want = [norm(l) for l in labels]
    cands = []
    for name, f in fields.items():
        if name in exclude:
            continue
        if types and f.get("type") not in types:
            continue
        labs = etiquetas(f)
        for rank, w in enumerate(want):
            if w in labs:
                cands.append((rank, 0 if name.startswith("x_") else 1, name))
    cands.sort()
    return list(dict.fromkeys(c[2] for c in cands))


# ----------------------------------------------------------------- principal
FORMATO_CORTO = {"TD": "TD", "BOLSILLO": "BOLSILLO", "CARTONE": "CARTONÉ", "ESTUCHE": "ESTUCHE", "POP-UP": "POP-UP", "+CD": "+CD", "INTERACTIVO": "INTERACTIVO"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site", help="carpeta del sitio (con checador/ e inventario/)")
    ap.add_argument("--diagnostico", action="store_true", help="solo mostrar los campos detectados")
    a = ap.parse_args()

    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")}
    missing = [k for k, v in env.items() if not v]
    if missing:
        raise SystemExit("Faltan estos secretos: " + ", ".join(missing))
    cfg = {}
    if os.path.exists(os.path.join(HERE, "config.json")):
        with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)

    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    o.connect()
    print(f"Conectado a {env['ODOO_URL']} ({o.mode})")

    pf = fields_get_es(o, "product.product", ["string", "type", "relation", "selection"])
    text_types = ("char", "text", "many2one", "many2many", "selection")

    def pick(key, labels, types, palabra=None):
        if cfg.get(key):
            return [cfg[key]] if isinstance(cfg[key], str) else list(cfg[key])
        r = find_field(pf, labels, types)
        if not r and palabra:
            # Si no hay uno que se llame exactamente así, se busca uno cuya etiqueta contenga la palabra
            # ("Temas", "Tema del libro", "TEMA / GÉNERO"…). Primero los campos propios (x_).
            rx = re.compile(r"\b" + palabra + r"(S|TICA|TICAS)?\b")
            c = [(0 if n.startswith("x_") else 1, n) for n, f in pf.items()
                 if f.get("type") in types and any(rx.search(l) for l in etiquetas(f))]
            r = [n for _, n in sorted(c)]
        return r

    F = {
        "autor": pick("campo_autor", ["Autor", "AUTOR", "Autores"], text_types),
        "editorial": pick("campo_editorial", ["Editorial"], text_types),
        "tema": pick("campo_tema", ["Tema", "Temas", "Tema del libro", "Género", "Genero"], text_types, palabra="TEMA"),
        # El precio de bazar se calcula con la categoría ("… #2BAZAR 75%"). Solo si se fija un campo
        # en config.json ("campo_precio_bazar") se usa ese campo en lugar de la categoría.
        "precio_bazar": [cfg["campo_precio_bazar"]] if cfg.get("campo_precio_bazar") else [],
    }
    price_field = cfg.get("campo_precio") or ("lst_price" if "lst_price" in pf else "list_price")
    print("\nCampos detectados en Producto:")
    for k, v in F.items():
        found = ", ".join("%s (%s)" % (x, pf[x].get("string")) for x in v if x in pf)
        print(f"  {k:13s} -> {found or ('(se calcula con la categoría)' if k == 'precio_bazar' else 'NO ENCONTRADO')}")
    print(f"  precio        -> {price_field}")
    if not F["tema"]:
        cand = [f"{n} ({' / '.join([f.get('string')] + f.get('alias', []))}, {f.get('type')})" for n, f in sorted(pf.items()) if n.startswith("x_")]
        print("\n  AVISO: no se encontró el campo de Tema. Campos propios disponibles (pon el nombre correcto en"
              " sync/config.json como \"campo_tema\"):\n    " + "\n    ".join(cand or ["(ninguno)"]))
    if a.diagnostico:
        extra = [f"{n} ({f.get('string')}, {f.get('type')})" for n, f in sorted(pf.items()) if n.startswith("x_")]
        print("\nCampos propios (x_) disponibles:\n  " + "\n  ".join(extra or ["(ninguno)"]))
        return

    fields = ["id", "default_code", "barcode", "name", "display_name", price_field, "categ_id", "active", "product_tmpl_id", bazar.CAMPO]
    for v in F.values():
        fields += [x for x in v if x in pf]
    # Datos internos limpios: sello (brand), título y formato. La sección sale de la categoría.
    fields += [x for x in ("brand_id", "x_titulo", "x_formato") if x in pf]
    # Serie, tomo y edad recomendada: solo los libros que los tienen llenos (van aparte, en extra.json)
    fields += [x for x in ("x_serie", "x_tomo", "x_edad") if x in pf]
    # Subtema (lista) e idioma: también aparte, en subtemas.json
    fields += [x for x in ("x_subtema_ids", "x_idioma") if x in pf]
    fields = list(dict.fromkeys(fields))

    print("\nDescargando productos…")
    domain = cfg.get("dominio_productos", [["active", "=", True]])
    prods = o.search_read_all("product.product", domain, fields)

    print("Descargando códigos de barras adicionales (Multi barcodes)…")
    multi = leer_multibarcodes(o, cfg)

    print("Descargando productos archivados (para el revisor de pedidos)…")
    try:
        inactivos = o.search_read_all("product.product", [["active", "=", False]], ["default_code", "barcode", "name"])
    except SystemExit as e:
        print("  Aviso: no se pudieron leer los productos archivados.", e)
        inactivos = None

    print("Descargando ubicaciones…")
    try:
        locs = o.search_read_all("stock.location", [["usage", "=", "internal"], ["active", "=", True]], ["complete_name"], order="complete_name")
        locations = sorted({clean(l["complete_name"]) for l in locs if l.get("complete_name")})
    except SystemExit as e:
        print("  Aviso: no se pudieron leer las ubicaciones; se usan las anteriores.", e)
        locations = None

    # ---- transformar
    def first_text(rec, names):
        for n in names:
            t = as_text(rec.get(n))
            if t:
                return t
        return ""

    # Busca "BAZAR 75%" en la ruta completa de la categoría, ej. "2006 LIBROS / 30115 #2BAZAR 75%"
    etq_bazar = bazar.leer_etiquetas(o)   # libros de bazar que ya regresaron a la categoría de su tema
    por_cat = collections.Counter()
    ejemplos = collections.defaultdict(list)
    rows, seen = [], set()
    cats = []  # categoría de cada fila del catálogo (misma posición), para Recepción de facturas
    extras = {}  # PLU → [serie, tomo, edad] de los productos que tienen alguno de los tres
    sub_de, idioma_de = {}, {}  # PLU → [ids de subtema], PLU → idioma (solo si no es español)
    fila_de = {}  # id de producto → fila del catálogo
    stats = collections.Counter()
    for p in prods:
        code = re.sub(r"\D", "", str(p.get("barcode") or ""))
        ref = clean(p.get("default_code") or "")
        if not code and not ref:
            stats["sin_codigo_ni_ref"] += 1
            continue
        if code and code in seen:
            stats["codigo_repetido"] += 1
            code = ""  # el código ya es de otro producto: este se sigue encontrando por su referencia
        if code:
            seen.add(code)
        name = clean(p.get("name") or p.get("display_name") or "")
        if ref and name.startswith(f"[{ref}]"):
            name = name[len(ref) + 2:].strip()
        autor = first_text(p, F["autor"])
        editorial = first_text(p, F["editorial"])
        tema = first_text(p, F["tema"])
        if tema.upper() in ("S/E", "S/V"):
            tema = ""
        sello = as_text(p.get("brand_id")) if p.get("brand_id") else ""
        if sello and sello.upper() not in ("S/M", "SM", "BAZ") and "LIQ" not in sello.upper():
            editorial = sello                      # el sello interno (lista controlada) manda sobre el texto libre
        titulo = name
        if editorial and titulo.upper().startswith(editorial.upper() + " "):
            titulo = titulo[len(editorial) + 1:]
        if clean(p.get("x_titulo") or ""):         # título limpio: sin sello, género ni autor
            titulo = clean(p["x_titulo"]) + (f" ({FORMATO_CORTO.get(p.get('x_formato'), p.get('x_formato'))})" if p.get("x_formato") else "")
        # Sección: en los libros, el campo Tema dice en qué estante va; si está vacío, la subcategoría.
        # En lo demás manda la subcategoría (el bazar no es una sección).
        hoja = re.sub(r"^\d+\s*", "", as_text(p.get("categ_id")).split("/")[-1].strip())
        es_libro = as_text(p.get("categ_id")).upper().startswith("2006 LIBROS")
        if (not es_libro or not tema) and hoja and not re.search(r"BAZAR|REVISAR|^ND$|OTROS", hoja, re.I):
            tema = hoja   # fuera de libros el campo Tema no se usa: manda la subcategoría
        precio = float(p.get(price_field) or 0)
        precio = int(precio) if precio == int(precio) else round(precio, 2)

        # Bazar: precio normal menos el porcentaje de la categoría o de la etiqueta, redondeado al quetzal
        cat = as_text(p.get("categ_id"))
        m = bazar.pct(p, etq_bazar)
        row = [code, ref, titulo, autor, editorial, precio, tema]
        pct = m
        pb = 0.0
        if F["precio_bazar"]:
            try:
                pb = float(p.get(F["precio_bazar"][0]) or 0)
            except (TypeError, ValueError):
                pb = 0.0
            if pb and precio:
                pct = round((1 - pb / precio) * 100)
        elif pct and precio:
            pb = precio * (1 - pct / 100)
        if m and not precio:
            stats["bazar_sin_precio"] += 1
        if precio and 0 < pb < precio and 0 < pct < 100:
            pbr = max(1, round_half_up(pb))
            row += [pbr, pct]
            stats["en_bazar"] += 1
            por_cat[cat if bazar.CAT_PCT.search(cat) else f"Etiqueta Bazar {pct}%"] += 1
            if len(ejemplos[pct]) < 3:
                ejemplos[pct].append(f"{code or ref}  Q{precio} − {pct}% = Q{pb:.2f} → Q{pbr}  ({titulo[:40]})")
        rows.append(row)
        cats.append(cat)
        serie = clean(p.get("x_serie") or "").upper()
        tomo = clean(p.get("x_tomo") or "")
        tomo = tomo.lstrip("0") or tomo if tomo.isdigit() else tomo      # "02" → "2"
        edad = str(p.get("x_edad") or "")
        edad = int(edad) if edad.isdigit() else -1
        if ref and (serie or tomo or edad >= 0):
            extras[ref] = [serie, tomo, edad]
        if ref and es_libro:
            if p.get("x_subtema_ids"):
                sub_de[ref] = p["x_subtema_ids"]
            if p.get("x_idioma") and p["x_idioma"] not in ("ES", "OTRO"):
                idioma_de[ref] = p["x_idioma"]
        fila_de[p["id"]] = row
        stats["productos"] += 1

    if stats["productos"] < 1000:
        raise SystemExit(f"Solo llegaron {stats['productos']} productos: parece un error. No se publica nada para no borrar el catálogo.")

    # Códigos adicionales → producto principal (si la plantilla tiene varias variantes, la primera)
    por_tmpl = {}
    for p in prods:
        t = p.get("product_tmpl_id")
        if t and p["id"] in fila_de:
            por_tmpl.setdefault(t[0] if isinstance(t, list) else t, p["id"])
    alternos = {}
    refs_activas = {r[1] for r in rows if r[1]}
    for code, kind, rid in multi:
        pid = rid if kind == "product.product" else por_tmpl.get(rid)
        row = fila_de.get(pid)
        if row and code not in seen and code != row[0] and code not in refs_activas:
            alternos[code] = row
        elif row and code in refs_activas:
            stats["alterno_choca_con_referencia"] += 1
    if multi:
        print(f"  {len(alternos):,} códigos adicionales enlazados a su libro principal")

    version = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
    write_checador(os.path.join(a.out, "checador"), rows, version, alternos)
    try:
        write_extra(os.path.join(a.out, "checador"), extras, version)
    except Exception as e:  # si falla, lo demás se publica igual
        print("  Aviso: no se pudieron publicar serie, tomo y edad para el checador.", e)
    try:
        if sub_de:
            write_subtemas(o, os.path.join(a.out, "checador"), sub_de, idioma_de, version)
    except (Exception, SystemExit) as e:  # si falla, lo demás se publica igual
        print("  Aviso: no se pudieron publicar los subtemas para el checador.", e)
    try:
        refs_meta = write_fichas(o, pf, os.path.join(a.out, "checador"), version)
        write_extra(os.path.join(a.out, "checador"), extras, version, refs_meta)
    except Exception as e:  # si falla, lo demás se publica igual
        print("  Aviso: no se pudieron publicar portada y sinopsis para el checador.", e)
    write_inventario(os.path.join(a.out, "inventario"), prods, locations, version, alternos)
    try:
        write_categorias(o, os.path.join(a.out, "recepcion"), cats, version)
    except Exception as e:  # si falla, lo demás se publica igual
        print("  Aviso: no se pudieron publicar las categorías para Recepción de facturas.", e)
    if inactivos is not None:
        activos_c = {r[0] for r in rows if r[0]}
        activos_r = {r[1] for r in rows if r[1]}
        inac = []
        for p in inactivos:
            c = re.sub(r"\D", "", str(p.get("barcode") or ""))
            r = clean(p.get("default_code") or "")
            if (c and c in activos_c) or (r and r in activos_r) or not (c or r):
                continue  # si hay una versión activa del mismo producto, manda la activa
            inac.append([c, r, clean(p.get("name") or "")])
        dump(os.path.join(a.out, "pedidos", "inactivos.json"), {"v": version, "p": inac})
        print(f"  {len(inac):,} productos archivados para el revisor de pedidos")
    try:  # productos liquidados en el sistema anterior: aviso en el revisor de pedidos
        liq = o.search_read_all("product.template", [["product_tag_ids.name", "=", "Liquidado (sistema anterior)"], ["active", "in", [True, False]]],
                                ["barcode", "default_code"])
        lc = sorted({re.sub(r"\D", "", str(x.get("barcode") or "")) for x in liq} - {""})
        lr = sorted({clean(x.get("default_code") or "") for x in liq} - {""})
        dump(os.path.join(a.out, "pedidos", "liquidados.json"), {"v": version, "c": lc, "r": lr})
        print(f"  {len(liq):,} productos liquidados en el sistema anterior para el revisor de pedidos")
    except Exception as e:
        print("  Aviso: no se pudo publicar la lista de liquidados en el sistema anterior.", e)
    with open(os.path.join(a.out, "ultima-sincronizacion.json"), "w", encoding="utf-8") as f:
        json.dump({"fecha_utc": version, "productos": stats["productos"], "en_bazar": stats["en_bazar"],
                   "ubicaciones": len(locations) if locations else None, "modo_api": o.mode}, f, ensure_ascii=False, indent=1)
    print("\nCategorías de bazar encontradas:")
    for c, n in por_cat.most_common():
        print(f"  {n:6,}  {c}")
    if not por_cat:
        print("  (ninguna: revisa que la categoría diga 'BAZAR 60%' o similar)")
    print("Ejemplos de cálculo:")
    for pct in sorted(ejemplos):
        for e in ejemplos[pct]:
            print("  " + e)
    print(f"\nListo: {stats['productos']:,} productos, {stats['en_bazar']:,} en bazar"
          + (f", {len(locations)} ubicaciones" if locations else "") + f". Omitidos: {dict((k, v) for k, v in stats.items() if k not in ('productos', 'en_bazar'))}")


def key2(s):
    return s[-2:].zfill(2)


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def leer_multibarcodes(o, cfg):
    """Busca la lista de códigos adicionales ("Multi barcodes") del producto.
    Devuelve [(código, "product.product" | "product.template", id)]. Si no existe, devuelve []."""
    try:
        modelo, campo_cod, campo_prod = cfg.get("multibarcode_modelo"), cfg.get("multibarcode_campo"), cfg.get("multibarcode_producto")
        if not modelo:
            for base in ("product.template", "product.product"):
                fg = o.call(base, "fields_get", [], {"attributes": ["string", "type", "relation"]})
                for n, f in fg.items():
                    etiqueta = norm(f.get("string")) + " " + n.upper().replace("_", " ")
                    if f.get("type") in ("one2many", "many2many") and "BARCODE" in etiqueta and f.get("relation") not in (None, "", base):
                        modelo = f["relation"]
                        break
                if modelo:
                    break
        if not modelo:
            print("  No se encontró la lista de códigos adicionales; se usan solo los códigos principales.")
            return []
        rf = o.call(modelo, "fields_get", [], {"attributes": ["string", "type", "relation"]})
        if not campo_cod:
            chars = [n for n, f in rf.items() if f.get("type") == "char" and ("BARCODE" in norm(f.get("string")) or "barcode" in n or "CODIGO" in norm(f.get("string")))]
            campo_cod = next((n for n in chars if n in ("barcode", "product_barcode", "multi_barcode", "name")), chars[0] if chars else None)
        # Puede enlazar al producto, a la plantilla o a ambos: se leen todos y se usa el que tenga dato
        if campo_prod:
            enlaces = [campo_prod]
        else:
            enlaces = sorted((n for n, f in rf.items() if f.get("type") == "many2one" and f.get("relation") in ("product.product", "product.template")),
                             key=lambda n: rf[n]["relation"] != "product.product")
        if not (campo_cod and enlaces):
            print(f"  La lista de códigos adicionales ({modelo}) no tiene los campos esperados; se omite.")
            return []
        regs = o.search_read_all(modelo, [], [campo_cod] + enlaces)
        out, por_campo, sin_enlace = [], collections.Counter(), 0
        for r in regs:
            code = re.sub(r"\D", "", str(r.get(campo_cod) or ""))
            if not code:
                continue
            for n in enlaces:
                prod = r.get(n)
                if prod:
                    out.append((code, rf[n]["relation"], prod[0] if isinstance(prod, list) else prod))
                    por_campo[n] += 1
                    break
            else:
                sin_enlace += 1
        detalle = ", ".join(f"{n}: {c:,}" for n, c in por_campo.items()) or "ninguno"
        print(f"  {modelo}.{campo_cod}: {len(out):,} códigos adicionales ({detalle}; sin libro: {sin_enlace:,})")
        return out
    except SystemExit as e:
        print("  Aviso: no se pudieron leer los códigos adicionales; se usan solo los principales.", str(e)[:200])
        return []


def write_checador(out, rows, version, alternos=None):
    alternos = alternos or {}
    C, R = collections.defaultdict(dict), collections.defaultdict(dict)
    for r in rows:
        if r[0]:
            C[key2(r[0])][r[0]] = r
        if r[1]:
            R[key2(re.sub(r"\D", "", r[1]) or "00")][r[1]] = r
    # Códigos adicionales: apuntan a la misma ficha del libro principal
    for code, r in alternos.items():
        C[key2(code)].setdefault(code, r)
    # Protección: si los índices salen casi vacíos, algo falló; no se publica para no dañar el checador
    n_cod, n_ref = sum(len(v) for v in C.values()), sum(len(v) for v in R.values())
    con_ref = sum(1 for r in rows if r[1])
    if n_ref < con_ref * 0.9 or n_cod < 1000:
        raise SystemExit(f"Error interno: índice incompleto (códigos {n_cod:,}, referencias {n_ref:,} de {con_ref:,}). No se publica.")
    print(f"  Índices del checador: {n_cod:,} códigos de barras y {n_ref:,} referencias internas")
    for i in range(100):
        k = f"{i:02d}"
        dump(f"{out}/c/{k}.json", C.get(k, {}))
        dump(f"{out}/r/{k}.json", R.get(k, {}))
    dump(f"{out}/bazar.json", {"v": version, "total": len(rows), "bz": [r for r in rows if len(r) > 7]})

    def dic(i):
        c = collections.Counter(r[i] for r in rows)
        vals = [v for v, _ in c.most_common()]
        return vals, {v: j for j, v in enumerate(vals)}
    A, Ai = dic(3)
    E, Ei = dic(4)
    T, Ti = dic(6)
    comp = [[r[0], r[1], r[2], Ai[r[3]], Ei[r[4]], r[5], Ti[r[6]]] + r[7:] for r in rows]
    idx = {id(r): i for i, r in enumerate(rows)}
    x = {code: idx[id(r)] for code, r in alternos.items() if id(r) in idx}
    dump(f"{out}/catalogo.json", {"v": version, "a": A, "e": E, "t": T, "p": comp, "x": x})


def write_fichas(o, pf, out, version):
    """Portada y sinopsis (pestaña Metadatos), páginas, año, formato e idioma de los libros con existencia,
    en partes por PLU (checador/s/NN.json): {PLU: [portada, sinopsis, páginas, año, formato, idioma]}. El checador solo baja la parte de un libro cuando tocan «Ver portada y sinopsis»."""
    from existencias import META, limpiar_sinopsis
    campos = {k: META[k][0] for k in ("meta_portada", "meta_sinopsis", "meta_paginas") if META[k][0] in pf}
    if not campos:
        print("  Portada y sinopsis: no se encontraron los campos de Metadatos.")
        return []
    dom = [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["qty_available", ">", 0], ["default_code", "!=", False]]
    ps = o.search_read_all("product.product", dom, ["default_code"] + list(campos.values())
                           + [x for x in ("x_paginas", "x_anio", "x_formato", "x_idioma") if x in pf])
    anio_max = time.gmtime().tm_year + 1
    S, refs, n_por, n_sin = collections.defaultdict(dict), [], 0, 0
    for p in ps:
        ref = clean(p.get("default_code") or "")
        por = as_text(p.get(campos.get("meta_portada", ""))).strip() if "meta_portada" in campos else ""
        if not por.lower().startswith("https://"):
            por = ""
        sin = limpiar_sinopsis(as_text(p.get(campos["meta_sinopsis"]))) if "meta_sinopsis" in campos else ""
        if len(sin) < 40:
            sin = ""                                   # textos sueltos ("Sin sinopsis", ".") no sirven
        if len(sin) > 1400:
            sin = sin[:1400].rsplit(" ", 1)[0] + "…"
        pag = re.sub(r"\D", "", as_text(p.get(campos.get("meta_paginas", ""))) if "meta_paginas" in campos else "")
        pag = int(p.get("x_paginas") or 0) or int(pag or 0)      # primero el dato interno; si falta, Metadatos
        pag = pag if 8 <= pag <= 5000 else 0
        anio = int(p.get("x_anio") or 0)
        anio = anio if 1900 <= anio <= anio_max else 0
        if not ref or not (por or sin):
            continue
        S[key2(re.sub(r"\D", "", ref) or "00")][ref] = [por, sin, pag, anio, p.get("x_formato") or "", p.get("x_idioma") or ""]
        refs.append(ref)
        n_por += bool(por); n_sin += bool(sin)
    for i in range(100):
        k = f"{i:02d}"
        dump(f"{out}/s/{k}.json", S.get(k, {}))
    print(f"  Portada y sinopsis: {len(refs):,} libros con existencia ({n_por:,} con portada, {n_sin:,} con sinopsis)")
    return refs


def write_extra(out, extras, version, refs_meta=None):
    """Serie, tomo y edad recomendada para el checador: {"s": [series], "k": {PLU: [n.º de serie o -1, tomo, edad o -1]}}.
    Va en un archivo aparte para no cambiar la forma de las filas del catálogo, que leen otras páginas."""
    c = collections.Counter(v[0] for v in extras.values() if v[0])
    S = [v for v, _ in c.most_common()]
    Si = {v: j for j, v in enumerate(S)}
    dump(f"{out}/extra.json", {"v": version, "s": S, "k": {ref: [Si.get(v[0], -1), v[1], v[2]] for ref, v in extras.items()},
                               "m": ",".join(sorted(refs_meta or []))})   # PLU con portada o sinopsis
    print(f"  Serie, tomo y edad: {len(extras):,} productos, {len(S):,} series")


def write_subtemas(o, out, sub_de, idioma_de, version):
    """Subtemas para el checador: {"t": [[nombre, "PLU,PLU,…"]], "i": {idioma: "PLU,PLU,…"}}.
    Va por subtema (y no por libro) para que el archivo pese poco. Solo se listan los idiomas distintos del español."""
    nombres = {s["id"]: clean(s.get("x_name") or "") for s in o.call("x_subtemas", "search_read", [[]], {"fields": ["x_name"]})}
    T, I = collections.defaultdict(list), collections.defaultdict(list)
    for ref, ids in sub_de.items():
        for s in ids:
            if nombres.get(s):
                T[s].append(ref)
    for ref, i in idioma_de.items():
        I[i].append(ref)
    dump(f"{out}/subtemas.json", {"v": version, "t": [[nombres[s], ",".join(T[s])] for s in sorted(T)], "i": {k: ",".join(v) for k, v in sorted(I.items())}})
    print(f"  Subtemas: {len(sub_de):,} libros en {len(T):,} subtemas; {len(idioma_de):,} libros en otro idioma")


def write_categorias(o, out, cats, version):
    """Categoría de cada producto del catálogo (misma posición que catalogo.json) y la lista completa
    de categorías del sistema. Recepción de facturas aprende de aquí para proponer la categoría de lo nuevo."""
    nombres = []
    try:
        nombres = [clean(c["complete_name"]) for c in o.search_read_all("product.category", [], ["complete_name"], order="complete_name") if c.get("complete_name")]
    except SystemExit as e:
        print("  Aviso: no se pudo leer la lista de categorías; se usan las de los productos.", e)
    lista = list(dict.fromkeys(nombres + sorted({clean(c) for c in cats if c})))
    ix = {c: i for i, c in enumerate(lista)}
    dump(f"{out}/categorias.json", {"v": version, "c": lista, "p": [ix.get(clean(c), -1) if c else -1 for c in cats]})
    print(f"  Categorías para Recepción de facturas: {len(lista)} categorías, {sum(1 for c in cats if c):,} productos con categoría")


def write_inventario(out, prods, locations, version, alternos=None):
    C, R = collections.defaultdict(dict), collections.defaultdict(dict)
    for p in prods:
        code = re.sub(r"\D", "", str(p.get("barcode") or ""))
        ref = clean(p.get("default_code") or "")
        if not code and not ref:
            continue
        name = clean(p.get("name") or "")
        if ref and name.startswith(f"[{ref}]"):
            name = name[len(ref) + 2:].strip()
        if code and code not in C[key2(code)]:
            C[key2(code)][code] = [ref, name]
        if ref:
            R[key2(re.sub(r"\D", "", ref) or "00")][ref] = [code, name]
    # Código adicional → [ref, nombre, código principal] (el conteo se suma al producto principal)
    for code, r in (alternos or {}).items():
        if r[1] in R[key2(re.sub(r"\D", "", r[1]) or "00")] or r[0]:
            ref = r[1]
            name = (R[key2(re.sub(r"\D", "", ref) or "00")].get(ref) or [None, r[2]])[1] if ref else r[2]
            C[key2(code)].setdefault(code, [ref, name, r[0]])
    for i in range(100):
        k = f"{i:02d}"
        dump(f"{out}/c/{k}.json", C.get(k, {}))
        dump(f"{out}/r/{k}.json", R.get(k, {}))
    if locations:
        dump(f"{out}/locs.json", {"v": version, "locs": locations})


if __name__ == "__main__":
    main()
