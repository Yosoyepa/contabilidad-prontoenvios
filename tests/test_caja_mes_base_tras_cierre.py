"""QA1-cifras-02, segunda parte (pedidos PCD-1 y PCD-2 de la ronda 1): la vista Mes y Pendientes usan la base de ahora.

El día 2 se cerró con la base que proponía el programa entonces (50.000) y un sobrante de 20.000, que eran los 20.000
que el día 1 recibió después de su cierre. La caja del día ya lo dice (resumen_dia.base_tras_cierre: «La base de este
día cambió después del cierre … con ella, cuadra»). Aquí, lo mismo en:

- services/calendario.mes: el día trae `base_tras_cierre`, su diferencia es la de ahora (0) y cuenta en `cambiadas`;
  «Cuadre del mes» ya no dice «1 de 2 cajas con diferencia».
- services/calendario.diferencias («Diferencias de cuadre»): el día va con la diferencia de ahora.
- Pendientes: «Revisar el cuadre del … · Sobraron $ 20.000» ya no sale; «Revisar la caja del …» dice que la base
  cambió después del cierre.
"""
from __future__ import annotations

from app import db
from app.config import APP_DIR
from app.services import caja, calendario, pendientes
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import pesos

D1, D2 = "2026-03-02", "2026-03-03"            # lunes y martes
HOY = "2026-03-20"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}


def _mov(conn, fecha, valor, **extra) -> int:
    with db.transaccion(conn):
        return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor,
                        cuenta_id=mv.cuentas_por_clave(conn)["efectivo"], **extra)


def _cerrar(conn, fecha, contado, entrega=0) -> dict:
    with db.transaccion(conn):
        return caja.cerrar(conn, fecha, {"otros": contado}, entrega)


def _dia(conn, fecha) -> dict:
    r = calendario.mes(conn, 2026, 3, hoy=HOY)
    return next(d for d in r["dias"] if d["fecha"] == fecha), r["totales"]


def _lista(conn) -> dict[str, dict]:
    return {i["clave"]: i for i in pendientes.calcular(conn, ADMIN, HOY)["items"]}


def _caso(conn) -> None:
    """El caso del hallazgo, con el día 1 cerrado de nuevo para que solo cambie la base del día 2."""
    with db.transaccion(conn):
        conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (1, 'admin', "
                     "'Administradora', 'x', 'admin')")
    _mov(conn, D1, 54000)
    _cerrar(conn, D1, 54000, entrega=4000)                 # quedan 50.000
    _mov(conn, D2, 15000)
    _cerrar(conn, D2, 85000)                               # con los 20.000 del día 1: «Sobró $ 20.000»


def test_el_mes_y_las_diferencias_usan_la_base_de_ahora(conn):
    _caso(conn)
    d, t = _dia(conn, D2)
    assert d["diferencia"] == 20000 and d["base_tras_cierre"] is None and t["con_diferencia"] == 1
    assert [f["fecha"] for f in calendario.diferencias(conn, "2026-03-01", "2026-03-31")["filas"]] == [D2]

    _mov(conn, D1, 20000, categoria_id=Categorizador(conn).id_por_clave("recaudo"), descripcion="Pago de crédito")
    with db.transaccion(conn):
        caja.reabrir(conn, D1, 1, motivo="Cerrar con el pago")
    _cerrar(conn, D1, 74000, entrega=4000)                 # quedan 70.000
    d, t = _dia(conn, D2)
    esperado = caja.resumen_dia(conn, D2)["base_tras_cierre"]
    assert d["base_tras_cierre"] == esperado == {"base_al_cerrar": 50000, "base_ahora": 70000,
                                                 "diferencia_al_cerrar": 20000, "diferencia_ahora": 0}
    assert d["diferencia"] == 0 and d["esperado"] == 85000 and d["cambios_tras_cierre"] is None
    assert (t["con_diferencia"], t["sobrantes"], t["cambiadas"]) == (0, 0, 1)
    assert calendario.diferencias(conn, "2026-03-01", "2026-03-31")["filas"] == []
    assert calendario.frase_base(d["base_tras_cierre"]) == (
        f"la base se cerró con {pesos(50000)} y ahora es {pesos(70000)}; con ella, cuadra")


def test_pendientes_dice_que_la_base_cambio_y_no_el_sobrante_falso(conn):
    _caso(conn)
    lista = _lista(conn)
    assert lista["diferencias_caja"]["detalle"] == f"Sobraron {pesos(20000)} en la caja."
    assert "caja_cambio_tras_cierre" not in lista

    _mov(conn, D1, 20000, categoria_id=Categorizador(conn).id_por_clave("recaudo"), descripcion="Pago de crédito")
    with db.transaccion(conn):
        caja.reabrir(conn, D1, 1, motivo="Cerrar con el pago")
    _cerrar(conn, D1, 74000, entrega=4000)
    lista = _lista(conn)
    assert "diferencias_caja" not in lista                 # con la base de ahora, cuadra
    p = lista["caja_cambio_tras_cierre"]
    assert p["titulo"] == "Revisar la caja del martes 3 de marzo" and p["enlace"] == f"/caja/{D2}"
    assert p["detalle"] == (f"La base cambió después del cierre: se cerró con {pesos(50000)} y ahora es "
                            f"{pesos(70000)}; con ella, cuadra.")
    # se va al reabrir y cerrar de nuevo el día 2 con la base de ahora
    with db.transaccion(conn):
        caja.reabrir(conn, D2, 1, motivo="Cerrar con la base de ahora")
    _cerrar(conn, D2, 85000)
    lista = _lista(conn)
    assert "caja_cambio_tras_cierre" not in lista and "diferencias_caja" not in lista


def test_la_vista_mes_lo_dice_como_cambio():
    js = (APP_DIR / "static" / "js" / "caja_mes.js").read_text(encoding="utf-8")
    assert "x.cambios_tras_cierre || x.base_tras_cierre" in js
    assert "const fraseBase" in js and "fraseDia(x)" in js
