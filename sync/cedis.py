"""
Tablero del CEDIS (site/cedis-576d9d95/): datos que salen de la sincronización de la noche.

Lee el resurtido ya calculado (site/resurtido/resurtido.enc, clave CLAVE_EXISTENCIAS) y saca:
  - "Por dónde empezar hoy": proveedores que más conviene surtir (misma regla que la app de Resurtido,
    sin el ajuste de costos), con su categoría (Libros, Aromas e inciensos, Mercadería general).
  - Productos que hay que mandar y no tienen localidad en el sistema.
Lo guarda cifrado con la clave propia del tablero (secreto CLAVE_CEDIS) en site/cedis-576d9d95/datos.enc.
Lo que pasa durante el día (pedidos, cajas, personas) lo lee la página en vivo de Despachos, con PIN de supervisor.
No escribe en el sistema. No imprime nombres de personas (el repo es público).
"""
import argparse, base64, gzip, hashlib, json, math, os, sys, time

sys.path.insert(0, os.path.dirname(__file__))
from existencias import cifrar  # noqa: E402

CARPETA = "cedis-576d9d95"
HORIZONTE = 14   # días, igual que Resurtido


def descifrar(sobre, clave):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    b = base64.b64decode
    k = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), b(sobre["s"]), int(sobre["it"]), 32)
    return json.loads(gzip.decompress(AESGCM(k).decrypt(b(sobre["iv"]), b(sobre["d"]), None)))


def grupo(cat):
    c = str(cat or "").upper()
    if "LIBRO" in c and "LIBRERIA" not in c:
        return "LIB"
    if "AROMA" in c or "INCIENSO" in c:
        return "ARO"
    return "MER"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    k1, k2 = os.environ.get("CLAVE_EXISTENCIAS"), os.environ.get("CLAVE_CEDIS")
    if not k1 or not k2:
        print("Falta CLAVE_EXISTENCIAS o CLAVE_CEDIS: no se genera el tablero del CEDIS.")
        return
    ruta = os.path.join(a.out, "resurtido", "resurtido.enc")
    if not os.path.exists(ruta):
        print("No existe resurtido.enc todavía.")
        return
    D = descifrar(json.load(open(ruta, encoding="utf-8")), k1)
    P, CAT, PROV = D["p"], D["cat"], D["prov"]
    R, sinloc = {}, {}
    for t in D["tiendas"]:
        for x in D["s"][t]["l"]:
            pid, clase, v4, v12, tiene, camino, _bod, asig = x[:8]
            if asig <= 0:
                continue
            p = P.get(str(pid))
            if not p or p[5]:   # bazar no
                continue
            if not p[9]:
                sinloc[str(pid)] = 1
            rd = 0.6 * v4 / 28 + 0.4 * v12 / 84
            riesgo = min(asig, max(0, math.ceil(rd * HORIZONTE) - tiene - camino))
            y = R.setdefault(p[3], {"q": 0, "u": 0, "ago": 0, "agoA": 0, "ts": set(), "g": {}})
            y["q"] += riesgo * (p[4] or 0)
            y["u"] += asig
            y["ts"].add(t)
            g = grupo(CAT[p[6]] if isinstance(p[6], int) and p[6] < len(CAT) else "")
            y["g"][g] = y["g"].get(g, 0) + asig
            if tiene <= 0 and clase != "C":
                y["ago"] += 1
                if clase == "A":
                    y["agoA"] += 1
    prio = []
    for i, y in R.items():
        if y["q"] <= 0 and y["ago"] <= 0:
            continue
        prio.append({"prov": PROV[i] if isinstance(i, int) and i < len(PROV) else str(i),
                     "score": round(y["q"] + y["agoA"] * 150 + y["ago"] * 50), "uds": y["u"], "tiendas": sorted(y["ts"]),
                     "ago": y["ago"], "agoA": y["agoA"], "cat": max(y["g"], key=y["g"].get)})
    prio.sort(key=lambda z: -z["score"])
    sl = []
    for pid in list(sinloc)[:200]:
        p = P[pid]
        sl.append({"ref": p[1], "nombre": p[2], "cat": grupo(CAT[p[6]] if isinstance(p[6], int) and p[6] < len(CAT) else "")})
    datos = {"v": D.get("v"), "nombres": D.get("nombres", {}), "prio": prio[:20], "sinLocalidad": sl, "nSinLocalidad": len(sinloc)}
    sobre = cifrar(gzip.compress(json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9), k2)
    sobre["v"] = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
    os.makedirs(os.path.join(a.out, CARPETA), exist_ok=True)
    with open(os.path.join(a.out, CARPETA, "datos.enc"), "w", encoding="utf-8") as f:
        json.dump(sobre, f, separators=(",", ":"))
    print(f"Tablero del CEDIS: {len(prio)} proveedores con prioridad, {len(sinloc)} productos sin localidad.")


if __name__ == "__main__":
    main()
