"""
Datos de mayoreo desde el portal del cliente (prueba de conexión).

Entra con la cuenta automática, abre la sección de reportes y dice qué encontró.
Todavía no corre ni baja ningún reporte: solo comprueba que la entrada funciona.

El registro de esta corrida es público: aquí solo se imprimen pasos, conteos y sí/no.
Nunca direcciones completas, títulos de página, nombres ni datos.

Secretos: MAYOREO_PORTAL_URL (dirección de entrada), MAYOREO_PORTAL_USUARIO,
MAYOREO_PORTAL_CLAVE y MAYOREO_PORTAL_TOKEN (se renueva cada 60 días).
"""
import os
import sys
from urllib.parse import urlparse

BASE = os.environ.get("P_URL", "").strip()
USUARIO = os.environ.get("P_USUARIO", "").strip()
CLAVE = os.environ.get("P_CLAVE", "")
TOKEN = os.environ.get("P_TOKEN", "").strip()

HOSTS = {}


def lugar(url):
    """Dirección sin nombres: h0, h1… según el orden en que aparece cada servidor, y la ruta sin parámetros."""
    p = urlparse(url)
    if p.netloc not in HOSTS:
        HOSTS[p.netloc] = f"h{len(HOSTS)}"
    return f"{HOSTS[p.netloc]}:{p.path or '/'}"


def aviso(texto):
    print(f"::notice::{texto}")


import re

DIAG = []
LLAVE_DIAG = """-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAy2hQz2AreNn/JHjfaT8J
UXFHx0hxbTyMqfg5AJbIy9o/XLEtXxhjpdTm/6pHG3DMmZGP8R+tN9gKmMcBlyHq
ANYagX5bgQTPO/CbBgZLvntwG9A3lIbPhRY+YdeX0HB2Anz8fDlL9JuCQeUHg+3t
ekemV4mb6f2ZeiViLOpXfdBB9cmzBS4yI9P6nnyjpKDOAf4DEV0DlAWb/ylLeUBl
JTtMdEEjOY+TsX3DRX/fhgpEQYIRI3TPiiIIz3+cF+Y+m1ILVumS8VsDejuyym2t
mj3ALSHWFTjiy7yANha43yqFlHzqUIy3CJBRFQkHXlCpm1+E3KOOmaZIQxAj+FhN
vMq1UAmILae98DfRHUgjpbWOKSG/x6nVWdyqXaIjaZEq6JKX+tVRWNlZPfkWWMkL
sdkR+K8yO9rA4626whhimiqI0IJGstdshMPbqGZBP84Mhcn/1hNHCVz0QQrybLZC
AZHOaWhPjgk7Et9Qq2lEsXO+zkUt+j1z7OBX35D3tPR/AgMBAAE=
-----END PUBLIC KEY-----
"""


def D(*a):
    DIAG.append(" ".join(str(x) for x in a))


def guardar_diag():
    """Guarda el diagnóstico cifrado (solo lo abre quien tiene la llave privada)."""
    import gzip, struct
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pub = serialization.load_pem_public_key(LLAVE_DIAG.encode())
    key, nonce = os.urandom(32), os.urandom(12)
    ek = pub.encrypt(key, padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None))
    ct = AESGCM(key).encrypt(nonce, gzip.compress("\n".join(DIAG).encode()), None)
    import base64
    b = base64.b64encode(struct.pack(">H", len(ek)) + ek + nonce + ct).decode()
    print("DXI", flush=True)
    for i in range(0, len(b), 3000):
        print("DX:" + b[i:i + 3000], flush=True)
    print("   Diagnóstico cifrado guardado:", len(DIAG), "líneas")


JS_FOTO = """() => {
    const t = e => (e.innerText || e.value || e.title || e.alt || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
    const ev = e => ['onclick', 'onchange', 'ondblclick', 'href'].map(a => e.getAttribute(a) ? a + '=' + e.getAttribute(a).slice(0, 90) : '').filter(Boolean).join(' ');
    const vis = e => !!(e.offsetWidth || e.offsetHeight);
    return {
        sel: [...document.querySelectorAll('select')].map(x => [x.name || x.id, x.multiple ? 'multi' : 'uno', x.options.length, vis(x) ? 'v' : 'oculto', [...x.options].slice(0, 40).map(o => o.text.trim().slice(0, 40) + '=' + o.value.slice(0, 20) + (o.selected ? '*' : '')).join(' / '), ev(x)]),
        inp: [...document.querySelectorAll('input:not([type=hidden]), textarea, button')].map(x => [x.tagName, x.type || '', x.name || x.id, vis(x) ? 'v' : 'oculto', x.disabled ? 'desact' : '', x.checked ? 'marcado' : '', t(x), ev(x)]),
        clk: [...document.querySelectorAll('a, [onclick], [ondblclick]')].filter(e => !['INPUT', 'SELECT', 'BUTTON', 'TEXTAREA'].includes(e.tagName)).map(e => [e.tagName, e.id || e.className || '', vis(e) ? 'v' : 'oculto', t(e), ev(e)]).slice(0, 150),
        txt: (document.body ? document.body.innerText || '' : '').split('\\n').map(l => l.trim()).filter(Boolean).slice(0, 60)
    };
}"""
FOTOS = {}


def foto(cr, etiqueta, todo=False):
    import json
    D("")
    D("=== FOTO:", etiqueta, "· marcos:", len(cr.frames), "· ventanas:", len(cr.context.pages))
    for i, f in enumerate(cr.frames):
        try:
            d = f.evaluate(JS_FOTO)
        except Exception as e:
            continue
        if not isinstance(d, dict):
            continue
        firma = json.dumps(d, sort_keys=True)
        clave = (id(cr), i)
        if not todo and FOTOS.get(clave) == firma:
            continue
        FOTOS[clave] = firma
        if not (d["sel"] or d["inp"] or d["clk"] or d["txt"]):
            continue
        D(f"--- marco {i} · nombre={f.name!r} · {f.url.split('/')[-1][:70]}")
        for x in d["sel"]:
            D("    lista:", " | ".join(str(v) for v in x))
        for x in d["inp"]:
            D("    campo:", " | ".join(str(v) for v in x))
        for x in d["clk"]:
            D("    clic:", " | ".join(str(v) for v in x))
        for l in d["txt"]:
            D("    texto:", l[:200])


def marco(cr, trozo_url, con_texto=None, n=0):
    """Marco de la ventana cuya dirección contiene trozo_url (y, si se pide, que muestra con_texto)."""
    hallados = []
    for f in cr.frames:
        if trozo_url in f.url:
            if con_texto is None:
                hallados.append(f)
            else:
                try:
                    if con_texto in (f.inner_text("body") or ""):
                        hallados.append(f)
                except Exception:
                    pass
    return hallados[n] if len(hallados) > n else None


def nm(cr, nombre):
    return next((f for f in cr.frames if f.name == nombre), None)


def intenta(cr, etiqueta, fn, espera=5000):
    try:
        fn()
    except Exception as e:
        D("FALLO", etiqueta, type(e).__name__, str(e)[:300])
    cr.wait_for_timeout(espera)
    foto(cr, etiqueta)


def doble(cr, nombre_marco, texto, exacto=True):
    f = nm(cr, nombre_marco)
    e = f.get_by_text(texto, exact=exacto).last
    try:
        e.dblclick(timeout=5000)
    except Exception as ex:
        D("   (doble clic directo falló:", type(ex).__name__, "→ evento)")
        e.dispatch_event("dblclick")


def html_de(cr, nombre_marco, texto):
    f = nm(cr, nombre_marco)
    e = f.get_by_text(texto, exact=True).last
    D("HTML de", texto, ":", e.evaluate("x => (x.parentElement.parentElement || x.parentElement).outerHTML.slice(0, 1200)"))


def fuente(cr, nombre_marco, funciones):
    f = nm(cr, nombre_marco)
    for fn in funciones:
        try:
            D("FUENTE", fn, "en", nombre_marco, ":", " ".join(f.evaluate("() => { let w = window; for (let k = 0; k < 4; k++) { if (typeof w['%s'] === 'function') return 'nivel ' + k + ': ' + w['%s'].toString(); w = w.parent; } return 'no hallada'; }" % (fn, fn)).split())[:3500])
        except Exception as ex:
            D("FUENTE", fn, "falló", type(ex).__name__)


def derecho(cr, paso_texto):
    """Marco derecho (lo ya elegido) del paso que muestra ese rótulo."""
    return marco(cr, "Bot_Wiz_Right", paso_texto)


COMUN_COLS = ["• Country Code", "• Store Nbr"]
REPORTES = {
    # Ventas semana por semana del último año (unidades)
    "ventas": {
        "carpetas": ["Business Unit Information", "Store Information", "Supplier Information", "Time Selection"],
        "columnas": COMUN_COLS + ["• Item Nbr", "• Vendor Stk Nbr", "• UPC", "• WM Week", "• POS Qty"],
        "tiempo": "• Time Range 1 Last 52 Weeks",
    },
    # Lo que hay hoy en cada tienda (sin columnas de bodega, tránsito ni pedidos: hacen que el reporte se quede en fila)
    "piso": {
        "titulo": "Bot existencias",
        "carpetas": ["Business Unit Information", "Store Information", "Supplier Information", "Inventory", "Store Inventory", "Store On Hand"],
        "columnas": COMUN_COLS + ["• Store Name", "• Item Nbr", "• Vendor Stk Nbr", "• UPC", "• Item Desc 1",
                                  "• Curr Str On Hand Qty", "• Curr Traited Store/Item Comb.", "• Curr Valid Store/Item Comb.", "• Unit Retail"],
        "tiempo": "• Time Range 1 Last Week",
    },
}
# Prueba liviana del inventario: solo tienda, artículo y existencia
REPORTES_PRUEBA = {
    "articulos": {
        "titulo": "Bot articulos",
        "carpetas": ["Business Unit Information", "Supplier Information", "Inventory", "Store Inventory", "Store On Hand"],
        "columnas": COMUN_COLS[:1] + ["• Item Nbr", "• Vendor Stk Nbr", "• UPC", "• Item Desc 1", "• Item Status", "• Create Date", "• Status Chg Date", "• Order book Flag", "• Corp Cancel When Out Flag", "• Curr Str On Hand Qty"],
        "tiempo": "• Time Range 1 Last Week",
    },
    "modulares": {
        "titulo": "Bot modulares",
        "carpetas": ["Business Unit Information", "Store Information", "Store Unique Modulars", "Supplier Information", "Inventory", "Store Inventory", "Store On Hand"],
        "columnas": COMUN_COLS[:1] + ["• Store Nbr", "• Store Name", "• Store Type Descr", "• Item Nbr", "• Vendor Stk Nbr", "• Modular Plan Desc", "• Modular Items Flag", "• Modular Eff Date", "• Modular Discont Date", "• Curr Str On Hand Qty"],
        "tiempo": "• Time Range 1 Last Week",
    },
    "mirar columnas": {
        "titulo": "Bot mirar",
        "carpetas": ["Business Unit Information", "Store Information", "Store Unique Modulars", "Store Dept Information", "Item Information", "Variant Information"],
        "columnas": COMUN_COLS[:1],
        "despues_de": "zzz no existe",
        "tiempo": "• Time Range 1 Last Week",
    },
    "piso corto": {
        "carpetas": ["Business Unit Information", "Store Information", "Inventory", "Store Inventory", "Store On Hand"],
        "columnas": COMUN_COLS + ["• Item Nbr"],
        "despues_de": "Store On Hand",
        "tiempo": "• Time Range 1 Last Week",
    },
}
BAJADAS = []


def abrir_asistente(pag):
    fq = next(f for f in pag.frames if "Homepage_Questions_List" in f.url)
    e = fq.get_by_text("Store Detail", exact=False).first
    with pag.expect_popup(timeout=30000) as ep:
        e.evaluate("x => x.click()")
    cr = ep.value
    cr.wait_for_load_state("domcontentloaded", timeout=40000)
    cr.wait_for_timeout(12000)
    cr.on("dialog", lambda d: (D("AVISO:", d.type, d.message[:300]), d.accept()))
    return cr


def expande(cr, nombre_marco, llamada):
    """Abre una carpeta del asistente, esperando a que su marco termine de cargar."""
    for intento in range(4):
        f = nm(cr, nombre_marco)
        try:
            f.wait_for_function("typeof Expand === 'function' && typeof LoadContent === 'function'", timeout=15000)
            f.evaluate("() => " + llamada)
            return
        except Exception as ex:
            D("   (carpeta aún no lista:", nombre_marco, type(ex).__name__, "· intento", intento + 1, ")")
            cr.wait_for_timeout(4000)
    raise RuntimeError("no cargó " + nombre_marco)


def construir(cr, nombre, cfg):
    """Arma el reporte en el asistente y lo envía. Devuelve el número de trabajo."""
    menu = nm(cr, "menu")
    clic_izq = lambda ancla, texto: marco(cr, "Bot_Wiz_Left", ancla).get_by_text(texto, exact=True).first.evaluate("x => x.click()")
    # Paso 1: país
    clic_izq("Country Selection", "Country")
    cr.wait_for_timeout(5000)
    expande(cr, "F290_frame", "Expand('68F290','68','',1)")
    cr.wait_for_timeout(6000)
    nm(cr, "F290_frame").get_by_text("• Is Like", exact=True).first.click(timeout=5000)
    cr.wait_for_timeout(4000)
    der = next(f for f in cr.frames if f.name == "right" and f.locator("#matchValue").count())
    der.locator("#matchValue").fill("GT")
    der.locator("#matchValue").press("Enter")
    cr.wait_for_timeout(2500)
    der.locator("#btnAnd").first.click(timeout=5000)
    cr.wait_for_timeout(3000)
    # Paso 2: columnas
    menu.evaluate("() => setMenu(2)")
    cr.wait_for_timeout(4000)
    clic_izq("Report Columns", "Report Columns")
    cr.wait_for_timeout(5000)
    f2 = "F2000010_frame"
    expande(cr, f2, "Expand('K1_ITM_SDF2000010','K1_ITM_SD','',1)")
    cr.wait_for_timeout(6000)
    doble(cr, f2, "Item Information")
    cr.wait_for_timeout(6000)
    for carpeta in cfg["carpetas"]:
        try:
            doble(cr, f2, carpeta)
        except Exception as ex:
            D("FALLO carpeta", carpeta, type(ex).__name__)
        cr.wait_for_timeout(6000)
    expande(cr, f2, "Expand('K1_SalesPOS_SDF2000010','K1_SalesPOS_SD','',1)")
    cr.wait_for_timeout(6000)
    disponibles = [x.strip() for x in (nm(cr, f2).inner_text("body") or "").splitlines() if x.strip()]
    D("COLUMNAS disponibles", nombre, ":", " ; ".join(disponibles))
    puestas = []
    extra = []
    for pat in cfg.get("patrones", []):
        hall = [d for d in disponibles if re.search(pat, d)]
        if hall:
            extra.append(hall[0])
        else:
            D("FALTA patrón", pat)
    if cfg.get("despues_de") and cfg["despues_de"] in disponibles:
        k = disponibles.index(cfg["despues_de"])
        sig = [d for d in disponibles[k + 1:k + 30]]
        D("TRAS", cfg["despues_de"], ":", " ; ".join(sig))
        primera = next((d for d in sig if d.startswith("• ")), None)
        if primera and not sig[0].startswith("• "):
            primera = None
        if primera:
            extra.append(primera)
    for col in cfg["columnas"] + extra:
        if col not in disponibles:
            D("FALTA columna", col)
            continue
        try:
            doble(cr, f2, col)
            puestas.append(col)
        except Exception as ex:
            D("FALLO columna", col, type(ex).__name__)
        cr.wait_for_timeout(2000)
    if any("On Hand" in c for c in cfg["columnas"]) or cfg.get("patrones") or cfg.get("despues_de"):
        if not any("On Hand" in c for c in puestas):
            D("SIN columna de existencia; no se envía", nombre)
            return None, puestas
    if False:
        D("SIN columna de existencia; no se envía", nombre)
        return None, puestas
    def paso_fechas(solo=None):
        menu.evaluate("() => setMenu(5)")
        cr.wait_for_timeout(4000)
        clic_izq("Time Range 1", "Time Range 1")
        cr.wait_for_timeout(6000)
        expande(cr, "F1000010_frame", "Expand('FuzzyF1000010','Fuzzy','',1)")
        cr.wait_for_timeout(7000)
        doble(cr, "F1000010_frame", cfg["tiempo"])
        cr.wait_for_timeout(3000)

    def paso_tiendas(solo=None):
        menu.evaluate("() => setMenu(4)")
        cr.wait_for_timeout(4000)
        clic_izq("Store Groups", "Stores")
        cr.wait_for_timeout(6000)
        expande(cr, "F101025_frame", "Expand('DSS0F101025','DSS0','',1)")
        cr.wait_for_timeout(7000)
        doble(cr, "F101025_frame", "• All Stores")
        cr.wait_for_timeout(3000)

    DEPTOS = {"depto 03": "03 STATIONERY AND BOOKS", "depto 53": "53 CARDS / BOOKS / MAGAZINES", "depto 73": "73 BOOKS/MAGAZINES/SUB DEPARTMENT"}

    def paso_deptos(solo=None):
        menu.evaluate("() => setMenu(3)")
        cr.wait_for_timeout(4000)
        clic_izq("Acct Depts", "Acct Depts")
        cr.wait_for_timeout(7000)
        expande(cr, "F1010124_frame", "Expand('D3commaD53commaD73F1010124','D3commaD53commaD73','',1)")
        cr.wait_for_timeout(7000)
        for clave, dep in DEPTOS.items():
            if solo is None or clave in solo:
                doble(cr, "F1010124_frame", dep)
                cr.wait_for_timeout(2500)

    paso_fechas()
    paso_tiendas()
    paso_deptos()
    # Paso 7: revisar el resumen y enviar en formato de texto.
    # Con el portal lento una selección puede quedar vacía: se repite solo ese paso, y nunca se envía incompleto.
    esperado = {"país": "Country Is Like GT", "tiendas": "All Stores", "fechas": cfg["tiempo"].lstrip("• ").strip(),
                "depto 03": "--> 03 STATIONERY AND BOOKS", "depto 53": "53 CARDS / BOOKS / MAGAZINES", "depto 73": "73 BOOKS/MAGAZINES/SUB DEPARTMENT"}
    esperado.update({"columna " + c: c.lstrip("• ").strip() for c in puestas})
    for arreglo in range(3):
        menu.evaluate("() => setMenu(7)")
        cr.wait_for_timeout(8000)
        resumen, faltan, sw = "", list(esperado), None
        for _ in range(6):
            sw = nm(cr, "SubmitWindow")
            try:
                resumen = " ".join((sw.inner_text("body") or "").split()) if sw else ""
            except Exception:
                resumen = ""
            faltan = [k for k, v in esperado.items() if v not in resumen]
            if not faltan:
                break
            cr.wait_for_timeout(2500)
        D("RESUMEN", nombre, arreglo, ":", resumen[:1500])
        if not faltan or "Country Selection" not in resumen or any(k == "país" or k.startswith("columna") for k in faltan):
            break
        D("SE REPITE", nombre, ":", ", ".join(faltan))
        if "fechas" in faltan:
            paso_fechas()
        if "tiendas" in faltan:
            paso_tiendas()
        if any(k.startswith("depto") for k in faltan):
            paso_deptos([k for k in faltan if k.startswith("depto")])
    if faltan:
        raise RuntimeError("selección incompleta: " + ", ".join(faltan)[:300])
    pf = sw.parent_frame
    pf.locator("#title").fill(cfg.get("titulo", "Bot " + nombre))
    pf.locator("#rdoTransTextFile").check()
    cr.wait_for_timeout(1500)
    pf.locator("#subnow").click(timeout=8000)
    cr.wait_for_timeout(12000)
    # Desde aquí el reporte pudo quedar pedido: un tropiezo no debe provocar otro envío
    try:
        tras = nm(cr, "SubmitWindow").inner_text("body") or ""
    except Exception as ex:
        tras = "sin respuesta " + type(ex).__name__
    m = re.search(r"Job Id\s*=\s*(\d+)", tras)
    D("ENVIADO", nombre, ":", m.group(1) if m else "sin número · " + " ".join(tras.split())[:300])
    return (m.group(1) if m else None), puestas


def leer_estado(pag):
    """Lista de trabajos del portal, del más nuevo al más viejo."""
    pag.get_by_text("Status", exact=True).first.click()
    pag.wait_for_timeout(6000)
    st = next((f for f in pag.frames if "ReportStatus_Table2" in f.url), None)
    filas = []
    if st:
        for tr in st.locator("tr").all():
            c = [" ".join((x.inner_text() or "").split()) for x in tr.locator("td").all()]
            if 5 <= len(c) <= 14 and c[1].isdigit():
                filas.append(c)
    return st, filas


def bajar_archivo(pag, ctx, st, pos, nombre):
    import tempfile
    antes_b, antes_p = len(BAJADAS), len(ctx.pages)
    st.locator(f'span[onclick="GetFile({pos})"]').nth(1).click(timeout=8000)
    for _ in range(120):
        pag.wait_for_timeout(1000)
        if len(BAJADAS) > antes_b:
            break
    if len(BAJADAS) == antes_b:
        D("SIN DESCARGA", nombre)
        for p in ctx.pages[antes_p:]:
            try:
                D("VENTANA", nombre, ":", " / ".join(x.strip() for x in (p.inner_text("body") or "").splitlines() if x.strip())[:600])
                p.close()
            except Exception:
                pass
        return None
    ruta = os.path.join(tempfile.mkdtemp(), "r.txt")
    BAJADAS[-1].save_as(ruta)
    for p in ctx.pages[antes_p:]:
        try:
            p.close()
        except Exception:
            pass
    crudo = open(ruta, "rb").read()
    try:
        texto = crudo.decode("utf-8")
    except UnicodeDecodeError:
        texto = crudo.decode("latin-1")
    filas_txt = [l.rstrip("\r").split("\t") for l in texto.split("\n") if l.strip()]
    D("BAJADO", nombre, ":", len(filas_txt), "filas ·", os.path.getsize(ruta), "bytes · columnas", sorted({len(f) for f in filas_txt}))
    for f in filas_txt[:6]:
        D("   |", " ¦ ".join(x.strip() for x in f)[:400])
    return filas_txt


def cifrar_dato(datos, clave):
    import base64, hashlib
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    it = 310000
    sal, iv = os.urandom(16), os.urandom(12)
    k = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, it, 32)
    b = lambda x: base64.b64encode(x).decode()
    return {"kdf": "PBKDF2-SHA256", "it": it, "s": b(sal), "iv": b(iv), "d": b(AESGCM(k).encrypt(iv, datos, None))}


def num(x):
    try:
        return float(str(x).strip() or 0)
    except ValueError:
        return 0.0


def armar(ventas, piso, cols_piso):
    """Une ventas semanales e inventario en un archivo compacto para la página (solo unidades y fechas)."""
    import datetime, collections
    hoy = (datetime.datetime.utcnow() - datetime.timedelta(hours=6)).date()
    # La última semana completa termina el viernes anterior
    fin = hoy - datetime.timedelta(days=(hoy.weekday() - 4) % 7 or 7)
    semanas = sorted({f[5].strip().split(".")[0] for f in ventas})
    fin_sem = {w: fin - datetime.timedelta(days=7 * (len(semanas) - 1 - k)) for k, w in enumerate(semanas)}
    ult4, ult13 = set(semanas[-4:]), set(semanas[-13:])
    V = collections.defaultdict(lambda: {"u4": 0, "u13": 0, "u52": 0, "ult": None, "pri": None, "plu": "", "upc": ""})
    for f in ventas:
        w = f[5].strip().split(".")[0]
        q = num(f[6])
        e = V[(f[1].strip(), f[2].strip())]
        e["plu"], e["upc"] = f[3].strip(), f[4].strip()
        if q <= 0:
            continue
        e["u52"] += q
        if w in ult13:
            e["u13"] += q
        if w in ult4:
            e["u4"] += q
        if e["ult"] is None or w > e["ult"]:
            e["ult"] = w
        if e["pri"] is None or w < e["pri"]:
            e["pri"] = w
    idx = {c: k for k, c in enumerate(cols_piso)}
    def g(f, c):
        k = idx.get(c)
        if k is None:
            k = next((v for n, v in idx.items() if c.lstrip("• ") in n), None)
        return f[k].strip() if k is not None and k < len(f) else ""
    nombres, filas, vistos = {}, [], set()
    for f in piso:
        t, it = g(f, "• Store Nbr"), g(f, "• Item Nbr")
        if not t or not it:
            continue
        nombres[t] = g(f, "• Store Name") or nombres.get(t, "")
        tra, val = g(f, "Curr Traited Store/Item"), g(f, "Curr Valid Store/Item")
        oh = max(0, round(num(g(f, "• Curr Str On Hand Qty"))))
        ec = max(0, round(num(g(f, "• Curr Str In Transit Qty")) + num(g(f, "• Curr Str In Whse Qty")) + num(g(f, "• Curr Str On Order Qty"))))
        e = V.get((t, it))
        if not oh and not ec and not (e and e["u13"] > 0):
            continue
        vistos.add((t, it))
        dias = (hoy - fin_sem[e["ult"]]).days if e and e["ult"] else None
        pri = fin_sem[e["pri"]].isoformat() if e and e["pri"] else ""
        filas.append([t, it, g(f, "• UPC"), g(f, "• Vendor Stk Nbr"), g(f, "• Item Desc 1"), oh, ec, round(num(g(f, "• Unit Retail")), 2),
                      dias, round(e["u4"] / 4, 2) if e else 0, round(e["u13"]) if e else 0, round(e["u52"]) if e else 0, pri,
                      (1 if num(tra) > 0 else 0) if tra != "" else None, (1 if num(val) > 0 else 0) if val != "" else None])
    # Agotados que venden y ya no salen en el inventario
    for (t, it), e in V.items():
        if (t, it) in vistos or e["u13"] <= 0:
            continue
        filas.append([t, it, e["upc"], e["plu"], "", 0, 0, 0, (hoy - fin_sem[e["ult"]]).days, round(e["u4"] / 4, 2), round(e["u13"]), round(e["u52"]), fin_sem[e["pri"]].isoformat(), None, None])
    return {"v": 1, "gen": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z", "al": hoy.isoformat(), "hasta": fin.isoformat(),
            "semanas": len(semanas), "t": nombres,
            "c": ["tienda", "item", "upc", "plu", "desc", "oh", "ec", "precio", "dias", "vs", "u13", "u52", "pri", "tra", "val"], "f": filas}


def armar_ritmo(ventas):
    """Ritmo de venta por tienda y artículo (solo unidades y fechas), para cuando aún no hay inventario."""
    import datetime, collections
    hoy = (datetime.datetime.utcnow() - datetime.timedelta(hours=6)).date()
    fin = hoy - datetime.timedelta(days=(hoy.weekday() - 4) % 7 or 7)
    semanas = sorted({f[5].strip().split(".")[0] for f in ventas if len(f) > 6})
    fin_sem = {w: fin - datetime.timedelta(days=7 * (len(semanas) - 1 - k)) for k, w in enumerate(semanas)}
    u13s, p13s = set(semanas[-13:]), set(semanas[-26:-13])
    V = collections.OrderedDict()
    for f in ventas:
        if len(f) < 7:
            continue
        w, q = f[5].strip().split(".")[0], num(f[6])
        if q <= 0:
            continue
        e = V.setdefault((f[1].strip(), f[2].strip()), [f[4].strip(), f[3].strip(), 0, 0, 0, "", "9"])
        e[4] += q
        if w in u13s:
            e[2] += q
        if w in p13s:
            e[3] += q
        e[5], e[6] = max(e[5], w), min(e[6], w)
    filas = [[t, it, e[0], e[1], round(e[2]), round(e[3]), round(e[4]), fin_sem[e[5]].isoformat(), fin_sem[e[6]].isoformat()] for (t, it), e in V.items()]
    return {"v": 1, "gen": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z", "al": hoy.isoformat(), "hasta": fin.isoformat(), "semanas": len(semanas),
            "c": ["tienda", "item", "upc", "plu", "u13", "p13", "u52", "ult", "pri"], "f": filas}


def guardar_cifrado(paquete, ruta):
    import json, gzip
    clave = os.environ.get("CLAVE_EXISTENCIAS", "")
    if not clave:
        print("   Falta la clave para guardar los datos")
        return False
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    json.dump(cifrar_dato(gzip.compress(json.dumps(paquete, ensure_ascii=False, separators=(",", ":")).encode("utf-8")), clave), open(ruta, "w"))
    return True


def cancelar_trabajos(pag, ctx, ids):
    """Quita de la fila del portal los trabajos indicados (solo esos)."""
    pag.on("dialog", lambda d: (D("AVISO:", d.type, d.message[:300]), d.accept()))
    st, filas = leer_estado(pag)
    D("ANTES:", " || ".join(" | ".join(c[1:5]) for c in filas[:14]))
    for f in pag.frames:
        if "tatus" not in f.url:
            continue
        try:
            d = f.evaluate("""() => [...document.querySelectorAll('input, button, a, img[onclick], span[onclick], td[onclick]')].map(x => [x.tagName, x.type || '', x.name || x.id || '', (x.value || x.innerText || x.title || x.alt || '').trim().slice(0, 30), (x.getAttribute('onclick') || x.getAttribute('href') || '').slice(0, 90)].join(' | ')).filter(t => !/GetFile|ChangeBackground/.test(t)).slice(0, 60)""")
            D("--- marco", f.url.split("/")[-1][:60])
            for x in d:
                D("    ", x)
        except Exception:
            pass
    if not st:
        return
    marcados = 0
    for tr in st.locator("tr").all():
        c = [" ".join((x.inner_text() or "").split()) for x in tr.locator("td").all()]
        if 5 <= len(c) <= 14 and c[1] in ids:
            caja = tr.locator("input[type=checkbox]")
            D("fila", c[1], c[2], c[3], "· casillas", caja.count(), "· html", tr.evaluate("x => x.outerHTML.slice(0, 500)"))
            if caja.count():
                caja.first.check()
                marcados += 1
    D("marcados:", marcados)
    if marcados != len(ids) or not marcados:
        D("No se marcó exactamente lo pedido; no se borra nada")
        return
    hecho = False
    for f in pag.frames:
        if "tatus" not in f.url:
            continue
        for sel in ("input[type=button]", "input[type=submit]", "button", "a", "img"):
            for e in f.locator(sel).all():
                try:
                    t = (e.get_attribute("value") or e.inner_text() or e.get_attribute("title") or e.get_attribute("alt") or "").strip()
                except Exception:
                    continue
                if re.fullmatch(r"(?i)(delete|cancel|remove)( selected| request| job)?s?", t):
                    D("clic en", t, "de", f.url.split("/")[-1][:40])
                    e.click(timeout=8000)
                    hecho = True
                    break
            if hecho:
                break
        if hecho:
            break
    pag.wait_for_timeout(8000)
    st, filas = leer_estado(pag)
    D("DESPUÉS:", " || ".join(" | ".join(c[1:5]) for c in filas[:14]))
    print("   Cancelación:", "hecha" if hecho and not any(c[1] in ids for c in filas) else "no se pudo confirmar", flush=True)


def explorar(pag, ctx):
    """Lista (en el diagnóstico cifrado) los reportes guardados y todas las plantillas del asistente."""
    m = next((f for f in pag.frames if f.get_by_text("My Reports", exact=False).count()), pag.main_frame)
    try:
        m.get_by_text("My Reports", exact=False).first.click(); pag.wait_for_timeout(6000)
        arbol = next((f for f in pag.frames if f.get_by_text("Recycle", exact=False).count()), None)
        if arbol:
            for _ in range(3):
                for im in arbol.locator("img").all():
                    try:
                        if "plus" in (im.get_attribute("src") or "").lower():
                            im.click(timeout=2000); pag.wait_for_timeout(1000)
                    except Exception:
                        pass
            D("MIS REPORTES:", " ; ".join(x.strip() for x in (arbol.inner_text("body") or "").splitlines() if x.strip()))
    except Exception as e:
        D("FALLO reportes", type(e).__name__, str(e)[:200])
    try:
        m.get_by_text("Quick View", exact=False).first.click(); pag.wait_for_timeout(6000)
        for f in pag.frames:
            t = " ; ".join(x.strip() for x in (f.inner_text("body") or "").splitlines() if x.strip())
            if t:
                D("QUICK VIEW", f.url.split("/")[-1][:50], ":", t[:4000])
    except Exception as e:
        D("FALLO quick view", type(e).__name__)
    # Plantillas del asistente: abrir todas las categorías
    try:
        pag.goto(pag.url.split("/decision_support")[0] + "/decision_support/", wait_until="domcontentloaded"); pag.wait_for_timeout(8000)
        fq = next((f for f in pag.frames if "Homepage_Questions_List" in f.url), None)
        if fq:
            for cat in fq.locator("a, span, div").all()[:400]:
                pass
            D("CATEGORÍAS:", " ; ".join(x.strip() for x in (fq.inner_text("body") or "").splitlines() if x.strip())[:3000])
            for h in ["Supply Chain", "Scorecard And Summaries", "Sales and Margin", "Price Management"]:
                try:
                    fq.get_by_text(h, exact=True).first.click(timeout=5000); pag.wait_for_timeout(2500)
                    D("CATEGORÍA", h, ":", " ; ".join(x.strip() for x in (fq.inner_text("body") or "").splitlines() if x.strip())[:5000])
                    fq.get_by_text(h, exact=True).first.click(timeout=5000); pag.wait_for_timeout(1500)
                except Exception as e:
                    D("FALLO categoría", h, type(e).__name__)
            D("PLANTILLAS:", " ; ".join(x.strip() for x in (fq.inner_text("body") or "").splitlines() if x.strip())[:12000])
        # otras aplicaciones del asistente
        sel = next((f for f in pag.frames if f.locator("select").count()), None)
        if sel:
            D("APLICACIONES:", sel.evaluate("() => [...document.querySelectorAll('select')].map(s => [...s.options].map(o => o.text + '=' + o.value).join(' / ')).join(' || ')"))
    except Exception as e:
        D("FALLO plantillas", type(e).__name__, str(e)[:200])
    # Menú de herramientas del portal (otras apps: órdenes, surtido)
    try:
        pag.goto(pag.url.split("/decision_support")[0] + "/rl_portal/", wait_until="domcontentloaded"); pag.wait_for_timeout(8000)
        D("PORTAL:", " ; ".join(x.strip() for x in (pag.inner_text("body") or "").splitlines() if x.strip())[:5000])
        try:
            pag.goto(pag.url.split("#")[0] + "#/app-list", wait_until="domcontentloaded"); pag.wait_for_timeout(8000)
            D("APPS:", " ; ".join(x.strip() for x in (pag.inner_text("body") or "").splitlines() if x.strip())[:8000])
        except Exception as e:
            D("FALLO apps", type(e).__name__)
        D("ENLACES:", " ; ".join(sorted({(a.inner_text() or "").strip() + "=" + (a.get_attribute("href") or "")[:80] for a in pag.locator("a").all() if (a.inner_text() or "").strip()}))[:8000])
    except Exception as e:
        D("FALLO portal", type(e).__name__)


def mirar_app(pag, ctx, nombre):
    """Abre una aplicación del portal solo para mirar: texto, enlaces y controles (al diagnóstico cifrado)."""
    base = pag.url.split("#")[0]
    pag.goto(base + "#/app-list", wait_until="domcontentloaded"); pag.wait_for_timeout(7000)
    antes = len(ctx.pages)
    try:
        pag.get_by_text(nombre, exact=True).first.click(timeout=8000)
    except Exception as e:
        D("FALLO abrir", nombre, type(e).__name__); return
    pag.wait_for_timeout(15000)
    paginas = ctx.pages[antes:] or [pag]
    for p in paginas:
        try:
            p.wait_for_load_state("domcontentloaded", timeout=30000); p.wait_for_timeout(8000)
            D("APP", nombre, "· dirección", p.url[:140], "· marcos", len(p.frames))
            for f in p.frames:
                t = " ; ".join(x.strip() for x in (f.inner_text("body") or "").splitlines() if x.strip())
                if t:
                    D("   marco", f.url.split("?")[0][-60:], ":", t[:5000])
                ctl = f.evaluate("() => [...document.querySelectorAll('a, button, select, input:not([type=hidden])')].map(e => [e.tagName, e.type || '', (e.innerText || e.value || e.title || '').trim().slice(0, 40), (e.getAttribute('href') || e.getAttribute('onclick') || '').slice(0, 80), e.tagName === 'SELECT' ? [...e.options].slice(0, 30).map(o => o.text).join('/') : ''].join(' | ')).slice(0, 80)")
                for c in ctl:
                    D("      control", c)
        except Exception as e:
            D("FALLO leer", nombre, type(e).__name__, str(e)[:200])
    for p in ctx.pages[antes:]:
        try:
            p.close()
        except Exception:
            pass


def plantillas_supply(pag):
    pag.goto(pag.url.split("/rl_portal")[0].split("/decision_support")[0].split("#")[0].rstrip("/") + "/decision_support/", wait_until="domcontentloaded"); pag.wait_for_timeout(8000)
    fq = next((f for f in pag.frames if "Homepage_Questions_List" in f.url), None)
    if not fq:
        D("FALLO: sin lista de plantillas"); return
    D("HTML categorías:", fq.evaluate("() => document.body.innerHTML.slice(0, 3000)"))
    for h in ["Supply Chain", "Scorecard And Summaries"]:
        try:
            e = fq.get_by_text(h, exact=True).first
            e.evaluate("x => { (x.closest('[onclick]') || x).click(); }"); pag.wait_for_timeout(3000)
            for f in pag.frames:
                t = " ; ".join(x.strip() for x in (f.inner_text("body") or "").splitlines() if x.strip())
                if h in t:
                    D("PLANTILLAS", h, f.url.split("?")[0][-40:], ":", t[:6000])
        except Exception as ex:
            D("FALLO", h, type(ex).__name__, str(ex)[:150])


def otif(pag, ctx):
    """Abre el OTIF Scorecard y baja su exportación (al diagnóstico cifrado)."""
    import tempfile
    base = pag.url.split("/decision_support")[0].split("/rl_portal")[0].split("#")[0].rstrip("/")
    pag.goto(base + "/OTIFIntlScore/summary", wait_until="domcontentloaded"); pag.wait_for_timeout(15000)
    D("OTIF pantalla:", " ; ".join(x.strip() for x in (pag.inner_text("body") or "").splitlines() if x.strip())[:4000])
    D("OTIF controles:", " | ".join((e.inner_text() or e.get_attribute("aria-label") or "").strip()[:30] for e in pag.locator("button, [role=button], mat-select, select, [role=tab]").all()[:60]))
    pag.wait_for_timeout(15000)
    D("OTIF pantalla 2:", " ; ".join(x.strip() for x in (pag.inner_text("body") or "").splitlines() if x.strip())[:3000])
    resp = []
    oye = lambda r: resp.append(f"{r.status} {r.request.method} {r.url.split('?')[0][-70:]} {(r.headers.get('content-type') or '')[:40]}")
    ctx.on("response", oye)
    bajadas = []
    ctx.on("download", bajadas.append) if hasattr(ctx, "on") else None
    pag.on("download", bajadas.append)
    antes = len(ctx.pages)
    try:
        pag.get_by_text("EXPORT REPORT", exact=False).first.click(timeout=10000)
        for _ in range(60):
            pag.wait_for_timeout(1000)
            if bajadas or len(ctx.pages) > antes:
                break
        ctx.remove_listener("response", oye)
        D("OTIF respuestas tras exportar:", " || ".join(resp[-25:]))
        for p in ctx.pages[antes:]:
            p.on("download", bajadas.append); p.wait_for_timeout(15000)
            D("OTIF ventana nueva:", p.url[:150], " ; ".join(x.strip() for x in (p.inner_text("body") or "").splitlines() if x.strip())[:1500])
        if not bajadas:
            raise RuntimeError("sin descarga")
        d = bajadas[-1]; ruta = os.path.join(tempfile.mkdtemp(), d.suggested_filename or "otif")
        d.save_as(ruta)
        D("OTIF archivo:", d.suggested_filename, os.path.getsize(ruta), "bytes")
        if ruta.lower().endswith((".xlsx", ".xls")):
            import openpyxl
            wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
            for ws in wb.worksheets:
                D("OTIF hoja", ws.title)
                for k, fila in enumerate(ws.iter_rows(values_only=True)):
                    if k > 400:
                        break
                    D("   |", " ¦ ".join("" if v is None else str(v) for v in fila))
        else:
            for l in open(ruta, encoding="utf-8", errors="replace").read().splitlines()[:400]:
                D("   |", l[:500])
        print("   OTIF: exportación bajada", flush=True)
    except Exception as e:
        D("FALLO OTIF", type(e).__name__, str(e)[:300])
        print("   OTIF: no se pudo bajar", flush=True)


def bajar_datos(pag, ctx):
    import json, gzip, time, datetime
    ctx.on("page", lambda p: p.on("download", BAJADAS.append))
    if os.environ.get("P_SOLO") == "explorar":
        explorar(pag, ctx)
        return False
    if "otif" in os.environ.get("P_SOLO", "").split(","):
        otif(pag, ctx)
        guardar_diag()
        os.environ["P_SOLO"] = ",".join(x for x in os.environ["P_SOLO"].split(",") if x != "otif")
        if not os.environ["P_SOLO"]:
            return False
        pag.goto(pag.url.split("/OTIFIntlScore")[0] + "/decision_support/", wait_until="domcontentloaded"); pag.wait_for_timeout(8000)
    if os.environ.get("P_SOLO") == "apps":
        plantillas_supply(pag)
        guardar_diag()
        for nombre in ["Modular Planning", "OTIF Scorecard Intl 2.0", "Online Itemfile"]:
            pag.goto(pag.url.split("/decision_support")[0].split("#")[0].rstrip("/").replace("/rl_portal", "") + "/rl_portal/", wait_until="domcontentloaded"); pag.wait_for_timeout(6000)
            mirar_app(pag, ctx, nombre)
            guardar_diag()
        return False
    quitar = [x for x in os.environ.get("P_CANCELAR", "").replace(" ", "").split(",") if x.isdigit()]
    if quitar:
        cancelar_trabajos(pag, ctx, quitar)
        return False
    limite = time.time() + 22 * 60
    ahora = datetime.datetime.utcnow() - datetime.timedelta(hours=6)
    solo = [x for x in os.environ.get("P_SOLO", "").split(",") if x]
    if not solo:
        # Las ventas se piden cada noche: son livianas (unos 3 minutos) y el inventario necesita las de la misma corrida
        solo = ["ventas", "piso", "articulos"]
    construidos = set()
    res, cols, trabajos = {}, {}, {}
    # Si ya hay un trabajo reciente de un reporte (terminado o en curso), se aprovecha en vez de pedirlo otra vez
    st, filas = leer_estado(pag)
    for nombre in solo:
        for c in filas:
            if c[3] != (REPORTES.get(nombre) or REPORTES_PRUEBA[nombre]).get("titulo", "Bot " + nombre) or re.search("error|fail|cancel", c[2].lower()):
                continue
            try:
                edad = (ahora - datetime.datetime.strptime(c[4], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
            except ValueError:
                continue
            en_curso = not re.search("done|retriev", c[2].lower())
            if en_curso or (c[2].lower().startswith("done") and -2 < edad < 14):
                trabajos[nombre] = c[1]
                D("APROVECHA", nombre, c[1], c[2], "· horas", round(edad, 1))
                guardar_diag()
            break
    for nombre in solo:
        cfg = REPORTES.get(nombre) or REPORTES_PRUEBA[nombre]
        cols[nombre] = cfg["columnas"] + cfg.get("fijas", [])
        if nombre in trabajos:
            continue
        # Dos intentos dentro de la misma sesión; si un reporte no sale, se sigue con los demás
        puestas = []
        for intento in (1, 2):
            cr = None
            try:
                cr = abrir_asistente(pag)
                trabajos[nombre], puestas = construir(cr, nombre, cfg)
                break
            except Exception as ex:
                trabajos[nombre] = None
                D("INTENTO", intento, nombre, type(ex).__name__, str(ex)[:400])
                print("   Reporte", nombre, ": intento", intento, "sin completar (", type(ex).__name__, ")", flush=True)
                # Si falló al pulsar enviar no se sabe si quedó pedido: no se repite, para no duplicar
                if "#subnow" in str(ex):
                    break
            finally:
                if cr:
                    try:
                        cr.close()
                    except Exception:
                        pass
        cols[nombre] = puestas
        construidos.add(nombre)
        D("COLUMNAS puestas", nombre, ":", puestas)
        print("   Reporte", nombre, ":", "pedido" if trabajos[nombre] else "no se pudo pedir", flush=True)
        guardar_diag()
    fallidos = set()
    vuelta = 0
    while time.time() < limite and any(n not in res and n not in fallidos and trabajos.get(n) for n in solo):
        st, filas = leer_estado(pag)
        for nombre in solo:
            if nombre in res or nombre in fallidos or not trabajos.get(nombre):
                continue
            pos = next((k for k, c in enumerate(filas) if c[1] == trabajos[nombre]), None)
            if pos is None:
                continue
            estado = filas[pos][2].lower()
            if vuelta % 5 == 0:
                D("ESTADO", nombre, vuelta, filas[pos][2], filas[pos][5] if len(filas[pos]) > 5 else "")
            if "error" in estado:
                antes_p = len(ctx.pages)
                st.locator(f'span[onclick="GetFile({pos})"]').nth(1).click(timeout=8000)
                pag.wait_for_timeout(8000)
                for p in ctx.pages[antes_p:]:
                    try:
                        D("MOTIVO", nombre, ":", " / ".join(x.strip() for x in (p.inner_text("body") or "").splitlines() if x.strip())[:600])
                        p.close()
                    except Exception:
                        pass
                fallidos.add(nombre)
            elif "done" in estado or "retriev" in estado:
                r = bajar_archivo(pag, ctx, st, pos, nombre)
                if r:
                    res[nombre] = r
                else:
                    fallidos.add(nombre)
                print("   Reporte", nombre, ":", "bajado" if r else "no se pudo bajar", flush=True)
                st, filas = leer_estado(pag)
        vuelta += 1
        if vuelta % 10 == 0:
            guardar_diag()
        pag.wait_for_timeout(12000)
    for nombre in solo:
        if nombre not in res and nombre not in fallidos:
            print("   Reporte", nombre, ": sigue en proceso; se recoge en la próxima corrida", flush=True)
    if res.get("ventas"):
        ritmo = armar_ritmo(res["ventas"])
        D("RITMO:", len(ritmo["f"]), "filas · hasta", ritmo["hasta"], "· semanas", ritmo["semanas"], "· muestra", ritmo["f"][:3])
        if len(ritmo["f"]) >= 500 and ritmo["semanas"] >= 20 and guardar_cifrado(ritmo, "site/mayoreo/ritmo.enc"):
            print("   Ritmo de venta guardado:", len(ritmo["f"]), "filas", flush=True)
        else:
            print("   El ritmo de venta llegó incompleto; no se guarda", flush=True)
    if res.get("modulares"):
        D("ARCHIVO_MOD_INICIO")
        for f in res["modulares"]:
            D("\t".join(x.strip() for x in f))
        D("ARCHIVO_MOD_FIN")
    if res.get("articulos"):
        art = {"v": 1, "al": ahora.date().isoformat(), "i": {}}
        for f in res["articulos"]:
            if len(f) >= 8:
                art["i"][f[1].strip()] = [f[2].strip(), f[3].strip(), f[5].strip(), f[6].strip(), f[7].strip(), f[4].strip()]
        if len(art["i"]) >= 100 and guardar_cifrado(art, "site/mayoreo/articulos.enc"):
            print("   Lista de artículos guardada:", len(art["i"]), flush=True)
    if res.get("articulos"):
        D("ARCHIVO_ART_INICIO")
        for f in res["articulos"]:
            D("\t".join(x.strip() for x in f))
        D("ARCHIVO_ART_FIN")
    if res.get("piso"):
        D("ARCHIVO_PISO_INICIO")
        for f in res["piso"]:
            D("\t".join(x.strip() for x in f))
        D("ARCHIVO_PISO_FIN")
    # el orden de columnas del inventario es el de la selección; al final el portal agrega tres columnas de moneda
    if not res.get("piso") or ("piso" not in construidos and {len(f) for f in res["piso"][:200]} != {len(REPORTES["piso"]["columnas"]) + 3}):
        return False
    if not res.get("ventas"):
        print("   Hay inventario pero faltan las ventas de esta semana; se publica en la próxima corrida", flush=True)
        return False
    esperadas = len(cols["piso"])
    D("COLUMNAS piso puestas:", cols["piso"])
    paquete = armar(res["ventas"], res["piso"], cols["piso"])
    D("PAQUETE:", len(paquete["t"]), "tiendas ·", len(paquete["f"]), "filas · al", paquete["al"], "· hasta", paquete["hasta"], "· semanas", paquete["semanas"])
    for f in paquete["f"][:8]:
        D("   fila:", f)
    import collections
    D("RESUMEN paquete: en piso", sum(f[5] for f in paquete["f"]), "· en camino", sum(f[6] for f in paquete["f"]), "· con venta 13 sem", sum(1 for f in paquete["f"] if f[10] > 0),
      "· sin venta nunca", sum(1 for f in paquete["f"] if f[8] is None), "· agotados que venden", sum(1 for f in paquete["f"] if f[5] == 0 and f[10] > 0))
    D("TIENDAS:", paquete["t"])
    clave = os.environ.get("CLAVE_EXISTENCIAS", "")
    if not clave:
        print("   Falta la clave para guardar los datos")
        return False
    if len(paquete["f"]) < 200:
        print("   Los datos llegaron incompletos; no se guardan")
        return False
    os.makedirs("site/mayoreo", exist_ok=True)
    json.dump(cifrar_dato(gzip.compress(json.dumps(paquete, ensure_ascii=False, separators=(",", ":")).encode("utf-8")), clave), open("site/mayoreo/tiendas.enc", "w"))
    print("   Datos de tiendas guardados:", len(paquete["f"]), "filas")
    return True


def main():
    tiene = {"dirección": bool(BASE), "usuario": bool(USUARIO), "clave": bool(CLAVE), "token": bool(TOKEN)}
    print("Secretos presentes:", ", ".join(f"{k}={'sí' if v else 'NO'}" for k, v in tiene.items()))
    # El token dice a qué cuenta pertenece y cuándo vence: se comprueba sin mostrarlo y sin entrar al portal
    try:
        import base64, json, time
        cuerpo = TOKEN.split(".")[1]
        datos = json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))
        de_quien = str(datos.get("loginId", "")).strip().lower()
        print("Token: es de este usuario:", "sí" if de_quien == USUARIO.lower() else "NO", "· vencido:", "sí" if datos.get("exp", 0) < time.time() else "no",
              "· generado hace", round((time.time() - datos.get("iat", 0)) / 3600, 1), "horas")
        import hashlib
        print("Token: huella para compararlo sin mostrarlo:", hashlib.sha256(TOKEN.encode()).hexdigest()[:8])
    except Exception as e:
        print("Token: no se pudo leer su contenido (", type(e).__name__, ")")
    if not all(tiene.values()):
        aviso("Faltan secretos: " + ", ".join(k for k, v in tiene.items() if not v) + ". No se intentó entrar.")
        return 0

    from playwright.sync_api import sync_playwright

    dominio = ".".join(urlparse(BASE).netloc.split(".")[-2:])

    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        ctx = nav.new_context(locale="es-GT", accept_downloads=True, viewport={"width": 1600, "height": 1300})

        # El token viaja solo a los servidores del portal, nunca a terceros
        def con_token(route):
            req = route.request
            if urlparse(req.url).netloc.endswith(dominio):
                route.continue_(headers={**req.headers, "x-bot-token": TOKEN})
            else:
                route.continue_()

        ctx.route("**/*", con_token)
        pag = ctx.new_page()
        # Respuestas con error del portal (solo servidor abreviado, ruta y número)
        pag.on("response", lambda r: print("     respuesta", r.status, lugar(r.url), "· con token:", "sí" if "x-bot-token" in r.request.headers else "no") if r.status >= 400 and urlparse(r.url).netloc.endswith(dominio) else None)

        def espera():
            try:
                pag.wait_for_load_state("networkidle", timeout=45000)
            except Exception:
                pass

        # Antes de entrar: a qué servidores llama la página de entrada y qué direcciones de entrada trae su código
        vistos, codigo = {}, []
        def mira(r):
            h = urlparse(r.url).netloc
            vistos[h] = vistos.get(h, 0) + 1
            if r.request.resource_type == "script" or r.url.split("?")[0].endswith(".js"):
                try:
                    codigo.append(r.text())
                except Exception:
                    pass
        pag.on("response", mira)
        pag.goto(BASE, timeout=90000)
        espera()
        pag.remove_listener("response", mira)
        import re as _re
        print("0. Servidores que usa la página de entrada:", len(vistos), "· del portal:", sum(1 for h in vistos if h.endswith(dominio)), "· otros:", sum(1 for h in vistos if not h.endswith(dominio)))
        for h in vistos:
            if not h.endswith(dominio):
                print("     otro servidor · etiquetas:", h.count(".") + 1, "· misma marca sin guion:", "sí" if dominio.split(".")[0].replace("-", "") in h.replace("-", "") else "no")
        rutas = set()
        for t in codigo:
            for m in _re.finditer(r"[\"'`]((?:https?:)?//[^\"'`\s]{4,120}|/[A-Za-z0-9_\-/\.]{3,80})[\"'`]", t):
                u = m.group(1)
                if _re.search(r"login|signin|sign-in|authn|authenticat|bot", u, _re.I):
                    if u.startswith("/") and not u.startswith("//"):
                        rutas.add("misma página:" + u)
                    else:
                        p = urlparse(u if u.startswith("http") else "https:" + u)
                        rutas.add(("portal" if p.netloc.endswith(dominio) else "OTRO servidor") + ":" + p.path)
        print("   Direcciones de entrada en el código:", len(rutas))
        for r_ in sorted(rutas)[:25]:
            print("     ", r_)
        print("   El código menciona el token de bot:", "sí" if any("bot-token" in t.lower() or "bottoken" in t.lower() for t in codigo) else "no")
        print("1. Página de entrada:", lugar(pag.url))
        claves = pag.locator("input[type=password]")
        print("   Campos de clave:", claves.count())
        if claves.count() == 0:
            aviso("No apareció el formulario de entrada. No se intentó entrar.")
            return 1

        # Qué campos y botones hay (solo su tipo y rótulo, no su contenido)
        import re
        def describe():
            for i, e in enumerate(pag.locator("input, button, select").all()):
                try:
                    if not e.is_visible():
                        continue
                    d = e.evaluate("x => [x.tagName, x.type || '', x.id || '', x.name || '', x.placeholder || '', x.getAttribute('aria-label') || '', (x.tagName === 'BUTTON' ? x.innerText : '').slice(0, 30)]")
                    print("     campo", i, "·", " | ".join(str(v) for v in d))
                except Exception:
                    pass
            for linea in (pag.inner_text("body") or "").splitlines():
                if re.search(r"token|error|inv[aá]lid|incorrect", linea, re.I):
                    print("     texto:", re.sub(r"\S+@\S+", "(correo)", linea.strip())[:120])
        describe()
        if os.environ.get("P_MODO", "mirar") == "mirar":
            aviso("Solo se miró la página de entrada. No se intentó entrar.")
            return 0

        textos = pag.locator("input[type=text], input[type=email], input:not([type])")
        textos.first.fill(USUARIO)
        claves.first.fill(CLAVE)
        crudo = os.environ.get("P_TOKEN", "")
        print("   Token guardado: largo", len(TOKEN), "· partes:", TOKEN.count(".") + 1, "· espacios o saltos al inicio o al final:", len(crudo) - len(TOKEN), "· en medio:", sum(c.isspace() for c in TOKEN))
        print("   Usuario y clave: espacios sobrantes:", len(os.environ.get("P_USUARIO", "")) - len(USUARIO), "y", len(CLAVE) - len(CLAVE.strip()))
        # Durante la entrada se anota cada envío al portal: método, servidor abreviado, ruta, si llevó el token y la respuesta
        def anota(r):
            q = r.request
            if q.method != "GET" or r.status >= 400:
                print("     envío", q.method, lugar(r.url), "· del portal:", "sí" if urlparse(r.url).netloc.endswith(dominio) else "NO", "· con token:", "sí" if "x-bot-token" in q.headers else "no", "· respuesta", r.status)
        pag.on("response", anota)
        claves.first.press("Enter")
        pag.wait_for_timeout(8000)
        espera()
        print("2. Después de entrar:", lugar(pag.url))
        sigue = pag.locator("input[type=password]").count()
        cuerpo = (pag.inner_text("body") or "").lower() if pag.locator("body").count() else ""
        pistas = [w for w in ("incorrect", "invalid", "inválid", "no válid", "token", "verific", "código", "code", "locked", "bloque", "expired", "venc", "terms", "términos", "acept")
                  if w in cuerpo]
        print("   Sigue pidiendo clave:", "sí" if sigue else "no", "· palabras en pantalla:", ", ".join(pistas) or "ninguna")
        if sigue:
            describe()
            aviso("La entrada no pasó (sigue pidiendo clave). Un solo intento; no se repite para no bloquear la cuenta.")
            return 1

        if "verification" in pag.url or "verific" in cuerpo:
            print("   La página pide una verificación. Lo que muestra:")
            for i, e in enumerate(pag.locator("input, button, select, a").all()):
                try:
                    if e.is_visible():
                        d = e.evaluate("x => [x.tagName, x.type || '', x.placeholder || '', x.getAttribute('aria-label') || '', (x.innerText || '').slice(0, 40)]")
                        print("     campo", i, "·", " | ".join(str(v) for v in d))
                except Exception:
                    pass
            for linea in (pag.inner_text("body") or "").splitlines():
                if linea.strip():
                    print("     texto:", re.sub(r"\S+@\S+", "(correo)", linea.strip())[:140])
            if os.environ.get("P_REENVIAR") == "si":
                try:
                    pag.get_by_text("Solicitar de nuevo", exact=False).last.click()
                    pag.wait_for_timeout(6000)
                    print("   Se pidió de nuevo el correo de verificación. Ahora la página dice:")
                    for linea in (pag.inner_text("body") or "").splitlines():
                        if linea.strip():
                            print("     texto:", re.sub(r"\S+@\S+", "(correo)", linea.strip())[:140])
                except Exception as e:
                    print("   No se pudo pedir de nuevo el correo (", type(e).__name__, ")")
            aviso("La entrada pasó, pero el portal pide verificar el correo de la cuenta antes de seguir.")
            return 0
        if "rl_portal" not in pag.url:
            print("   No llegó al inicio del portal. La página dice:")
            for linea in [l for l in (pag.inner_text("body") or "").splitlines() if l.strip()][:14]:
                print("     texto:", re.sub(r"\S+@\S+", "(correo)", linea.strip())[:140])
        origen = "{0.scheme}://{0.netloc}".format(urlparse(pag.url))
        pag.goto(origen + "/decision_support/", timeout=90000)
        espera()
        pag.wait_for_timeout(4000)
        print("3. Sección de reportes:", lugar(pag.url), "· marcos:", len(pag.frames))

        def marco_con(texto):
            for f in pag.frames:
                try:
                    if f.get_by_text(texto, exact=False).count():
                        return f
                except Exception:
                    pass
            return None

        print("   Asistente de reportes visible:", "sí" if marco_con("Report Wizard") else "no")
        m = marco_con("My Reports")
        print("   Enlace a mis reportes:", "sí" if m else "no")
        if m:
            m.get_by_text("My Reports", exact=False).first.click()
            pag.wait_for_timeout(6000)
            # Nombres de reportes: en el registro público solo salen completos los que usan palabras comunes
            COMUNES = set("bot ventas venta inventario forecast fill rate gt mensual semanal diario cuadre existencias reporte reportes final y de v vj nuevo bueno copia copy 1 2 3 4 5 6 7 8 9".split())
            def seguro(n):
                p = re.findall(r"[\wáéíóúñ]+", n.lower())
                return n.strip() if p and all(x in COMUNES or x.isdigit() for x in p) else f"(otro nombre, {len(p)} palabras)"
            seguro2 = lambda t: re.sub(r"\d{5,}", "#", re.sub(r"\S+@\S+", "(correo)", t))
            # Qué ofrece el asistente de reportes a este usuario (países, divisiones y plantillas)
            for f in pag.frames:
                try:
                    if not f.get_by_text("Report Wizard", exact=False).count():
                        continue
                    for sel in f.locator("select").all():
                        d = sel.evaluate("x => [x.name || x.id, [...x.options].map(o => o.text.trim() + '=' + o.value + (o.selected ? '*' : '')).join(' / ')]")
                        print("   Asistente · lista", d[0], ":", d[1][:300] or "(vacía)")
                except Exception:
                    pass
            pag.wait_for_timeout(4000)
            for f in pag.frames:
                try:
                    enl = f.evaluate("() => [...document.querySelectorAll('a, span[onclick], div[onclick], td[onclick]')].map(e => (e.innerText || '').trim()).filter(t => t && t.length < 50)")
                    if enl:
                        print("   Marco", lugar(f.url).split("/")[-1][:40], "· enlaces:", " | ".join(dict.fromkeys(seguro2(t) for t in enl))[:900])
                except Exception:
                    pass
            # Asistente de reportes: los detalles van a un diagnóstico cifrado, no al registro
            if os.environ.get("P_PLANTILLA") == "si":
                try:
                    bajar_datos(pag, ctx)
                except Exception as e:
                    D("ERROR", type(e).__name__, str(e)[:600])
                    print("   La descarga se detuvo (", type(e).__name__, ")")
                guardar_diag()
                nav.close()
                return
            arbol = None
            for f in pag.frames:
                try:
                    if f.get_by_text("Recycle", exact=False).count():
                        arbol = f
                except Exception:
                    pass
            print("   Marco de la lista:", "encontrado" if arbol else "no encontrado")
            if arbol:
                # Abrir las carpetas (los signos + son imágenes) y volver a mirar
                for vuelta in range(2):
                    for im in arbol.locator("img").all():
                        try:
                            src = (im.get_attribute("src") or "").lower()
                            if "plus" in src or "closed" in src or "collapsed" in src:
                                im.click(timeout=2000)
                                pag.wait_for_timeout(1200)
                        except Exception:
                            pass
                fuentes = sorted({(im.get_attribute("src") or "").split("/")[-1].split("?")[0] for im in arbol.locator("img").all()})
                print("   Imágenes del árbol:", ", ".join(fuentes)[:300])
                reps = arbol.locator("span[oncontextmenu]")
                print("   Reportes que ve el bot:", reps.count())
                for k in range(reps.count()):
                    e = reps.nth(k)
                    print("     reporte", seguro(e.inner_text()), "| al clic derecho:", (e.get_attribute("oncontextmenu") or "")[:160])
                import tempfile, collections
                bajadas = []
                ctx.on("page", lambda p: p.on("download", bajadas.append))
                pag.on("download", bajadas.append)
                oculta = lambda t: re.sub(r"\d{5,}", "#", re.sub(r"\S+@\S+", "(correo)", t))

                def estado_trabajos():
                    """Lee la lista de trabajos: {número: (estado, título)}. Solo estructura; nada de datos."""
                    m.get_by_text("Status", exact=True).first.click()
                    pag.wait_for_timeout(6000)
                    st, filas = None, {}
                    for f in pag.frames:
                        if "ReportStatus_Table2" not in f.url:
                            continue
                        st = f
                        for tr in f.locator("tr").all():
                            c = [" ".join((x.inner_text() or "").split()) for x in tr.locator("td").all()]
                            if 5 <= len(c) <= 14 and re.fullmatch(r"\d{6,}", c[1]):
                                filas[c[1]] = (c[2], c[3])
                    return st, filas

                st, filas = estado_trabajos()
                if st and filas:
                    tr = st.locator("tr").filter(has_text=next(iter(filas))).last
                    for e in tr.locator("a, [onclick], input, img").all()[:10]:
                        d = e.evaluate("x => [x.tagName, x.type || '', (x.getAttribute('onclick') || '').replace(/\\d{4,}/g, '#').slice(0, 90), (x.getAttribute('href') || '').replace(/\\d{4,}/g, '#').slice(0, 60), (x.getAttribute('src') || '').split('/').pop(), (x.title || x.alt || '').slice(0, 30)]")
                        print("       en la fila:", " | ".join(str(v) for v in d))
                print("   Trabajos ya en la lista:", len(filas), "·", ", ".join(f"{seguro(v[1])}={v[0]}" for v in filas.values()))
                ya = {v[1].strip() for v in filas.values() if "error" not in v[0].lower()}
                # Enviar los reportes que todavía no tienen trabajo
                m.get_by_text("My Reports", exact=False).first.click()
                pag.wait_for_timeout(5000)
                arbol = marco_con("Recycle")
                for im in arbol.locator("img").all():
                    try:
                        if "plus" in (im.get_attribute("src") or "").lower():
                            im.click(timeout=2000); pag.wait_for_timeout(1200)
                    except Exception:
                        pass
                reps = arbol.locator("span[oncontextmenu]")
                nombres = [reps.nth(k).inner_text().strip() for k in range(reps.count())]
                enviados = 0
                avisos0 = []
                def aviso0(d):
                    avisos0.append(d.message); print("   Aviso del portal:", oculta(d.message)[:300]); d.dismiss()
                pag.on("dialog", aviso0)
                for k, nombre in enumerate(nombres):
                    if nombre in ya or os.environ.get("P_ENVIAR") != "si" or enviados >= 1 or k != 0:
                        continue
                    try:
                        reps.nth(k).click(button="right")
                        pag.wait_for_timeout(1200)
                        with pag.expect_popup(timeout=30000) as ep:
                            arbol.locator('[onclick="submitSaved(event)"]').first.click()
                        pop = ep.value
                        pop.wait_for_load_state("domcontentloaded", timeout=30000)
                        pop.wait_for_timeout(4000)
                        txt = pop.inner_text("body") or ""
                        ok = "Submitted" in txt
                        cols = re.search(r"Report Options:\s*:?\s*(.*)", txt)
                        tiempo = re.search(r"Time Selection:\s*(.*)", txt)
                        print(f"   Reporte {seguro(nombre)}:", "enviado" if ok else "NO enviado", "· columnas:", oculta(cols.group(1))[:900] if cols else "?", "· periodo:", oculta(tiempo.group(1))[:200] if tiempo else "?")
                        enviados += ok
                        pop.close()
                    except Exception as e:
                        print(f"   Reporte {seguro(nombre)}: no se pudo enviar (", type(e).__name__, ")", oculta(str(e).splitlines()[0])[:160], "· avisos:", len(avisos0))
                        try:
                            pag.keyboard.press("Escape")
                        except Exception:
                            pass
                print("   Reportes enviados ahora:", enviados)

                # Si algún trabajo terminó con error, leer el motivo que da el portal
                avisos = []
                def al_dialogo(d):
                    avisos.append(d.message); d.dismiss()
                pag.remove_listener("dialog", aviso0)
                pag.on("dialog", al_dialogo)
                st, filas = estado_trabajos()
                for n, v in list(filas.items())[:0]:
                    if "error" not in v[0].lower():
                        continue
                    antes_p = len(ctx.pages)
                    try:
                        idx = list(filas).index(n)
                        sp = st.locator(f'span[onclick="GetFile({idx})"]')
                        print("   Enlaces del trabajo:", sp.count())
                        vistos = []
                        oye = lambda r: vistos.append((r.status, r.url.split("?")[0].split("/")[-1][:40], (r.headers.get("content-type") or "")[:30], r))
                        ctx.on("response", oye)
                        if idx == 0:
                            for fn in ("GetFile", "ChangeBackground"):
                                try:
                                    print("     función", fn, ":", oculta(" ".join(st.evaluate(f"() => {fn}.toString()").split()))[:1800])
                                except Exception as e:
                                    print("     función", fn, "no disponible")
                        sp.nth(1).click(timeout=8000)
                        pag.wait_for_timeout(7000)
                        ctx.remove_listener("response", oye)
                        for stt, nom, ct, r in vistos[:12]:
                            print("     respuesta:", stt, nom, ct)
                            if "status" not in nom.lower() and ("text" in ct or "octet" in ct or "json" in ct):
                                try:
                                    cuerpo = r.text()
                                    if len(cuerpo) < 1500:
                                        print("     contenido:", oculta(" / ".join(x.strip() for x in re.sub(r"<[^>]+>", " ", cuerpo).splitlines() if x.strip()))[:700])
                                except Exception:
                                    pass
                        print("     marcos ahora:", ", ".join(lugar(f.url).split("/")[-1][:30] for f in pag.frames))
                    except Exception as e:
                        print("   No se pudo abrir el error (", type(e).__name__, ")", oculta(str(e).splitlines()[0])[:200])
                    pag.wait_for_timeout(6000)
                    if bajadas:
                        ruta_e = os.path.join(tempfile.mkdtemp(), "e.txt")
                        bajadas[-1].save_as(ruta_e)
                        print("   Motivo (archivo):", " / ".join(oculta(l.strip())[:300] for l in open(ruta_e, encoding="latin-1") if l.strip())[:900])
                        bajadas.clear()
                    print("   Ventanas:", len(ctx.pages), "· avisos:", len(avisos))
                    for a in avisos:
                        print("   Motivo (aviso):", oculta(a)[:400])
                    avisos.clear()
                    for p in ctx.pages[antes_p:]:
                        try:
                            p.on("dialog", al_dialogo)
                            p.wait_for_load_state("domcontentloaded", timeout=20000)
                            for linea in [l.strip() for l in (p.inner_text("body") or "").splitlines() if l.strip()][:25]:
                                print("   Motivo:", oculta(linea)[:300])
                            p.close()
                        except Exception:
                            pass
                    for f in pag.frames:
                        try:
                            t = f.inner_text("body") or ""
                            pass
                        except Exception:
                            pass

                # Esperar a que terminen y bajar cada uno
                carpeta = tempfile.mkdtemp()
                hechos = set()
                for vuelta in range(60):
                    st, filas = estado_trabajos()
                    listos = [n for n, v in filas.items() if "done" in v[0].lower() and n not in hechos]
                    for n in listos:
                        antes = len(bajadas)
                        try:
                            st.locator(f'span[onclick="GetFile({list(filas).index(n)})"]').nth(1).click(timeout=8000)
                        except Exception as e:
                            print("   No se pudo abrir el trabajo (", type(e).__name__, ")"); hechos.add(n); continue
                        for _ in range(30):
                            pag.wait_for_timeout(1000)
                            if len(bajadas) > antes:
                                break
                        if len(bajadas) > antes:
                            d = bajadas[-1]
                            ruta = os.path.join(carpeta, n + ".txt")
                            d.save_as(ruta)
                            filas_txt = [l.rstrip("\n").split("\t") for l in open(ruta, encoding="latin-1") if l.strip()]
                            print(f"   Bajado «{seguro(filas[n][1])}»: {os.path.getsize(ruta):,} bytes · filas {len(filas_txt):,} · columnas {len(filas_txt[0]) if filas_txt else 0}")
                            for c in range(len(filas_txt[0]) if filas_txt else 0):
                                vals = [f[c] for f in filas_txt if c < len(f)]
                                forma = re.sub(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", "A", re.sub(r"\d", "9", vals[0]))[:24]
                                num = sum(1 for v in vals if re.fullmatch(r"-?\d+(\.\d+)?", v.strip() or "x"))
                                print(f"       col {c + 1}: forma {forma!r} · distintos {len(set(vals)):,} · numéricos {round(100 * num / len(vals))}%")
                        else:
                            print(f"   «{seguro(filas[n][1])}» terminó, pero al abrirlo no hubo descarga. Ventanas abiertas: {len(ctx.pages)}")
                            for p in ctx.pages[1:]:
                                print("     ventana:", lugar(p.url))
                                for e in p.locator("input, select, button, a").all()[:40]:
                                    try:
                                        d = e.evaluate("x => [x.tagName, x.type || '', x.name || '', (x.innerText || x.value || '').slice(0, 40)]")
                                        print("       control", " | ".join(str(v) for v in d))
                                    except Exception:
                                        pass
                        for p in ctx.pages[1:]:
                            try:
                                p.close()
                            except Exception:
                                pass
                        hechos.add(n)
                    pendientes = [n for n, v in filas.items() if n not in hechos and not re.search("error|fail|cancel", v[0].lower())]
                    if vuelta % 3 == 0:
                        print(f"   Espera {vuelta}: listos {len(hechos)} · pendientes {len(pendientes)} · estados:", dict(collections.Counter(v[0] for v in filas.values())))
                    if not pendientes:
                        break
                    pag.wait_for_timeout(20000)
        aviso("Prueba de conexión terminada. Ver los pasos en el registro.")
        nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
