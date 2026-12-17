"""Revisa si el sistema está tranquilo antes de una prueba programada (solo lectura).

Cuenta las ventas de caja de los últimos 20 minutos. Si hay más de MAXIMO, escribe ok=false para que
el flujo no corra la prueba. Deja la decisión en $GITHUB_OUTPUT.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sync_odoo import Odoo  # noqa: E402

MAXIMO = 10
VENTANA_MIN = 20


def main():
    o = Odoo(os.environ["ODOO_URL"], os.environ["ODOO_DB"], os.environ["ODOO_USER"], os.environ["ODOO_API_KEY"])
    o.connect()
    desde = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=VENTANA_MIN)).strftime("%Y-%m-%d %H:%M:%S")
    ventas = o.call("pos.order", "search_count", [[["date_order", ">=", desde]]])
    ok = ventas <= MAXIMO
    print(f"Ventas de caja en los últimos {VENTANA_MIN} min: {ventas} (máximo para correr: {MAXIMO}) → {'se corre la prueba' if ok else 'NO se corre: hay actividad'}")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as f:
        f.write(f"ok={'true' if ok else 'false'}\nventas={ventas}\n")
    if not ok:
        print(f"::warning title=Prueba no ejecutada::Había {ventas} ventas en los últimos {VENTANA_MIN} minutos. Se cancela para no cargar Odoo.")


if __name__ == "__main__":
    main()
