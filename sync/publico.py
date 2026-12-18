"""Forma pública (como la escribe el cliente) de título, autor y sello, a partir de los datos internos."""
import collections, json, os, re, unicodedata


def base(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.upper().replace("Ñ", "\0")) if unicodedata.category(c) != "Mn").replace("\0", "Ñ")


W=re.compile(r"[^\W\d_]+",re.U)
MIN=set("de del la las el los y e o u en a al un una unos unas por para con sin que su sus mi mis tu tus se lo le es no como sobre entre desde hasta the of and in to for on at".split())
AC={k:v for k,v in (p.split(':') for p in "CORAZON:Corazón GUIA:Guía GUIAS:Guías MAMA:Mamá PAIS:País DIA:Día DIAS:Días MAS:Más TAMBIEN:También MAGICO:Mágico MAGICA:Mágica MAGICOS:Mágicos MAGICAS:Mágicas FACIL:Fácil METODO:Método MUSICA:Música POLITICA:Política FISICA:Física QUIMICA:Química TECNICA:Técnica TECNICAS:Técnicas CLASICO:Clásico CLASICOS:Clásicos CLASICA:Clásica CRONICA:Crónica CRONICAS:Crónicas UNICO:Único UNICA:Única ULTIMO:Último ULTIMA:Última ULTIMOS:Últimos MEDICO:Médico ANGEL:Ángel ANGELES:Ángeles ARBOL:Árbol JARDIN:Jardín RAZON:Razón DESPUES:Después ADEMAS:Además AQUI:Aquí ASI:Así ALLA:Allá SEGUN:Según RIO:Río ENERGIA:Energía POESIA:Poesía TEORIA:Teoría MARIA:María JOSE:José JESUS:Jesús MEXICO:México PERU:Perú AFRICA:África AMERICA:América JAPON:Japón HISTORICO:Histórico HISTORICA:Histórica PRACTICO:Práctico PRACTICOS:Prácticos ARTICULO:Artículo CAPITULO:Capítulo TITULO:Título LIBRERIA:Librería FILOSOFIA:Filosofía ECONOMIA:Economía ASTRONOMIA:Astronomía ANATOMIA:Anatomía FANTASIA:Fantasía MAGIA:Magia FAMILIA:Familia HISTORIA:Historia BIBLIA:Biblia ALEGRIA:Alegría SABIDURIA:Sabiduría COMPAÑIA:Compañía TODAVIA:Todavía HABIA:Había ESTAN:Están PAGINA:Página PAGINAS:Páginas NUMERO:Número NUMEROS:Números EXITO:Éxito LIDER:Líder LIDERES:Líderes DIFICIL:Difícil UTIL:Útil JOVEN:Joven JOVENES:Jóvenes BEBE:Bebé CAFE:Café INGLES:Inglés FRANCES:Francés ESPAÑOL:Español ALEMAN:Alemán JAPONES:Japonés MATEMATICAS:Matemáticas CIENTIFICO:Científico RAPIDO:Rápido RAPIDA:Rápida ALBUM:Álbum OCEANO:Océano PRINCIPE:Príncipe HEROE:Héroe HEROES:Héroes DRAGON:Dragón LEON:León RATON:Ratón CAMPEON:Campeón LADRON:Ladrón PASION:Pasión MISION:Misión VISION:Visión DECISION:Decisión ILUSION:Ilusión".split())}
TIL=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"tildes_es.json"),encoding="utf-8"))
EN=set("THE OF AND WITH FOR YOUR YOU HOW WHAT BOOK BOOKS CARDS ORACLE FROM THIS THAT ARE WHO WHY IS MY HIS HER ITS BY AN ON AT NOT ALL NEW LITTLE STORY STORIES WORLD LIFE ART".split())
PREG={"QUE":"Qué","COMO":"Cómo","DONDE":"Dónde","ADONDE":"Adónde","CUANDO":"Cuándo","QUIEN":"Quién","QUIENES":"Quiénes","CUAL":"Cuál","CUALES":"Cuáles","CUANTO":"Cuánto","CUANTA":"Cuánta","CUANTOS":"Cuántos","CUANTAS":"Cuántas"}
def pal(w,first,ingles=False):
    b=base(w)
    if ingles: res=b if ((re.fullmatch(r'[IVXL]+',b) and len(b)<=5 and not first and b not in('LI','VI','MI','MIL','MIX','XL','I')) or (1<len(b)<=4 and not re.search(r'[AEIOUY]',b))) else w.capitalize()
    elif b in AC: res=AC[b]
    elif b in TIL: res=TIL[b].capitalize()
    elif re.search(r'(CION|SION)$',b) and len(b)>5: res=b[:-2].capitalize()+'ón'
    elif re.search(r'(LOGIA|GRAFIA|SOFIA|NOMIA|METRIA|TERAPIA)$',b) and not b.endswith('TERAPIA'): res=b[:-2].capitalize()+'ía'
    elif re.fullmatch(r'[IVXL]+',b) and b not in('LI','VI','MI','LILI','MIL','VIL','MIX','XL') and len(b)<=5 and not first: res=b
    elif len(b)<=4 and not re.search(r'[AEIOU]',b) and len(b)>1: res=b
    else: res=w.capitalize()
    if not first and res.lower() in MIN: res=res.lower()
    return res
FMT={'TD':'Tapa dura','BOLSILLO':'Bolsillo','CARTONE':'Cartoné','ESTUCHE':'Estuche','POP-UP':'Pop-up','+CD':'Con CD','INTERACTIVO':'Interactivo'}
def titulo(x):
    t=x['titulo']
    m=re.match(r'^(.*?), (EL|LA|LOS|LAS|UN|UNA|UNOS|UNAS|LO|THE)([.:( ].*)?$',t)
    if m: t=m.group(2)+' '+m.group(1)+(m.group(3) or '')
    ws=set(W.findall(t.upper()))
    ing=len(ws & EN)>=1 and not (ws & {"EL","LA","LOS","LAS","DEL","UN","UNA","Y","QUE","CON","PARA","POR","EN","DE"})
    st={'f':True}
    def rep(mo):
        v=pal(mo.group(0),st['f'],ing);st['f']=False;return v
    s=W.sub(rep,t)
    if not ing:
        s=re.sub(r'([¿]\s*)((?:(?:A|De|En|Con|Para|Por|Hasta|Desde|Sobre|Y|Pero|a|de|en|con|para|por|y)\s+)?)(Que|Como|Donde|Adonde|Cuando|Quien|Quienes|Cual|Cuales|Cuanto|Cuanta|Cuantos|Cuantas|que|como|donde|cuando|quien|quienes|cual|cuales|cuanto|cuanta|cuantos|cuantas)\b',
                 lambda m:m.group(1)+m.group(2)+(PREG[m.group(3).upper()] if not m.group(2) else PREG[m.group(3).upper()].lower()),s)
    s=re.sub(r'([.:!?¡¿(]\s*)([a-záéíóúñ])',lambda m:m.group(1)+m.group(2).upper(),s)
    s=re.sub(r'(\d)(TH|ST|ND|RD)\b',lambda m:m.group(1)+m.group(2).lower(),s)
    s=re.sub(r'\s+',' ',s).strip(' .')
    if x['formato'] in FMT: s+=' ('+FMT[x['formato']]+')'
    return s


def tildes(autores_meta):
    ta = collections.defaultdict(collections.Counter)
    for m in autores_meta:
        for w in re.findall(r"[^\s,;/.]+", (m or "").upper()):
            if w != base(w):
                ta[base(w)][w] += 1
    return ta


def autor(a, ta):
    a = (a or "").strip()
    if not a or a == "SIN AUTOR":
        return ""
    if a == "VARIOS AUTORES":
        return "Varios autores"
    out = []
    for p in a.split(" / "):
        if "," in p:
            ap, no = [z.strip() for z in p.split(",", 1)]
            p = no + " " + ap
        ws = []
        for w in p.split():
            w2 = ta[w].most_common(1)[0][0] if w in ta else w
            ws.append(w2 if re.fullmatch(r"([A-Z]\.)+", w2) else "-".join(q.capitalize() for q in w2.split("-")))
        s = " ".join(ws)
        s = re.sub(r"\b(De|Del|La|Las|Los|Y|Van|Von|Da|Di|Le)\b", lambda m: m.group(0).lower(), s)
        out.append(s[:1].upper() + s[1:])
    return " / ".join(out)


def sello(s):
    s = (s or "").strip()
    return "" if s in {"BAZ", "S/M", "SM", "S/E", "", "S/ M"} or "LIQ" in s or "%" in s else s
