"""Guarda y lee cifrados los registros de cambios (el repositorio es público).

La clave sale del secreto CLAVE_REGISTRO o, si no existe, de CLAVE_EXISTENCIAS.
Lee también archivos viejos sin cifrar. Para ver uno:  python sync/registro_seguro.py archivo.enc
"""
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def claves():
    c = [os.environ.get(k, "").strip() for k in ("CLAVE_REGISTRO", "CLAVE_EXISTENCIAS")]
    return [x for x in c if x]


def exigir_clave():
    if not claves():
        raise SystemExit("Falta el secreto CLAVE_REGISTRO o CLAVE_EXISTENCIAS: no se escribe nada sin poder guardar el registro cifrado.")


def guardar(ruta, datos):
    from existencias import cifrar
    exigir_clave()
    crudo = datos if isinstance(datos, bytes) else json.dumps(datos, ensure_ascii=False).encode("utf-8")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(cifrar(crudo, claves()[0]), fh)


def abrir(sobre):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    exigir_clave()
    d = lambda k: base64.b64decode(sobre[k])
    for c in claves():
        k = hashlib.pbkdf2_hmac("sha256", c.encode("utf-8"), d("s"), int(sobre["it"]), 32)
        try:
            return AESGCM(k).decrypt(d("iv"), d("d"), None)
        except InvalidTag:
            continue
    raise SystemExit("La clave no abre este archivo.")


def leer(ruta):
    if not os.path.exists(ruta) and os.path.exists(os.path.splitext(ruta)[0] + ".enc"):
        ruta = os.path.splitext(ruta)[0] + ".enc"
    with open(ruta, encoding="utf-8") as fh:
        x = json.load(fh)
    return json.loads(abrir(x)) if isinstance(x, dict) and {"kdf", "s", "iv", "d"} <= set(x) else x


if __name__ == "__main__":
    print(json.dumps(leer(sys.argv[1]), ensure_ascii=False, indent=1))
