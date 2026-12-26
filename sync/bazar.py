"""Cómo se reconoce un libro de bazar. Lo usan todas las lecturas para que el precio salga igual en todas partes.

Regla: 1.º la categoría ("BAZAR 60%"), 2.º la etiqueta de producto ("Bazar 60%").
Mientras el libro siga en una categoría de bazar, ella manda. Cuando el libro regresa a la categoría de su tema,
la etiqueta conserva su descuento.
"""
import re

CAT_PCT = re.compile(r"BAZAR\D{0,3}(\d{1,2})\s*%", re.I)
TAG_PCT = re.compile(r"^\s*Bazar\s+(\d{1,2})\s*%\s*$", re.I)
CAMPO = "product_tag_ids"


def _texto(v):
    return v[1] if isinstance(v, (list, tuple)) and len(v) > 1 else (v or "")


def leer_etiquetas(o):
    """{id de etiqueta: porcentaje}. Si no se pueden leer, se detiene: sin ellas habría libros a precio equivocado."""
    out = {}
    for t in o.search_read_all("product.tag", [], ["name"]):
        m = TAG_PCT.match(str(t.get("name") or ""))
        if m and 0 < int(m.group(1)) < 100:
            out[t["id"]] = int(m.group(1))
    if not out:
        raise SystemExit("No llegaron las etiquetas de bazar: no se publica nada para no mostrar precios equivocados.")
    return out


def pct(p, etiquetas):
    """Porcentaje de bazar del producto (0 si no está en bazar)."""
    m = CAT_PCT.search(str(_texto(p.get("categ_id"))))
    if m:
        return int(m.group(1))
    return max([etiquetas[t] for t in (p.get(CAMPO) or []) if t in etiquetas], default=0)


def fuera(campo, etiquetas):
    """Condición para dejar fuera los libros con etiqueta de bazar en una consulta."""
    return [campo, "not in", sorted(etiquetas)]
