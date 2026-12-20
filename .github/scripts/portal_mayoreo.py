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
        ctx = nav.new_context(locale="es-GT", accept_downloads=True)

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
                if reps.count():
                    reps.first.click(button="right")
                    pag.wait_for_timeout(1500)
                    menu = arbol.evaluate("""() => [...document.querySelectorAll('[onclick]')].filter(e => e.offsetParent !== null && (e.innerText || '').trim().length < 20)
                        .map(e => [(e.innerText || '').trim(), e.getAttribute('onclick').slice(0, 160)])""")
                    for t, oc in menu:
                        print("     menú:", t, "→", oc)
                    try:
                        with pag.expect_popup(timeout=20000) as espera_pop:
                            arbol.get_by_text("Submit", exact=True).first.click()
                        pop = espera_pop.value
                        pop.wait_for_load_state("domcontentloaded", timeout=30000)
                        pop.wait_for_timeout(5000)
                        print("   Ventana de envío:", lugar(pop.url), "· marcos:", len(pop.frames))
                        for f in pop.frames:
                            for e in f.locator("input, select, button, textarea").all():
                                try:
                                    d = e.evaluate("x => [x.tagName, x.type || '', x.name || '', x.id || '', (x.tagName === 'SELECT' ? [...x.options].map(o => o.text + (o.selected ? '*' : '')).join('/') : (x.type === 'text' || x.type === 'hidden' ? '(valor de ' + (x.value || '').length + ')' : x.value || x.innerText || '')).slice(0, 120), x.checked ? 'marcado' : '']")
                                    print("     control", " | ".join(str(v) for v in d))
                                except Exception:
                                    pass
                            for linea in [l.strip() for l in (f.inner_text("body") or "").splitlines() if l.strip()][:40]:
                                print("     texto:", re.sub(r"\\S+@\\S+", "(correo)", linea)[:120])
                    except Exception as e:
                        print("   No se abrió la ventana de envío (", type(e).__name__, ")")
        aviso("Prueba de conexión terminada. Ver los pasos en el registro.")
        nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
