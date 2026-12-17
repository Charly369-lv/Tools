"""Arma el título interno de un libro a partir del nombre en español (quita sello, autor, género y formato)."""
import re, unicodedata

FORMATOS = [("TD", r"\(TD\)|\bTD\b|\(?TAPA DURA\)?|\(?PASTA DURA\)?|\bHARDCOVER\b|\bCARTON[EÉ]\b"),
            ("BOLSILLO", r"\(BOLSILLO\)|\bBOLSILLO\b|\(POCKET\)"),
            ("ESTUCHE", r"\(ESTUCHE\)|\bESTUCHE\b"),
            ("POP-UP", r"\(POP.?UP\)"),
            ("+CD", r"\+ ?CD\b|\bCON CD\b|\+ ?DVD\b|\bCON DVD\b")]
def sin_tildes(s):
    return "".join(ch if ch in "ñÑ" else unicodedata.normalize("NFD", ch)[0] for ch in (s or "")).upper()
def norm(s):
    return re.sub(r"\s+", " ", sin_tildes(s)).strip(" .,-/")
SINA = ("SIN AUTOR", "VARIOS AUTORES", "S/V", "")
GEN = ['AUTOAYUDA Y SUPERACION PERSONAL', '(TAPA DURA) NARRATIVA JUVENIL', 'NARRATIVA POLICIACA NEGRA', 'DURA) NARRATIVA JUVENIL', 'FILOSOFIA Y PSICOLOGIA', 'NARRATIVA GUATEMALTECA', 'ARQUITECTURA Y DISEÑO', 'NARRATIVA FANTASTICA', 'POLITICA Y SOCIEDAD', 'EMPRESA / LIDERAZGO', 'NARRATIVA EN INGLES', 'NARRATIVA DE TERROR', 'NARRATIVA ILUSTRADA', 'ENSAYO Y NO FICCION', 'NARRATIVA HISTORICA', 'EMPRESA Y LIDERAZGO', 'NARRATIVA ROMANTICA', 'DISEÑO Y DECORACION', 'NARRATIVA JUVENIL', 'SALUD Y BIENESTAR', 'ENSAYO/NO FICCION', 'NARRATIVA EROTICA', 'NARRATIVA CLASICA', 'PINTURA Y DIBUJO', 'GUIAS TURISTICAS', 'ESPIRITUALIDAD', 'COMIC Y MANGA', 'CINE Y MUSICA', 'ARTE GENERAL', 'DICCIONARIOS', 'PASATIEMPOS', 'SEXUALIDAD', 'ASTRONOMIA', 'JARDINERIA', 'BIOGRAFIAS', 'ESOTERISMO', 'ASTROLOGIA', 'MEDITACION', 'MATRIMONIO', 'FOTOGRAFIA', 'EDUCACION', 'NARRATIVA', 'AUTOAYUDA', 'FENG SHUI', 'HISTORIA', 'RELIGION', 'ANATOMIA', 'INFANTIL', 'ECONOMIA', 'LIBRETAS', 'DEPORTES', 'PINTURA', 'JUVENIL', 'SECRETO', 'GENERAL', 'FICCION', 'BUDISMO', 'COCINA', 'PADRES', 'PAREJA', 'DISEÑO', 'POESIA', 'DIBUJO', 'MUJER', 'TAROT', 'SALUD', 'CINE', 'MODA', 'ARTE', 'AMOR']
SELLO_MALO = {"BAZ", "S/M", "SM", "S/E", "DESCATALOGADO", "2X1", ""}
def limpiar(p):
    t, notas = norm(p["nombre_es"]), []
    t = re.sub(r"\s+-\s*\d{3,7}$", "", t)
    sello, autor = norm(p["sello"]), norm(p["autor"])
    quito = False
    quito_autor = False
    t = re.sub(r"^Z\s+", "", t)
    if sello and sello not in SELLO_MALO and "PROMO" not in sello and "LIQ" not in sello and t.startswith(sello + " "):
        t = t[len(sello) + 1:]; quito = True
    if autor not in SINA and t.endswith(" " + autor):
        t = t[:-len(autor) - 1].strip(" ."); quito = True; quito_autor = True
    elif autor not in SINA and autor in t:
        notas.append("autor en medio")
    t2 = re.sub(r"\s*\b(V\.?\s?V\.?\s?A\.?\s?A\.?|VV\.?\s?AA\.?|VARIOS AUTORES)$", "", t).strip(" .,-")
    if t2 != t: t = t2; quito = True
    for g in GEN:
        if t.endswith(" " + g) and (" " in g or quito_autor or t.endswith(". " + g)):
            t = t[:-len(g) - 1].strip(" ."); notas.append("genero:" + g); break
    formato = p["formato"]
    for f, pat in FORMATOS:
        if re.search(pat, t):
            formato = formato or f
            t = re.sub(r"\(([^()]*?)\s*[-,/+]?\s*(?:" + pat + r")\s*[-,/+]?\s*([^()]*)\)",
                       lambda m: "(" + " ".join(x for x in (m.group(1).strip(" -,/+"), m.group(2).strip(" -,/+")) if x) + ")", t)
            t = re.sub(r"\s*[\[]?\s*(" + pat + r")\s*[\]]?", " ", t)
            t = re.sub(r"\(\s*\)", "", t); break
    t = re.sub(r"\s*\(\s*(TAPA BLANDA|TAPA SUAVE|RUSTICA|PASTA BLANDA)\s*\)|\s*\b(TAPA BLANDA|TAPA SUAVE|PASTA BLANDA|RUSTICA)\b", "", t)
    t = re.sub(r"\s+", " ", t).strip(" .,-/")
    m0 = re.match(r"^(EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE)\s+(.+)$", t)
    if m0 and not re.search(r", (EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE)\b", t):
        t = f"{m0.group(2)}, {m0.group(1)}"
    return t, formato, notas
def clave(s):
    s = norm(s)
    s = re.sub(r"\([^)]*\)", " ", s)
    m = re.match(r"^(.*), (EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE)\b(.*)$", s)
    if m: s = m.group(2) + " " + m.group(1) + m.group(3)
    s = re.sub(r"^(EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE) ", "", s)
    return re.sub(r"[^A-Z0-9Ñ]", "", s)


def decidir(p, ol="", con_meta=True):
    """p: nombre_es, sello, autor, formato, meta_titulo. Devuelve (grupo, respaldo, titulo, formato)."""
    t, f, notas = limpiar(p)
    tk = clave(t)
    por = ""
    if ol and tk:
        for cand in (ol, re.split(r"[:.(]", ol)[0]):
            ck = clave(cand)
            if ck and (ck == tk or (len(tk) >= 6 and ck.startswith(tk))):
                por = "catalogo abierto (ISBN)"
                m = re.match(r"^(EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE) ", norm(cand))
                if m and ck == tk and "(" not in t and not re.search(r"(^|, )(EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|THE)\b", t):
                    t = t + ", " + m.group(1)
                break
    if not por:
        a = norm(p["autor"])
        pal = [w for w in re.split(r"[ ,./]+", a) if len(w) >= 4] if a not in SINA else []
        con_autor = any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in pal)
        if con_meta and clave(p.get("meta_titulo")) == tk and tk and not con_autor and not notas and len(t) >= 4:
            por = "igual en Metadatos"
    s = norm(p["sello"])
    if por and (len(t) < 3 or "PROMO" in s or s in ("LU", "DESCATALOGADO", "2X1")
                or re.search(r"\b(NARRATIVA|INFANTIL|AUTOAYUDA|ENSAYO|COPIA)\b", t)):
        por = ""
    return ("aplicar" if por else "revisar"), por, t, f
