"""Sella las lecturas con una llave pública: el registro es público y solo quien tiene la llave privada puede abrirlas."""
import base64, glob, gzip, json, os
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PUBLICA = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAkXBfh2cmAqrCRExAkA48
o/7FNV8ltPmSoZUJBF7GuK3I4GHklUkW+sA/HedB6kxuiBWhutNrXzLrbDSp0Uoc
YgYXJTUow/YOwa4oLS67Ts0U73mcgp/JEQ+/awDyAr863HeuxKnYD8xCZv3IFPSk
+ZinQgig1re4anYTXzRHQ8jeHO4WTF1n7IeDj7EMNaFU5rkVHix0EnFBjKn3/UpP
KYipu9FRss4J1YHrcL4Gykwj8BQKeFkiqStToX8ryndt9tLhtOqwSKOl2AD+43i9
JuBnvO0LlJ1/lVxwaWh8JXTBiF5cS5030b7RUlbRYPwlh1iUKx9t/9XSJ/+1pkUE
aDq06wIiDlAfl6pIUx6Ai2BcY3U9x9v4LWi3l8VcUyp4CPLvPpPvMJ5aHLYsUWYh
7nKpPndZn5yJTHvsiEbJmjDV8F6xgBV1g1OiQD7jajjQ30SRNkDzD6pVw4eCyxr6
hJVqXOzru4avrXbNywqIspY/MZej/ZiqqFawQzbrdKgxAgMBAAE=
-----END PUBLIC KEY-----
"""


def sellar(carpeta="salida", registro="/tmp/registro.txt"):
    datos = {}
    for f in sorted(glob.glob(carpeta + "/*")):
        datos[os.path.basename(f)] = base64.b64encode(open(f, "rb").read()).decode()
    if os.path.exists(registro):
        datos["_registro.txt"] = base64.b64encode(open(registro, "rb").read()).decode()
    crudo = gzip.compress(json.dumps(datos).encode())
    k, iv = AESGCM.generate_key(256), os.urandom(12)
    oaep = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    kk = serialization.load_pem_public_key(PUBLICA).encrypt(k, oaep)
    return base64.b64encode(len(kk).to_bytes(2, "big") + kk + iv + AESGCM(k).encrypt(iv, crudo, None)).decode()


if __name__ == "__main__":
    s = sellar()
    print("=====SOBRE")
    for i in range(0, len(s), 4000):
        print(s[i:i + 4000])
    print("=====FIN")
