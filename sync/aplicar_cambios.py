"""Aplica en el sistema los cambios aprobados en el app Revisión de clasificación.

Odoo es la fuente de verdad: este script es la ÚNICA pieza que escribe en el sistema, y solo hace lo que el usuario aprobó.

Entrada: sync/cambios/pendiente.json (lo descarga el app con "Preparar cambios para el sistema" y el usuario lo sube al repo):
  {
    "categorias":  [{"id": <id de product.template>, "titulo": "...", "antes": "2006 LIBROS / 30072 NARRATIVA", "despues": "2006 LIBROS / 30082 ..."}],
    "bazar":       [{"id": ..., "titulo": "...", "antes": "2006 LIBROS / 30114 BAZAR 40%", "despues": "2006 LIBROS / 30042 ...", "bazar": "BAZAR 40%"}],
    "autores":     [{"antes": "HOUSEL, MORGAN.", "despues": "HOUSEL, MORGAN"}],
    "editoriales": [{"antes": ["BOOKET.", "Booket"], "despues": "BOOKET"}]
  }

Seguros:
  - Por defecto SOLO SIMULA: muestra qué haría. Para escribir hay que pasar --aplicar.
  - Antes de cambiar un producto revisa que el dato siga como estaba ("antes"); si alguien ya lo cambió, no lo toca.
  - "bazar" (devolver la categoría a libros de bazar) solo se aplica con --incluir-bazar: primero debe existir la nueva
    forma de marcar el bazar (etiqueta y lista de precios), o las tiendas dejan de ver qué libros están en oferta.
  - Nunca borra nada: las editoriales duplicadas se archivan.
  - Guarda en sync/cambios/registro/ cada valor anterior, para poder deshacer con --deshacer <archivo>.
  - Tope de productos por corrida (--max-productos, 5000 por defecto).

Secretos: ODOO_URL, ODOO_DB y un usuario con permiso de escritura en ODOO_WRITE_USER / ODOO_WRITE_API_KEY
(distinto del usuario de solo lectura de la sincronización nocturna).

Uso:
  python sync/aplicar_cambios.py                    # simula
  python sync/aplicar_cambios.py --aplicar          # escribe en el sistema
  python sync/aplicar_cambios.py --aplicar --incluir-bazar
  python sync/aplicar_cambios.py --deshacer sync/cambios/registro/2026-11-27_1530.enc --aplicar
"""
import argparse
import collections
import datetime as dt
import json
import io
import os
import re
import unicodedata
import shutil
import sys
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sync_odoo import Odoo, as_text, find_field, fields_get_es  # noqa: E402
import registro_seguro as rs  # noqa: E402

CAMBIOS = os.path.join(HERE, "cambios")
PENDIENTE = os.path.join(CAMBIOS, "pendiente.json")
TXT = ("char", "text")
RESUMEN = []   # líneas que la app muestra al terminar


def aviso(nivel, titulo, texto):
    """Anotación de GitHub (la app la lee con la API): nivel notice o error."""
    esc = lambda t: str(t).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::{nivel} title={esc(titulo).replace(':', '%3A').replace(',', '%2C')}::{esc(texto)}", file=sys.__stdout__, flush=True)


def limpio(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


class Escritor:
    """Escribe en el sistema (o solo cuenta, si simula) y anota cada valor anterior para poder deshacer."""

    def __init__(self, o, aplicar, maximo):
        self.o, self.aplicar, self.maximo = o, aplicar, maximo
        self.registro, self.productos = [], 0

    def write(self, model, ids, vals, antes):
        """antes: {id: {campo: valor anterior}}"""
        ids = list(ids)
        if not ids:
            return
        if model == "product.template":
            if self.productos + len(ids) > self.maximo:
                raise SystemExit(f"Se alcanzó el tope de {self.maximo:,} productos por corrida. Divide los cambios o sube --max-productos.")
            self.productos += len(ids)
        for i in ids:
            self.registro.append({"modelo": model, "id": i, "antes": antes.get(i, {}), "despues": vals})
        if self.aplicar:
            for k in range(0, len(ids), 200):
                self.o.call(model, "write", [ids[k:k + 200]], {"vals": vals})

    def create(self, model, vals):
        if not self.aplicar:
            return -1
        res = self.o.call(model, "create", [], {"vals_list": [vals]})
        nuevo = res[0] if isinstance(res, list) else res
        self.registro.append({"modelo": model, "id": nuevo, "creado": True, "despues": vals})
        return nuevo


def m2o_id(v):
    return v[0] if isinstance(v, (list, tuple)) and v else (v or False)


def aplicar_categorias(o, w, cambios, nombre):
    if not cambios:
        return
    cats = {limpio(c["complete_name"]): c["id"] for c in o.search_read_all("product.category", [], ["complete_name"])}
    ids = [c["id"] for c in cambios]
    actual = {p["id"]: p for p in o.call("product.template", "read", [ids], {"fields": ["categ_id", "display_name"]})}
    hechos = ya = falta = 0
    por_destino = {}
    for c in cambios:
        p = actual.get(c["id"])
        if not p:
            print(f"  ✗ producto {c['id']} ({c.get('titulo', '')}): ya no existe")
            falta += 1
            continue
        cat_actual = limpio(as_text(p["categ_id"]))
        if cat_actual != limpio(c["antes"]):
            print(f"  · {c.get('titulo') or p['display_name']}: ya no está en '{c['antes']}' (ahora '{cat_actual}'), no se toca")
            ya += 1
            continue
        destino = cats.get(limpio(c["despues"]))
        if not destino:
            print(f"  ✗ la categoría '{c['despues']}' no existe en el sistema")
            falta += 1
            continue
        por_destino.setdefault(destino, []).append((c["id"], m2o_id(p["categ_id"])))
    for destino, lista in por_destino.items():
        w.write("product.template", [i for i, _ in lista], {"categ_id": destino}, {i: {"categ_id": prev} for i, prev in lista})
        hechos += len(lista)
    linea = f"{nombre}: {hechos:,} productos {'cambiados' if w.aplicar else 'por cambiar'} · {ya:,} ya estaban distintos · {falta:,} con problema"
    print(linea); RESUMEN.append(linea)


def aplicar_autores(o, w, cambios, cfg):
    if not cambios:
        return
    pf = fields_get_es(o, "product.template", ["string", "type"])
    f = (cfg.get("campo_autor") and [cfg["campo_autor"]]) or find_field(pf, ["Autor", "AUTOR", "Autores"], TXT)
    if not f:
        print("Autores: no encontré el campo Autor (de texto) en los productos; no se cambia nada.")
        return
    f = f[0]
    total = 0
    for c in cambios:
        antes, despues = c["antes"], limpio(c["despues"])
        if not despues or antes == despues:
            continue
        prods = o.search_read_all("product.template", [[f, "=", antes]], [f])
        w.write("product.template", [p["id"] for p in prods], {f: despues}, {p["id"]: {f: p[f]} for p in prods})
        total += len(prods)
        print(f"  '{antes}' → '{despues}': {len(prods):,} productos")
    print(f"Autores: {total:,} productos {'cambiados' if w.aplicar else 'por cambiar'} (campo {f}). "
          "Si el nombre del producto repite el autor, ese nombre no se toca aquí.")
    RESUMEN.append(f"Autores: {total:,} productos {'cambiados' if w.aplicar else 'por cambiar'}")


# ---------------------------------------------------------------- reglas automáticas de formato de autor
_PUNT = re.compile(r"[.,;:'\"´`()\[\]\-_/&]+")


def _base(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", _PUNT.sub(" ", s)).strip()


def reglas_autor(o, cfg, reglas):
    """Arma cambios de autor seguros (sin decidir orden de nombres a ciegas):
    - varios: V.V.A.A → VARIOS AUTORES
    - comas: "BRADY,J" / "SMITH , L.J" → "BRADY, J" / "SMITH, L.J"; espacios dobles
    - minusculas: con coma → solo mayúsculas; sin coma → solo si ya existe en el sistema la misma persona como "APELLIDO, NOMBRE"."""
    f = cfg.get("campo_autor") or "x_studio_char_field_6jq_1jakal40e"
    grupos = o.call("product.template", "read_group", [[[f, "!=", False]], [f], [f]], {"lazy": False})
    V = {g[f]: g["__count"] for g in grupos if g.get(f)}
    buenas = {}
    for v, n in V.items():
        if v == v.upper() and "," in v and not re.search(r"\s,|,\S|\s{2,}", v):
            k = " ".join(sorted(_base(v).split()))
            if k not in buenas or n > V[buenas[k]]:
                buenas[k] = v
    out = []
    for v, n in V.items():
        nuevo = None
        if "varios" in reglas and v.strip() == "V.V.A.A":
            nuevo = "VARIOS AUTORES"
        elif v != v.upper() and "minusculas" in reglas:
            if "," in v:
                partes = [x.strip() for x in v.split(",")]
                # Dos o más autores "Nombre Apellido, Nombre Apellido": no se decide aquí (se revisa en la app)
                dos = len(partes) > 2 or (len(partes) == 2 and all(len(x.split()) >= 2 for x in partes)
                                          and _base(partes[0]).split()[0] not in ("DE", "DEL", "LA", "LAS", "LOS", "VAN", "VON", "DI", "DA", "LE"))
                nuevo = None if dos else re.sub(r"\s*,\s*", ", ", limpio(v)).upper()
            else:
                nuevo = buenas.get(" ".join(sorted(_base(v).split())))
        elif "comas" in reglas and (re.search(r"\s,|,\S", v) or re.search(r"\s{2,}", v) or v != v.strip()):
            nuevo = re.sub(r"\s*,\s*", ", ", limpio(v))
        if nuevo and nuevo != v:
            out.append({"antes": v, "despues": nuevo})
    print(f"Reglas de autor {sorted(reglas)}: {len(out):,} formas por corregir")
    return out


# ---------------------------------------------------------------- Fabricante (campo interno): formato y valores de relleno
def _sin_tildes_con_enie(s):
    s = str(s or "").replace("´", "'").replace("`", "'").replace("\u00a0", " ").replace("¥", "Ñ").replace("ñ", "\x00").replace("Ñ", "\x00")
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().replace("\x00", "Ñ")
    return re.sub(r"\s+", " ", s.replace("\u200e", "")).strip().upper()


RELLENO_FAB = ["S/F", "SIN FABRICANTE", "1", "."]


def reglas_fabricante(o, w, reglas):
    f = "x_fabricante"
    if "formato" in reglas:
        grupos = o.call("product.template", "read_group", [[[f, "!=", False]], [f], [f]], {"lazy": False})
        cambios = []
        for g in grupos:
            v = g.get(f)
            if v and v.strip() not in RELLENO_FAB:
                n = _sin_tildes_con_enie(v)
                if n and n != v:
                    cambios.append({"antes": v, "despues": n})
        print(f"Fabricante, formato: {len(cambios):,} formas")
        aplicar_autores(o, w, cambios, {"campo_autor": f})
    if "relleno" in reglas:
        prods = o.search_read_all("product.template", [[f, "in", RELLENO_FAB + [" S/F", "S/F "]]], [f])
        ids = [p["id"] for p in prods]
        prov = {}
        for i in range(0, len(ids), 5000):
            for s_ in o.search_read_all("product.supplierinfo", [["product_tmpl_id", "in", ids[i:i + 5000]]], ["product_tmpl_id", "partner_id"], order="sequence, id"):
                t = s_["product_tmpl_id"][0]
                if t not in prov and s_.get("partner_id"):
                    prov[t] = _sin_tildes_con_enie(s_["partner_id"][1])
        # Se usa la forma de Fabricante que ya tienen los demás productos de ese proveedor (si no hay, el nombre del proveedor)
        pids = set()
        for t, n in list(prov.items()):
            pids.add(n)
        cuenta = collections.defaultdict(collections.Counter)
        todos = o.search_read_all("product.supplierinfo", [], ["product_tmpl_id", "partner_id"], order="sequence, id")
        primero = {}
        for s_ in todos:
            t = (s_.get("product_tmpl_id") or [0])[0]
            if t and t not in primero and s_.get("partner_id"):
                primero[t] = _sin_tildes_con_enie(s_["partner_id"][1])
        fabs = o.search_read_all("product.template", [[f, "!=", False], [f, "not in", RELLENO_FAB]], [f])
        for p in fabs:
            if p["id"] in primero:
                cuenta[primero[p["id"]]][_sin_tildes_con_enie(p[f])] += 1
        for t, n in list(prov.items()):
            if cuenta.get(n):
                prov[t] = cuenta[n].most_common(1)[0][0]
        por = collections.defaultdict(list)
        for p in prods:
            if p["id"] in prov:
                por[prov[p["id"]]].append(p)
        total = 0
        for nuevo, ps in sorted(por.items(), key=lambda x: -len(x[1])):
            w.write("product.template", [p["id"] for p in ps], {f: nuevo}, {p["id"]: {f: p[f]} for p in ps})
            total += len(ps)
            print(f"  relleno → '{nuevo}': {len(ps):,} productos")
        sin = len(prods) - total
        print(f"Fabricante, relleno: {total:,} productos {'cambiados' if w.aplicar else 'por cambiar'}; {sin:,} sin proveedor en la ficha (se quedan igual)")
        RESUMEN.append(f"Fabricante relleno: {total:,}; sin proveedor {sin:,}")


def fabricante_por_proveedor(o, w, reglas):
    """reglas: [{"fabricante": "...", "proveedor": "...", "despues": "..."}]. Cambia Fabricante solo en los productos
    que hoy tienen ese Fabricante y cuyo proveedor principal (primero de la ficha) es ese proveedor."""
    f = "x_fabricante"
    total = 0
    for r in reglas:
        prods = o.search_read_all("product.template", [[f, "=", r["fabricante"]]], [f])
        ids = [p["id"] for p in prods]
        prim = {}
        for i in range(0, len(ids), 5000):
            for s_ in o.search_read_all("product.supplierinfo", [["product_tmpl_id", "in", ids[i:i + 5000]]], ["product_tmpl_id", "partner_id"], order="sequence, id"):
                t = s_["product_tmpl_id"][0]
                if t not in prim and s_.get("partner_id"):
                    prim[t] = s_["partner_id"][1]
        sel = [p for p in prods if prim.get(p["id"]) == r["proveedor"]]
        w.write("product.template", [p["id"] for p in sel], {f: r["despues"]}, {p["id"]: {f: p[f]} for p in sel})
        total += len(sel)
        print(f"  '{r['fabricante']}' comprado a '{r['proveedor']}' → '{r['despues']}': {len(sel):,} productos")
    print(f"Fabricante por proveedor: {total:,} productos {'cambiados' if w.aplicar else 'por cambiar'}")
    RESUMEN.append(f"Fabricante por proveedor: {total:,}")


def reglas_autor_interno(o, w):
    """Autor interno (ficha, x_studio_variedad): MAYÚSCULAS sin tildes (con Ñ), comas "APELLIDO, NOMBRE",
    V.V.A.A → VARIOS AUTORES, ANONIMO → SIN AUTOR. Metadatos no se toca."""
    f = "x_studio_variedad"
    grupos = o.call("product.template", "read_group", [[[f, "!=", False]], [f], [f]], {"lazy": False})
    cambios = []
    for g in grupos:
        v = g.get(f)
        if not v or not v.strip():
            continue
        b = _sin_tildes_con_enie(v)
        if re.fullmatch(r"V\.?\s?V\.?\s?A\.?\s?A\.?", b):
            n = "VARIOS AUTORES"
        elif b in ("ANONIMO",):
            n = "SIN AUTOR"
        else:
            n = re.sub(r"\s*,\s*", ", ", b).strip(" ,")
        if n and n != v:
            cambios.append({"antes": v, "despues": n})
    print(f"Autor interno: {len(cambios):,} formas")
    aplicar_autores(o, w, cambios, {"campo_autor": f})


def cambio_por_ids(o, w, regla):
    """regla: {"campo", "ids", "antes", "despues"}: cambia solo esos productos y solo si hoy tienen el valor "antes"."""
    f = regla["campo"]
    prods = []
    for i in range(0, len(regla["ids"]), 5000):
        prods += o.search_read_all("product.template", [["id", "in", regla["ids"][i:i + 5000]], [f, "=", regla["antes"]]], [f])
    w.write("product.template", [p["id"] for p in prods], {f: regla["despues"]}, {p["id"]: {f: p[f]} for p in prods})
    print(f"Por lista: '{regla['antes']}' → '{regla['despues']}' en {f}: {len(prods):,} de {len(regla['ids']):,} productos {'cambiados' if w.aplicar else 'por cambiar'}")
    RESUMEN.append(f"Por lista {regla['despues']}: {len(prods):,}")


TIPO_LIBRO = re.compile(r"^(novela|libro|literatura|cl[aá]sico|c[oó]mic|edad|saga|narrativa|para beb|tarot y|manga|juego de tronos)", re.I)


def cierre_sinopsis(s):
    """Las frases finales que ya se agregaron (saga y tomo, tipo de libro, edad), para conservarlas al poner la sinopsis."""
    limpio_s = re.sub(r"<[^>]+>", "", s or "").strip()
    bloque = [b.strip() for b in re.split(r"\n\s*\n", limpio_s) if b.strip()]
    ultimo = bloque[-1] if bloque else ""
    if len(bloque) == 1 and ", de " not in ultimo and ". " not in ultimo and not TIPO_LIBRO.match(ultimo):
        return ""
    fin = []
    for f in reversed(re.split(r"(?<=\.)\s+", ultimo)):
        if TIPO_LIBRO.match(f) and ", de " not in f and len(f.split()) <= 14:
            fin.insert(0, f)
        else:
            break
    return " ".join(fin)


def sinopsis_por_ref(o, w, regla):
    """regla: {"textos": {ref: sinopsis}, "cierre": {ref: frase final corregida}}. Solo cambia si la de hoy sigue siendo corta
    (menos de 45 palabras); si alguien ya la completó, no la toca. Conserva saga, tomo, tipo de libro y edad."""
    textos, cierre = regla["textos"], regla.get("cierre") or {}
    prods = o.search_read_all("product.template", [["default_code", "in", list(textos)]], ["default_code", "x_studio_sinopsis"])
    n = saltados = 0
    for p in prods:
        ref, hoy = p["default_code"], p["x_studio_sinopsis"] or ""
        if len(re.sub(r"<[^>]+>", " ", hoy).split()) >= 45:
            saltados += 1
            continue
        fin = cierre.get(ref) or cierre_sinopsis(hoy)
        nuevo = textos[ref].strip() + ("\n\n" + fin if fin else "")
        w.write("product.template", [p["id"]], {"x_studio_sinopsis": nuevo}, {p["id"]: {"x_studio_sinopsis": p["x_studio_sinopsis"]}})
        n += 1
    print(f"Sinopsis: {n:,} de {len(textos):,} {'escritas' if w.aplicar else 'por escribir'}; {saltados} ya estaban completas; {len(textos) - len(prods)} sin encontrar.")
    RESUMEN.append(f"Sinopsis: {n:,}; {saltados} saltadas")


def isbn_por_ref(o, w, mapa):
    """mapa: {ref: isbn}. Pone el ISBN solo donde hoy está vacío o repite la referencia, y si ningún otro producto lo usa.
    No cambia el código de barras: eso se hace al escanear el libro."""
    def valido(x):
        return len(x) == 13 and x.isdigit() and sum(int(c) * (3 if k % 2 else 1) for k, c in enumerate(x)) % 10 == 0
    prods = o.search_read_all("product.template", [["default_code", "in", list(mapa)]], ["default_code", "x_studio_isbn"])
    usados = {}
    for campo in ("barcode", "x_studio_isbn"):
        for q in o.search_read_all("product.template", [[campo, "in", list(mapa.values())], ["active", "in", [True, False]]], ["default_code", campo]):
            usados.setdefault(q[campo], set()).add(q["default_code"])
    n = saltados = 0
    for p in prods:
        ref, isbn = p["default_code"], mapa[p["default_code"]]
        if not valido(isbn) or (p["x_studio_isbn"] or ref) != ref or usados.get(isbn, set()) - {ref}:
            saltados += 1
            continue
        w.write("product.template", [p["id"]], {"x_studio_isbn": isbn}, {p["id"]: {"x_studio_isbn": p["x_studio_isbn"]}})
        n += 1
    print(f"ISBN: {n:,} de {len(mapa):,} {'puestos' if w.aplicar else 'por poner'}; {saltados} saltados.")
    RESUMEN.append(f"ISBN: {n:,}; {saltados} saltados")


def fabricante_lista(o, w, regla):
    """Llena "Fabricante (lista)" (x_fabricante_id → x_fabricantes) con el Fabricante de texto, solo donde está vacío.
    No crea fabricantes nuevos: usa la lista que ya existe. regla: {"corregir": {texto: texto bueno}, "omitir": [..]}"""
    corr, omitir = regla.get("corregir") or {}, set(regla.get("omitir") or [])
    lista = {r["x_name"]: r["id"] for r in o.search_read_all("x_fabricantes", [], ["x_name"])}
    prods = o.search_read_all("product.template", [["x_fabricante", "!=", False], ["x_fabricante_id", "=", False]], ["x_fabricante"])
    grupos, sin = collections.defaultdict(list), collections.Counter()
    for p in prods:
        t = p["x_fabricante"]
        if t in omitir:
            continue
        dest = corr.get(t, t)
        if dest in lista:
            grupos[(t, dest)].append(p["id"])
        else:
            sin[t] += 1
    n = 0
    for (t, dest), ids in grupos.items():
        vals = {"x_fabricante_id": lista[dest]}
        if dest != t:
            vals["x_fabricante"] = dest
        w.write("product.template", ids, vals, {i: {"x_fabricante_id": False, "x_fabricante": t} for i in ids})
        n += len(ids)
    print(f"Fabricante (lista): {n:,} de {len(prods):,} productos vacíos {'llenados' if w.aplicar else 'por llenar'}.")
    if sin:
        print("Sin fabricante en la lista (no se tocan):", ", ".join(f"{k} ({v})" for k, v in sin.most_common(30)))
    RESUMEN.append(f"Fabricante (lista): {n:,} productos; {sum(sin.values()):,} sin fabricante en la lista")


def autor_lista(o, w, regla):
    """Llena "Autor (lista)" (x_autor_id → x_autores) con el autor de texto (x_studio_variedad) en los libros, solo donde está vacío.
    S/V o vacío → SIN AUTOR. Crea en la lista los autores que falten. regla: {"categoria": "2006 LIBROS"}"""
    cat = regla.get("categoria", "2006 LIBROS")
    lista = {r["x_name"]: r["id"] for r in o.search_read_all("x_autores", [], ["x_name"])}
    prods = o.search_read_all("product.template", [["categ_id.complete_name", "=like", cat + "%"], ["x_autor_id", "=", False]],
                              ["x_studio_variedad"])
    grupos = collections.defaultdict(list)
    for p in prods:
        t = limpio(p["x_studio_variedad"] or "")
        if not t or t.upper() in ("S/V", "FALSE"):
            t = "SIN AUTOR"
        grupos[t].append(p["id"])
    nuevos = [n for n in grupos if n not in lista]
    print(f"Autor (lista): {len(prods):,} libros sin autor de lista; {len(grupos):,} autores distintos, {len(nuevos):,} nuevos en la lista.")
    if w.aplicar:
        for k in range(0, len(nuevos), 500):
            res = o.call("x_autores", "create", [], {"vals_list": [{"x_name": n} for n in nuevos[k:k + 500]]})
            for n, i in zip(nuevos[k:k + 500], res):
                lista[n] = i
    n = 0
    for t, ids in grupos.items():
        w.write("product.template", ids, {"x_autor_id": lista.get(t, -1)}, {})
        n += len(ids)
    w.registro = [{"modelo": "product.template", "campo": "x_autor_id", "nota": "antes vacío", "ids": [i for v in grupos.values() for i in v]}]
    print(f"Autor (lista): {n:,} libros {'llenados' if w.aplicar else 'por llenar'}.")
    print("Más frecuentes:", ", ".join(f"{k} ({len(v)})" for k, v in sorted(grupos.items(), key=lambda x: -len(x[1]))[:15]))
    RESUMEN.append(f"Autor (lista): {n:,} libros; {len(nuevos):,} autores nuevos en la lista")


def autor_por_ids(o, w, cambios):
    """Cambia el autor interno (x_studio_variedad) y "Autor (lista)" (x_autor_id) producto por producto,
    solo si el autor de texto sigue siendo el de "antes". Crea en la lista los autores que falten."""
    lista = {r["x_name"]: r["id"] for r in o.search_read_all("x_autores", [], ["x_name"])}
    ids = [c["id"] for c in cambios]
    actual = {p["id"]: p for p in o.call("product.template", "read", [ids], {"fields": ["x_studio_variedad", "x_autor_id"]})}
    grupos, saltados = collections.defaultdict(list), 0
    for c in cambios:
        p = actual.get(c["id"])
        if not p or limpio(p["x_studio_variedad"]) != limpio(c["antes"]):
            saltados += 1
            continue
        grupos[c["despues"]].append(c["id"])
    nuevos = [n for n in grupos if n not in lista]
    if w.aplicar and nuevos:
        res = o.call("x_autores", "create", [], {"vals_list": [{"x_name": n} for n in nuevos]})
        lista.update(dict(zip(nuevos, res)))
    n = 0
    for nombre, pids in grupos.items():
        w.write("product.template", pids, {"x_studio_variedad": nombre, "x_autor_id": lista.get(nombre, -1)},
                {i: {"x_studio_variedad": actual[i]["x_studio_variedad"], "x_autor_id": m2o_id(actual[i]["x_autor_id"])} for i in pids})
        n += len(pids)
    print(f"Autor por producto: {n:,} {'cambiados' if w.aplicar else 'por cambiar'}; {saltados} saltados (ya los cambió alguien); {len(nuevos)} autores nuevos en la lista.")
    print("Resultado:", ", ".join(f"{k} ({len(v)})" for k, v in sorted(grupos.items(), key=lambda x: -len(x[1]))[:12]))
    RESUMEN.append(f"Autor por producto: {n:,}; {saltados} saltados; {len(nuevos)} autores nuevos")


MARCAS = [
    (re.compile(r"^\s*(BAZ\s+)?Z\s+(?=\S)"), ""),          # "Z " (y "BAZ Z ") al inicio
    (re.compile(r"^\s*BAZ\s+"), ""),                                # "BAZ " al inicio
    (re.compile(r"^\s*XX\*?\s*NO PEDIR\s*"), ""),
    (re.compile(r"\s*\bLIQ\b\.?"), " "),
    (re.compile(r"\s*\bLIQUIDACION\b(?!ES)"), " "),
    (re.compile(r"\s*\bDESCATALOGADO\b"), " "),
    (re.compile(r"\s*\bDESCONTINUA(R|DO)\b"), " "),
]

def sin_marcas(s):
    t = (s or "").replace("¤", "Ñ").replace("¥", "Ñ")
    for rx, rep in MARCAS:
        t = rx.sub(rep, t)
    return re.sub(r"\s+", " ", t).strip()


def limpiar_marcas(o, w):
    """Quita marcas viejas de liquidación (Z, BAZ, LIQ, LIQUIDACION, DESCATALOGADO...), arregla ¤/¥ y espacios
    en el nombre y en NOMBRE DEL LIBRO de Metadatos. No toca categorías ni precios."""
    TIT = "x_studio_char_field_49b_1jakalh9u"
    prods = o.search_read_all("product.template", [["active", "in", [True, False]]], ["name", TIT])
    n_nom = n_tit = 0
    ej = collections.defaultdict(list)
    por_valores = collections.defaultdict(list)
    for p in prods:
        vals, antes = {}, {}
        for campo in ("name", TIT):
            v = p.get(campo) or ""
            if not v:
                continue
            nv = sin_marcas(v)
            if nv and nv != v:
                vals[campo] = nv
                antes[campo] = v
        if not vals:
            continue
        if "name" in vals:
            n_nom += 1
        if TIT in vals:
            n_tit += 1
        clave = "marca" if any(re.sub(r"\s+", " ", antes[k]).strip().replace("¤", "Ñ").replace("¥", "Ñ") != vals[k] for k in vals) else "espacios/Ñ"
        if len(ej[clave]) < 12 and "name" in vals:
            ej[clave].append(f"{antes['name']!r} → {vals['name']!r}")
        w.write("product.template", [p["id"]], vals, {p["id"]: antes})
    print(f"Marcas: {n_nom:,} nombres y {n_tit:,} títulos de Metadatos {'limpiados' if w.aplicar else 'por limpiar'}.")
    for k, v in ej.items():
        print(f"  Ejemplos ({k}):")
        for e in v:
            print("    ", e)
    RESUMEN.append(f"Marcas: {n_nom:,} nombres, {n_tit:,} títulos de Metadatos")


def sello_baz(o, w, filas, validos=("BAZ",)):
    """Cambia el sello BAZ por el sello original propuesto y la EDITORIAL de Metadatos que dice BAZ."""
    ED = "x_studio_char_field_5p6_1jakala7o"
    marcas = {r["name"].strip(): r["id"] for r in o.search_read_all("product.brand", [], ["name"])}
    ids = [f["id"] for f in filas]
    actual = {}
    for k in range(0, len(ids), 2000):
        for p in o.call("product.template", "read", [ids[k:k + 2000]], {"fields": ["brand_id", ED]}):
            actual[p["id"]] = p
    grupos, falta, saltados, n_meta = collections.defaultdict(list), collections.Counter(), 0, 0
    for f in filas:
        p = actual.get(f["id"])
        if not p or (p["brand_id"] or [0, ""])[1].strip() not in validos:
            saltados += 1
            continue
        if f["sello"] not in marcas:
            falta[f["sello"]] += 1
            continue
        meta = f["meta"] if (p.get(ED) or "").strip().upper() == "BAZ" and f["meta"] else None
        grupos[(f["sello"], meta)].append(f["id"])
    n = 0
    for (s, meta), pids in grupos.items():
        vals = {"brand_id": marcas[s]}
        if meta:
            vals[ED] = meta
            n_meta += len(pids)
        w.write("product.template", pids, vals, {i: {"brand_id": m2o_id(actual[i]["brand_id"]), ED: actual[i].get(ED)} for i in pids})
        n += len(pids)
    print(f"Sello BAZ: {n:,} libros {'cambiados' if w.aplicar else 'por cambiar'} ({n_meta:,} también en la EDITORIAL de Metadatos); {saltados} ya no eran BAZ.")
    if falta:
        print("Sellos que no existen en la lista de Brand (no se tocan):", ", ".join(f"{k} ({v})" for k, v in falta.most_common(20)))
    RESUMEN.append(f"Sello BAZ: {n:,} libros; {n_meta:,} en Metadatos")


def archivar_no_usar(o, w):
    """Archiva los productos cuyo nombre dice NO USAR y no tienen existencia (ni positiva ni negativa)."""
    prods = o.search_read_all("product.template", [["name", "ilike", "NO USAR"], ["active", "=", True]], ["name", "qty_available", "type"])
    arch = [p for p in prods if not p.get("qty_available")]
    quedan = [p for p in prods if p.get("qty_available")]
    if arch:
        w.registro += [{"modelo": "product.template", "id": p["id"], "antes": {"active": True}, "despues": {"active": False}} for p in arch]
        if w.aplicar:
            ids = [p["id"] for p in arch]
            for k in range(0, len(ids), 200):
                o.call("product.template", "write", [ids[k:k + 200]], {"vals": {"active": False}})
    print(f"NO USAR: {len(arch)} {'archivados' if w.aplicar else 'por archivar'}; {len(quedan)} no se archivan porque tienen existencia:",
          ", ".join(f"{p['name']} ({p['qty_available']:g})" for p in quedan[:20]))
    RESUMEN.append(f"NO USAR: {len(arch)} archivados; {len(quedan)} con existencia")


def etiquetar_liquidados(o, w, regla):
    """Pone la etiqueta de liquidación antigua a todo lo que tuvo sello o marca de liquidación."""
    nombre = regla["etiqueta"]
    marca = re.compile(r"^\s*(BAZ\s+)?Z\s+\S|\bLIQ\b|LIQUIDACION(?!ES)|DESCATALOGADO|DESCONTINUA|^\s*BAZ\s|XX\*?\s*NO PEDIR")
    ids = set(regla.get("ids") or [])
    ruta = os.path.join(CAMBIOS, "registro", regla["registro"])
    for c in rs.leer(ruta)["cambios"]:
        a = c.get("antes", {})
        if "brand_id" in a or any(marca.search(str(a.get(k) or "").upper()) for k in ("name", "x_studio_char_field_49b_1jakalh9u")):
            ids.add(c["id"])
    liq = ["BAZ", "60LIQ", "LIQUIDACION", "LASERLIGHT LIQUIDACION", "WMN LIQUIDACION", "LIQ ARIEL", "LIQ RBA INTEGRAL", "LIQ SIRPUS"]
    for p in o.search_read_all("product.template", [["brand_id.name", "in", liq], ["active", "in", [True, False]]], ["id"]):
        ids.add(p["id"])
    tag = o.call("product.tag", "search", [[["name", "=", nombre]]])
    if tag:
        tag = tag[0]
    elif w.aplicar:
        tag = o.call("product.tag", "create", [], {"vals_list": [{"name": nombre}]})
        tag = tag[0] if isinstance(tag, list) else tag
    ids = sorted(ids)
    if w.aplicar:
        for k in range(0, len(ids), 500):
            o.call("product.template", "write", [ids[k:k + 500]], {"vals": {"product_tag_ids": [(4, tag)]}, "context": {"active_test": False}})
    w.registro.append({"modelo": "product.tag", "id": tag, "etiqueta": nombre, "productos": ids})
    print(f"Etiqueta '{nombre}': {len(ids):,} productos {'etiquetados' if w.aplicar else 'por etiquetar'}.")
    RESUMEN.append(f"Etiqueta {nombre}: {len(ids):,} productos")


def titulo_formato(o, w, filas):
    """Llena Título (x_titulo), Formato (x_formato) y el nombre nuevo, producto por producto,
    solo si el nombre sigue siendo el de "antes"."""
    ids = [f["id"] for f in filas]
    actual = {}
    for i in range(0, len(ids), 2000):
        for p in o.call("product.template", "read", [ids[i:i + 2000]], {"fields": ["name", "x_titulo", "x_formato", "brand_id", "x_studio_variedad"]}):
            actual[p["id"]] = p
    n = saltados = 0
    ejemplos = []
    for f in filas:
        p = actual.get(f["id"])
        if not p or (p["name"] or "").strip() != f["antes"].strip():
            saltados += 1
            continue
        # Nombre: TÍTULO (FORMATO) — AUTOR [SELLO], armado con los datos de la ficha en este momento
        autor = (p["x_studio_variedad"] or "").strip()
        sello = (p["brand_id"] or [0, ""])[1].strip()
        nombre = f["titulo"] + (f' ({f["formato"]})' if f.get("formato") else "")
        if autor and autor.upper() not in ("SIN AUTOR", "S/V"):
            nombre += f" — {autor}"
        if sello and sello.upper() not in ("S/M", "SM", "BAZ", "S/E") and "LIQ" not in sello.upper():
            nombre += f" [{sello}]"
        f["nombre"] = nombre
        vals = {"name": nombre, "x_titulo": f["titulo"], "x_formato": f.get("formato") or False}
        w.write("product.template", [f["id"]], vals,
                {f["id"]: {"name": p["name"], "x_titulo": p["x_titulo"] or False, "x_formato": p["x_formato"] or False}})
        n += 1
        if len(ejemplos) < 15:
            ejemplos.append(f'{p["name"]}  ->  {f["nombre"]}')
    print(f"Título y formato: {n:,} {'cambiados' if w.aplicar else 'por cambiar'}; {saltados} saltados (el nombre ya cambió).")
    for e in ejemplos:
        print("  ", e)
    RESUMEN.append(f"Título y formato: {n:,}; {saltados} saltados")


def titulos_es(o, w, pares):
    """Título desde el nombre en español, confirmado por ISBN en catálogo abierto. Solo escribe si el resultado
    es el mismo que se revisó (huella) y el libro sigue sin Título."""
    import hashlib, json, time, urllib.request
    import titulo_es as T
    TIT = "x_studio_char_field_49b_1jakalh9u"
    esperado = {int(i): h for i, h in pares}
    ids = list(esperado)
    ps = []
    for i in range(0, len(ids), 2000):
        ps += o.call("product.template", "read", [ids[i:i + 2000]], {"fields": ["name", "x_titulo", "x_formato", TIT, "x_studio_variedad", "brand_id", "barcode"], "context": {"lang": "es_GT"}})
    isbn = sorted({p["barcode"] for p in ps if re.fullmatch(r"97[89]\d{10}", p["barcode"] or "")})
    ol = {}
    for k in range(0, len(isbn), 50):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://openlibrary.org/api/books?format=json&jscmd=data&bibkeys=" + ",".join("ISBN:" + i for i in isbn[k:k + 50]), headers={"User-Agent": "catalogo-interno/1.0"}), timeout=40) as r:
                for kk, v in json.loads(r.read().decode()).items():
                    ol[kk[5:]] = (v.get("title") or "") + ((": " + v["subtitle"]) if v.get("subtitle") else "")
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.7)
    n = saltados = 0
    for p in ps:
        d = {"nombre_es": p["name"], "sello": (p["brand_id"] or [0, ""])[1], "autor": p["x_studio_variedad"] or "", "formato": p["x_formato"] or "", "meta_titulo": p.get(TIT) or ""}
        g, por, t, fm = T.decidir(d, ol.get(p["barcode"] or "", ""), con_meta=False)
        if p["x_titulo"] or g != "aplicar" or hashlib.sha1((t + "|" + (fm or "")).encode()).hexdigest()[:12] != esperado[p["id"]]:
            saltados += 1
            continue
        w.write("product.template", [p["id"]], {"x_titulo": t, "x_formato": fm or False},
                {p["id"]: {"name": p["name"], "x_titulo": False, "x_formato": p["x_formato"] or False}})
        n += 1
    print(f"Títulos desde el nombre: {n:,} {'cambiados' if w.aplicar else 'por cambiar'}; {saltados} saltados.")
    RESUMEN.append(f"Títulos desde el nombre: {n:,}; {saltados} saltados")


def metadatos_publico(o, w):
    """Metadatos (lo que leen la web y el chatbot): título, autor y editorial en forma pública, desde los datos internos."""
    import publico
    T, A, E = "x_studio_char_field_49b_1jakalh9u", "x_studio_char_field_6jq_1jakal40e", "x_studio_char_field_5p6_1jakala7o"
    ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False]],
                           ["x_titulo", "x_formato", "x_studio_variedad", "brand_id", T, A, E])
    ta = publico.tildes(p.get(A) for p in ps)
    n = collections.Counter()
    for p in ps:
        vals = {}
        t = publico.titulo({"titulo": p["x_titulo"], "formato": p["x_formato"] or ""})
        a = publico.autor(p["x_studio_variedad"], ta)
        e = publico.sello((p["brand_id"] or [0, ""])[1])
        if t and t != (p.get(T) or ""):
            vals[T] = t
        if a and a != (p.get(A) or ""):
            vals[A] = a
        if e and e != (p.get(E) or ""):
            vals[E] = e
        if not vals:
            continue
        for k in vals:
            n[k] += 1
        w.write("product.template", [p["id"]], vals, {p["id"]: {k: p.get(k) or False for k in vals}})
    print(f"Metadatos: {n[T]:,} títulos, {n[A]:,} autores y {n[E]:,} editoriales {'cambiados' if w.aplicar else 'por cambiar'} de {len(ps):,} libros")
    RESUMEN.append(f"Metadatos: {n[T]:,} títulos, {n[A]:,} autores, {n[E]:,} editoriales")


def tipo_portada(o, w):
    """Metadatos · TIPO PORTADA: pocos valores claros, a partir del Formato interno y de lo que ya traía el campo."""
    TP = "x_studio_char_field_29i_1jakakkfm"
    INT = {"TD": "Tapa dura", "BOLSILLO": "Bolsillo", "CARTONE": "Cartoné", "ESTUCHE": "Estuche", "POP-UP": "Pop-up", "+CD": "Con CD", "INTERACTIVO": "Interactivo"}
    def norma(v):
        s = (v or "").strip().lower()
        if not s:
            return ""
        if "hardcover" in s or "pasta dura" in s or "tapa dura" in s or s in ("hardback", "cartoné con sobrecubierta"):
            return "Tapa dura"
        if "mass" in s or "pocket" in s or "bolsillo" in s:
            return "Bolsillo"
        if "board" in s or "carton" in s or "cartón" in s or "cartoné" in s:
            return "Cartoné"
        if "paperback" in s or "pasta blanda" in s or "tapa blanda" in s or "rústica" in s or "rustica" in s or s == "softcover":
            return "Tapa blanda"
        return v.strip()
    ps = o.search_read_all("product.template", [["categ_id.complete_name", "=like", "2006 LIBROS%"], "|", [TP, "!=", False], ["x_formato", "!=", False]], ["x_formato", TP])
    grupos = collections.defaultdict(list)
    for p in ps:
        nuevo = INT.get(p["x_formato"] or "") or norma(p.get(TP))
        if nuevo and nuevo != (p.get(TP) or ""):
            grupos[(p.get(TP) or False, nuevo)].append(p["id"])
    n = 0
    for (antes, nuevo), ids in sorted(grupos.items(), key=lambda kv: -len(kv[1])):
        for i in range(0, len(ids), 500):
            w.write("product.template", ids[i:i + 500], {TP: nuevo}, {x: {TP: antes} for x in ids[i:i + 500]})
        n += len(ids)
        print(f"  {len(ids):>6,}  {antes or '(vacío)'}  →  {nuevo}")
    print(f"Tipo de portada: {n:,} {'cambiados' if w.aplicar else 'por cambiar'} de {len(ps):,}")
    RESUMEN.append(f"Tipo de portada: {n:,}")


REGLA_NOMBRE = """for r in records:
    cat = r.categ_id.complete_name or ''
    if r.x_titulo and cat.startswith('2006 LIBROS'):
        n = r.x_titulo.strip()
        if r.x_formato:
            n += ' (%s)' % r.x_formato
        a = (r.x_autor_id.x_name or r.x_studio_variedad or '').strip()
        if a and a.upper() not in ('SIN AUTOR', 'S/V'):
            n += ' — ' + a
        s = (r.brand_id.name or '').strip()
        if s and s.upper() not in ('S/M', 'SM', 'BAZ', 'S/E', 'DESCATALOGADO') and 'LIQ' not in s.upper():
            n += ' [%s]' % s
        for lg in ('es_GT', 'en_US'):
            rl = r.with_context(lang=lg)
            if rl.name != n:
                rl.write({'name': n})
"""


def regla_nombre(o, w, accion):
    """La regla que arma el nombre del libro lo escribe en los dos idiomas."""
    antes = o.call("ir.actions.server", "read", [[accion]], {"fields": ["code"]})[0]["code"]
    print("Regla del nombre, código anterior:\n" + antes)
    if w.aplicar and antes != REGLA_NOMBRE:
        w.registro.append({"modelo": "ir.actions.server", "id": accion, "antes": {"code": antes}, "despues": {"code": REGLA_NOMBRE}})
        o.call("ir.actions.server", "write", [[accion]], {"vals": {"code": REGLA_NOMBRE}})
    RESUMEN.append("Regla del nombre: en los dos idiomas")


def nombre_es(o, w):
    """Copia al español el nombre nuevo de los libros (quedó escrito solo en inglés)."""
    ids = o.call("product.template", "search", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False]]])
    n = 0
    for i in range(0, len(ids), 2000):
        lote = ids[i:i + 2000]
        en = {p["id"]: p["name"] for p in o.call("product.template", "read", [lote], {"fields": ["name"], "context": {"lang": "en_US"}})}
        es = {p["id"]: p["name"] for p in o.call("product.template", "read", [lote], {"fields": ["name"], "context": {"lang": "es_GT"}})}
        for x in lote:
            if en.get(x) and en[x] != es.get(x) and (" — " in en[x] or "[" in en[x] or " — " not in (es.get(x) or "")):
                n += 1
                w.productos += 1
                w.registro.append({"modelo": "product.template", "id": x, "idioma": "es_GT", "antes": {"name": es.get(x)}, "despues": {"name": en[x]}})
                if w.aplicar:
                    o.call("product.template", "write", [[x]], {"vals": {"name": en[x]}, "context": {"lang": "es_GT"}})
    print(f"Nombre en español: {n:,} {'cambiados' if w.aplicar else 'por cambiar'} de {len(ids):,}")
    RESUMEN.append(f"Nombre en español: {n:,}")


def probar_regla(o, w):
    """Prueba la regla del nombre en un libro sin existencia: se le cambia el nombre y la regla debe devolverlo."""
    p = o.call("product.template", "search_read", [[["categ_id.complete_name", "=like", "2006 LIBROS%"], ["x_titulo", "!=", False], ["qty_available", "=", 0]]], {"fields": ["name"], "limit": 1, "context": {"lang": "en_US"}})[0]
    antes_es = o.call("product.template", "read", [[p["id"]]], {"fields": ["name"], "context": {"lang": "es_GT"}})[0]["name"]
    print("Prueba: inglés =", p["name"][:60], "| español antes =", antes_es[:60])
    if not w.aplicar:
        return
    try:
        o.call("product.template", "write", [[p["id"]]], {"vals": {"name": "PRUEBA REGLA"}, "context": {"lang": "es_GT"}})
    finally:
        for lg in ("es_GT", "en_US"):
            print("Prueba: después", lg, "=", o.call("product.template", "read", [[p["id"]]], {"fields": ["name"], "context": {"lang": lg}})[0]["name"][:60])
    RESUMEN.append("Prueba de la regla hecha")


def aplicar_editoriales(o, w, cambios, cfg):
    if not cambios:
        return
    pf = fields_get_es(o, "product.template", ["string", "type", "relation"])
    f = (cfg.get("campo_editorial") and [cfg["campo_editorial"]]) or find_field(pf, ["Editorial", "Brand", "Marca"], TXT + ("many2one",))
    if not f:
        print("Editoriales: no encontré el campo Editorial/Brand en los productos; no se cambia nada.")
        return
    f = f[0]
    if pf[f].get("type") != "many2one":   # editorial de texto: igual que autores
        aplicar_autores(o, w, [{"antes": a, "despues": c["despues"]} for c in cambios for a in c["antes"]], dict(cfg, campo_autor=f))
        return
    modelo = pf[f]["relation"]
    mf = o.call(modelo, "fields_get", [], {"attributes": ["type"]})
    archivable = "active" in mf
    total = 0
    for c in cambios:
        despues = limpio(c["despues"])
        nombres = [n for n in c["antes"] if n != despues]
        regs = o.call(modelo, "search_read", [[["name", "in", nombres + [despues]]]], {"fields": ["name"], "context": {"active_test": False}})
        destino = next((r for r in regs if r["name"] == despues), None)
        if not destino:
            # La más usada pasa a llamarse bien (no se crea otra editorial)
            usadas = sorted(regs, key=lambda r: -o.call("product.template", "search_count", [[[f, "=", r["id"]]]]))
            if usadas:
                destino = usadas[0]
                w.write(modelo, [destino["id"]], {"name": despues}, {destino["id"]: {"name": destino["name"]}})
                print(f"  Editorial '{destino['name']}' se renombra '{despues}'")
            else:
                print(f"  ✗ no encontré en el sistema ninguna editorial llamada {nombres}")
                continue
        otras = [r for r in regs if r["id"] != destino["id"]]
        if not otras:
            continue
        prods = o.search_read_all("product.template", [[f, "in", [r["id"] for r in otras]]], [f])
        w.write("product.template", [p["id"] for p in prods], {f: destino["id"]}, {p["id"]: {f: m2o_id(p[f])} for p in prods})
        if archivable:
            w.write(modelo, [r["id"] for r in otras], {"active": False}, {r["id"]: {"active": True} for r in otras})
        total += len(prods)
        print(f"  {', '.join(repr(r['name']) for r in otras)} → '{despues}': {len(prods):,} productos" + (" (las sobrantes se archivan)" if archivable else ""))
    print(f"Editoriales: {total:,} productos {'cambiados' if w.aplicar else 'por cambiar'} (campo {f}, lista {modelo}).")
    RESUMEN.append(f"Editoriales: {total:,} productos {'cambiados' if w.aplicar else 'por cambiar'}")


# ---- marcas viejas en los dos idiomas (solo el nombre; nunca la categoría ni Metadatos)
MARCAS_NOMBRE = [
    (re.compile(r"^\s*(BAZ\s+)?Z\s+(?=\S)"), ""),
    (re.compile(r"^\s*BAZ\s+"), ""),
    (re.compile(r"\s*\bLIQ\b\.?"), " "),
    (re.compile(r"\s*\bLIQUIDACION\b(?!ES)"), " "),
    (re.compile(r"\s*\[\s*DESCATALOGADO\s*\]"), " "),          # sello viejo al final del nombre del libro
    (re.compile(r"\s*\bDESCATALOGADO\b"), " "),
]
NO_ES_MARCA = {"GENERACION", "MUNDIAL", "WAR", "BALL", "PLAN", "CLASE"}


ENIE = re.compile(r"(?<=[A-Za-zÁÉÍÓÚÜáéíóúü])([¥¤])(?=[AEIOUaeiouÁÉÍÓÚáéíóú])")


def con_enie(s):
    """Recupera la Ñ que quedó como ¥ o ¤ (símbolos del sistema anterior). Solo cuando va entre una letra
    y una vocal, como en ENSUE¥O; lo demás (p. ej. ENTR¥WAY) se deja igual para revisarlo a mano."""
    def r(m):
        ant = m.string[m.start() - 1]
        return "ñ" if ant.islower() else "Ñ"
    return ENIE.sub(r, s or "")


def sin_marcas_nombre(s):
    """Quita la marca vieja de liquidación del nombre. La Z se quita al inicio y también cuando va
    como 2.ª o 3.ª palabra detrás del sello o del código (p. ej. «2HA Z B28538…», «26CB CA160 Z …»).
    No toca títulos como «GENERACION Z —», «DE LA A A LA Z» ni el código «M A Z 0»."""
    t = con_enie(s)
    for rx, rep in MARCAS_NOMBRE:
        t = rx.sub(rep, t)
    tk = t.split()
    for i in (1, 2):
        if len(tk) > i + 1 and tk[i] == "Z" and tk[i + 1] != "—":
            if tk[i - 1].upper() in NO_ES_MARCA or len(tk[0]) > 6:
                continue
            if i == 2 and tk[0] == "M" and tk[1] == "A":
                continue
            del tk[i]
            break
    return " ".join(tk)


def marcas_idiomas(o, w):
    """Limpia las marcas viejas del nombre en español y en inglés, cada idioma con su propio texto."""
    ids = o.call("product.template", "search", [[]])
    n = {"es_GT": 0, "en_US": 0}
    fallos = 0
    for i in range(0, len(ids), 4000):
        lote = ids[i:i + 4000]
        for lang in ("es_GT", "en_US"):
            for p in o.call("product.template", "read", [lote], {"fields": ["name"], "context": {"lang": lang}}):
                v = p.get("name") or ""
                nv = sin_marcas_nombre(v)
                if not nv or nv == v or nv == limpio(v):
                    continue
                if w.productos >= w.maximo:
                    raise SystemExit(f"Se alcanzó el tope de {w.maximo:,} productos por corrida.")
                w.registro.append({"modelo": "product.template", "id": p["id"], "idioma": lang, "antes": {"name": v}, "despues": {"name": nv}})
                try:
                    if w.aplicar:
                        o.call("product.template", "write", [[p["id"]]], {"vals": {"name": nv}, "context": {"lang": lang}})
                    n[lang] += 1
                    if lang == "es_GT":
                        w.productos += 1
                except Exception as e:
                    fallos += 1
                    print(f"  No se pudo #{p['id']}: {type(e).__name__}")
    print(f"Marcas viejas: {n['es_GT']:,} nombres visibles y {n['en_US']:,} ocultos {'limpiados' if w.aplicar else 'por limpiar'}; {fallos:,} con falla")
    RESUMEN.append(f"Marcas viejas: {n['es_GT']:,} visibles, {n['en_US']:,} ocultos (fallas {fallos:,})")


def huella_nombres(es, en):
    return hashlib.sha1(((es or "") + "\x00" + (en or "")).encode("utf-8")).hexdigest()[:10]


def nombre_idiomas(o, w, regla):
    """Deja el mismo nombre en los dos idiomas, tomando el que ve el personal (español).
    regla: {"pares": [[id, huella]], "espacios": true}. Cada producto de la lista solo se toca si sus dos nombres
    siguen como estaban cuando se revisó (huella). "espacios": además, donde solo difieren en espacios de más.
    No toca libros, salvo los de la lista cuando la regla trae "libros": true."""
    def leer(lote, lang):
        return {p["id"]: p for p in o.call("product.template", "read", [lote], {"fields": ["name", "categ_id"], "context": {"lang": lang}})}

    def escribir(pid, lang, antes, valor):
        w.registro.append({"modelo": "product.template", "id": pid, "idioma": lang, "antes": {"name": antes}, "despues": {"name": valor}})
        if w.aplicar:
            o.call("product.template", "write", [[pid]], {"vals": {"name": valor}, "context": {"lang": lang}})

    def emparejar(lote, huellas):
        hechos = saltados = fallos = 0
        es, en = leer(lote, "es_GT"), leer(lote, "en_US")
        tocados = []
        for pid in lote:
            if pid not in es or pid not in en:
                saltados += 1
                continue
            a, b = es[pid]["name"] or "", en[pid]["name"] or ""
            cat = as_text(es[pid].get("categ_id"))
            meta = limpio(a)
            if not meta or (a == meta and b == meta) or ("LIBROS" in cat.upper() and not (huellas is not None and con_libros)):
                saltados += 1
                continue
            if huellas is not None and huellas.get(pid) != huella_nombres(a, b):
                saltados += 1
                continue
            if huellas is None and limpio(b) != meta:
                continue
            if w.productos >= w.maximo:
                raise SystemExit(f"Se alcanzó el tope de {w.maximo:,} productos por corrida.")
            try:
                if a != meta:
                    escribir(pid, "es_GT", a, meta)
                if b != meta:
                    escribir(pid, "en_US", b, meta)
                w.productos += 1
                hechos += 1
                tocados.append((pid, meta))
            except Exception as e:   # un producto que falla no detiene a los demás
                fallos += 1
                print(f"  No se pudo #{pid}: {str(e)[:200]}")
        if w.aplicar and tocados:   # comprobar que los dos idiomas quedaron iguales
            ids = [t[0] for t in tocados]
            es2, en2 = leer(ids, "es_GT"), leer(ids, "en_US")
            for pid, meta in tocados:
                if (es2.get(pid) or {}).get("name") != meta or (en2.get(pid) or {}).get("name") != meta:
                    fallos += 1
                    print(f"  No quedó igual #{pid}")
        return hechos, saltados, fallos

    con_libros = bool(regla.get("libros"))   # solo para la lista revisada, nunca para la limpieza de espacios
    pares = {int(x[0]): x[1] for x in regla.get("pares") or []}
    ids = sorted(pares)
    h = s = f = 0
    for i in range(0, len(ids), 1000):
        a, b, c = emparejar(ids[i:i + 1000], pares)
        h, s, f = h + a, s + b, f + c
    print(f"Nombres en los dos idiomas: {h:,} {'emparejados' if w.aplicar else 'por emparejar'} de {len(ids):,}; {s:,} sin tocar (cambiaron desde la revisión o son libros); {f:,} con falla")
    RESUMEN.append(f"Nombres emparejados: {h:,} de {len(ids):,} (sin tocar {s:,}, fallas {f:,})")
    if regla.get("espacios"):
        todos = [x for x in o.call("product.template", "search", [[]]) if x not in pares]
        h2 = f2 = 0
        for i in range(0, len(todos), 4000):
            a, _b, c = emparejar(todos[i:i + 4000], None)
            h2, f2 = h2 + a, f2 + c
        print(f"Espacios de más: {h2:,} {'limpiados' if w.aplicar else 'por limpiar'}; {f2:,} con falla")
        RESUMEN.append(f"Espacios de más: {h2:,} (fallas {f2:,})")


def deshacer(o, w, archivo):
    reg = rs.leer(archivo)
    n = 0
    for r in reversed(reg["cambios"]):
        if r.get("creado"):
            if w.aplicar:
                w.o.call(r["modelo"], "write", [[r["id"]]], {"vals": {"active": False}})
            print(f"  Creado en {r['modelo']} #{r['id']}: se archiva")
            continue
        if r["antes"]:
            if w.aplicar:
                kw = {"vals": r["antes"]}
                if r.get("idioma"):   # nombres: se devuelve en el idioma en que se cambió
                    kw["context"] = {"lang": r["idioma"]}
                w.o.call(r["modelo"], "write", [[r["id"]]], kw)
            n += 1
    print(f"Deshacer: {n:,} registros {'devueltos' if w.aplicar else 'por devolver'} a como estaban.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true", help="escribir en el sistema (sin esto, solo simula)")
    ap.add_argument("--incluir-bazar", action="store_true", help="también devolver la categoría a los libros de bazar")
    ap.add_argument("--max-productos", type=int, default=5000)
    ap.add_argument("--archivo", default=PENDIENTE)
    ap.add_argument("--deshacer", default="")
    a = ap.parse_args()

    env = {k: os.environ.get(k, "").strip() for k in ("ODOO_URL", "ODOO_DB", "ODOO_WRITE_USER", "ODOO_WRITE_API_KEY")}
    if not all(env.values()):
        raise SystemExit("Faltan los secretos ODOO_URL, ODOO_DB, ODOO_WRITE_USER u ODOO_WRITE_API_KEY (usuario con permiso de escritura).")
    cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8")) if os.path.exists(os.path.join(HERE, "config.json")) else {}
    o = Odoo(env["ODOO_URL"], env["ODOO_DB"], env["ODOO_WRITE_USER"], env["ODOO_WRITE_API_KEY"])
    o.connect()
    w = Escritor(o, a.aplicar, a.max_productos)
    print(("ESCRIBIENDO EN ODOO" if a.aplicar else "SIMULACIÓN: no se cambia nada en el sistema") + "\n")

    if a.deshacer:
        deshacer(o, w, a.deshacer)
        return
    if a.aplicar:
        rs.exigir_clave()   # antes de escribir: sin clave no habría cómo guardar el registro para deshacer
    if not os.path.exists(a.archivo):
        raise SystemExit(f"No hay cambios pendientes: falta {os.path.relpath(a.archivo)}.")
    c = rs.leer(a.archivo)
    aplicar_categorias(o, w, c.get("categorias") or [], "Categorías")
    if c.get("bazar"):
        if a.incluir_bazar:
            aplicar_categorias(o, w, c["bazar"], "Recuperar bazar")
        else:
            print(f"Recuperar bazar: {len(c['bazar']):,} libros en espera. Se aplican con 'incluir bazar' cuando la nueva marca de bazar esté lista.")
    autores = list(c.get("autores") or [])
    if c.get("reglas_autor"):
        autores += reglas_autor(o, cfg, set(c["reglas_autor"]))
    aplicar_autores(o, w, autores, cfg)
    aplicar_editoriales(o, w, c.get("editoriales") or [], cfg)
    # Fabricante (campo interno x_fabricante): unir formas distintas de la misma empresa
    for r in c.get("por_ids") or []:
        cambio_por_ids(o, w, r)
    if c.get("sinopsis_por_ref"):
        sinopsis_por_ref(o, w, c["sinopsis_por_ref"])
    if c.get("isbn_por_ref"):
        isbn_por_ref(o, w, c["isbn_por_ref"])
    if c.get("autor_interno"):
        reglas_autor_interno(o, w)
    if c.get("fabricante_por_proveedor"):
        fabricante_por_proveedor(o, w, c["fabricante_por_proveedor"])
    if c.get("etiquetar_liquidados"):
        etiquetar_liquidados(o, w, c["etiquetar_liquidados"])
    if c.get("titulo_formato"):
        titulo_formato(o, w, c["titulo_formato"])
    if c.get("sello_baz"):
        sello_baz(o, w, c["sello_baz"])
    if c.get("sello_vacio"):   # libros sin sello o con sello de relleno
        sello_baz(o, w, c["sello_vacio"], ("", "BAZ", "S/M", "SM", "S/E", "S/ M"))
    if c.get("titulos_es"):
        titulos_es(o, w, c["titulos_es"])
    if c.get("metadatos_publico"):
        metadatos_publico(o, w)
    if c.get("tipo_portada"):
        tipo_portada(o, w)
    if c.get("regla_nombre"):
        regla_nombre(o, w, int(c["regla_nombre"]))
    if c.get("probar_regla"):
        probar_regla(o, w)
    if c.get("nombre_es"):
        nombre_es(o, w)
    if c.get("marcas_idiomas"):   # primero las marcas: así el emparejado ya trabaja sobre nombres limpios
        marcas_idiomas(o, w)
    if c.get("nombre_idiomas"):
        nombre_idiomas(o, w, c["nombre_idiomas"])
    if c.get("limpiar_marcas"):
        limpiar_marcas(o, w)
    if c.get("archivar_no_usar"):
        archivar_no_usar(o, w)
    if c.get("autor_por_ids"):
        autor_por_ids(o, w, c["autor_por_ids"])
    if c.get("autor_lista"):
        autor_lista(o, w, c["autor_lista"])
    if c.get("fabricante_lista"):
        fabricante_lista(o, w, c["fabricante_lista"])
    if c.get("reglas_fabricante"):
        reglas_fabricante(o, w, set(c["reglas_fabricante"]))
    if c.get("fabricantes"):
        print("Fabricante:")
        aplicar_autores(o, w, [{"antes": a, "despues": f["despues"]} for f in c["fabricantes"] for a in f["antes"]],
                        dict(cfg, campo_autor="x_fabricante"))

    if a.aplicar and w.registro:
        os.makedirs(os.path.join(CAMBIOS, "registro"), exist_ok=True)
        hoy = dt.datetime.now(dt.timezone(dt.timedelta(hours=-6))).strftime("%Y-%m-%d_%H%M")
        ruta = os.path.join(CAMBIOS, "registro", f"{hoy}.enc")
        rs.guardar(ruta, {"fecha": hoy, "archivo": os.path.basename(a.archivo), "cambios": w.registro})
        os.makedirs(os.path.join(CAMBIOS, "aplicados"), exist_ok=True)
        if c.get("bazar") and not a.incluir_bazar:   # el bazar sigue pendiente; lo demás ya se aplicó
            rs.guardar(a.archivo, {"bazar": c["bazar"]})
            shutil.copy(ruta, os.path.join(CAMBIOS, "aplicados", f"{hoy}.enc"))
        else:
            rs.guardar(os.path.join(CAMBIOS, "aplicados", f"{hoy}.enc"), c)
            os.remove(a.archivo)
        print(f"\nRegistro para deshacer: {os.path.relpath(ruta)}")
    print(f"\nTotal: {w.productos:,} productos {'cambiados' if a.aplicar else 'se cambiarían'}.")
    aviso("notice", "Resultado", ("Escrito en el sistema" if a.aplicar else "Simulación (no se cambió nada)") + "\n" + "\n".join(RESUMEN) +
          f"\nTotal: {w.productos:,} productos {'cambiados' if a.aplicar else 'se cambiarían'}.")


def correr():
    """En GitHub el registro de la corrida es público: ahí solo sale el resumen; el detalle queda cifrado en detalle.enc."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return main()
    buf, real = io.StringIO(), sys.stdout
    sys.stdout = buf
    try:
        main()
    finally:
        sys.stdout = real
        if rs.claves():
            rs.guardar("detalle.enc", {"detalle": buf.getvalue()})
        print("Detalle guardado cifrado (archivo «detalle» de esta corrida).")


if __name__ == "__main__":
    try:
        correr()
    except SystemExit as e:
        if e.code not in (None, 0):
            aviso("error", "No se pudo escribir", str(e.code)[:1800])
        raise
