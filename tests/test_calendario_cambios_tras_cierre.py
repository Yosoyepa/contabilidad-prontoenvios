"""Vista Mes: un día que cambió después del cierre (QA1-cajero-04, la regla SER-04 de la caja del día).

La caja del día ya decía «Cambió tras el cierre» y «al cerrar debía haber $ 54.000; con los cambios, $ 74.000»
(services/caja.resumen_dia, cambios_tras_cierre). La vista Mes no lo sabía: la celda decía «Cerrada», su texto «El
cuadre cuadró», arriba «1 caja cerrada, sin diferencias» y «Por hacer» no lo mencionaba. Aquí:

- services/calendario.mes trae, por día, `cambios_tras_cierre` con las MISMAS cifras de la caja del día (la misma
  función hace la cuenta), y en los totales `cambiadas`.
- Lo que no es un cambio tras el cierre: un crédito (no toca el efectivo), un cuadre importado del Excel, una caja
  reabierta.
- /api/calendario lo trae para la administradora y el cajero; sin la casilla «informes» el cajero no recibe las
  entregas (como los demás totales de entregas).
- La pantalla lo dice: la celda, su texto, «Cuadre del mes», «Por hacer» y la leyenda (el comportamiento con teclado y
  ratón reales lo prueba el guion de la corrección, con capturas).
- Inicio: la administradora tiene el pendiente «Revisar la caja del …», que se va al reabrir y cerrar de nuevo.
"""
from __future__ import annotations

import re

import pytest

from app import db
from app.config import APP_DIR
from app.services import caja, calendario, pendientes, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import pesos

DIA = "2026-03-10"                     # martes
HOY = "2026-03-20"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}


def _cat(conn, clave: str) -> int:
    return Categorizador(conn).id_por_clave(clave)


def mov(conn, fecha, valor, tipo="ingreso", cuenta="efectivo", **extra) -> int:
    with db.transaccion(conn):
        if extra.pop("credito", False):
            extra["tercero_id"] = terceros.obtener_o_crear(conn, "Cliente de prueba")
            return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, es_credito=True, **extra)
        return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, cuenta_id=mv.cuentas_por_clave(conn)[cuenta],
                        **extra)


def cerrar(conn, fecha, contado, entrega=0) -> dict:
    with db.transaccion(conn):
        return caja.cerrar(conn, fecha, {"otros": contado}, entrega)


def dia(r: dict, fecha: str) -> dict:
    return next(d for d in r["dias"] if d["fecha"] == fecha)


def el_mes(conn) -> dict:
    return calendario.mes(conn, 2026, 3, hoy=HOY)


# ---------------------------------------------------------------------------------------------------------------------
# El servicio
# ---------------------------------------------------------------------------------------------------------------------
def test_el_dia_que_cambio_despues_del_cierre_se_ve_en_el_mes(conn):
    """El caso de los datos de prueba: se cierra cuadrada con $ 54.000 y después entra un pago de crédito de $ 20.000
    en efectivo con fecha de ese día."""
    mov(conn, DIA, 54000)
    cerrar(conn, DIA, 54000, entrega=4000)
    r = el_mes(conn)
    assert dia(r, DIA)["cambios_tras_cierre"] is None and r["totales"]["cambiadas"] == 0

    mov(conn, DIA, 20000, categoria_id=_cat(conn, "recaudo"), descripcion="Pago de crédito")
    r = el_mes(conn)
    d = dia(r, DIA)
    cambios = {"esperado_al_cerrar": 54000, "esperado_ahora": 74000, "contado": 54000, "diferencia_ahora": -20000,
               "entrega_al_cerrar": 4000, "entrega_ahora": 4000}
    assert d["cambios_tras_cierre"] == cambios == caja.resumen_dia(conn, DIA)["cambios_tras_cierre"]
    assert d["estado"] == "cerrada" and d["cerrado"] is True
    assert d["diferencia"] == 0                       # el cuadre guardado al cerrar no se toca
    t = r["totales"]
    assert t["cambiadas"] == 1 and t["cuadres"] == 1 and t["con_diferencia"] == 0
    for otro in r["dias"]:
        if otro["fecha"] != DIA:
            assert otro["cambios_tras_cierre"] is None


def test_lo_que_no_es_un_cambio_tras_el_cierre(conn):
    d1, d2, d3, d4 = "2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"
    # un crédito después del cierre no toca el efectivo
    mov(conn, d1, 10000)
    cerrar(conn, d1, 10000)
    mov(conn, d1, 8000, credito=True, guia="G-CR")
    # una caja reabierta ya no está cerrada: lo dice «Abierta», no «Cambió»
    mov(conn, d2, 5000)
    cerrar(conn, d2, 15000)
    with db.transaccion(conn):
        caja.reabrir(conn, d2, None, motivo="Contar de nuevo")
    mov(conn, d2, 1000)
    # un cuadre importado del Excel no se compara (allí la base no existía)
    with db.transaccion(conn):
        imp = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('CAJA.xlsx', 'abc', "
                           "'caja_diaria')").lastrowid
        conn.execute("INSERT INTO cierres(fecha, efectivo_contado, efectivo_esperado, diferencia, cerrado, cerrado_en, "
                     "importacion_id) VALUES (?, 1000, 2000, -1000, 1, '2026-03-20 10:00:00', ?)", (d3, imp))
    mov(conn, d3, 7000, importacion_id=imp)
    # cerrada, sin nada después
    mov(conn, d4, 3000)
    cerrar(conn, d4, 18000)
    r = el_mes(conn)
    for f in (d1, d2, d3, d4):
        assert dia(r, f)["cambios_tras_cierre"] is None, f
        assert caja.resumen_dia(conn, f)["cambios_tras_cierre"] is None, f
    assert dia(r, d2)["estado"] == "abierta"
    assert r["totales"]["cambiadas"] == 0


def test_las_cifras_son_las_de_la_caja_del_dia(conn):
    """Varios días cerrados con cambios distintos: cada uno con las cifras de resumen_dia, también la entrega del cierre
    anulada aparte y un cierre viejo sin base guardada (la base es la propuesta, como en la caja del día)."""
    d1, d2, d3, d4 = "2026-03-02", "2026-03-03", "2026-03-04", "2026-03-06"
    mov(conn, d1, 50000)
    cerrar(conn, d1, 50000, entrega=30000)            # quedan 20.000
    mov(conn, d1, 4000, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion="Resma")
    mov(conn, d2, 12000)
    cerrar(conn, d2, 32000, entrega=10000)            # base 20.000 + 12.000
    entrega = db.escalar(conn, "SELECT id FROM movimientos WHERE origen = 'cierre' AND fecha = ?", (d2,))
    with db.transaccion(conn):
        mv.anular(conn, entrega, "prueba")            # solo cambia la entrega del cierre
    mov(conn, d3, 9000)
    cerrar(conn, d3, 31000)
    mov(conn, d3, 2500, tipo="transferencia", cuenta="efectivo",
        cuenta_destino_id=mv.cuentas_por_clave(conn)["banco"])
    with db.transaccion(conn):                        # un cierre de antes, sin base guardada
        conn.execute("INSERT INTO cierres(fecha, efectivo_contado, efectivo_esperado, diferencia, cerrado, cerrado_en, "
                     "entrega_cierre) VALUES (?, 40000, 40000, 0, 1, '2026-03-06 19:00:00', 0)", (d4,))
    mov(conn, d4, 6000)
    r = el_mes(conn)
    cambiadas = 0
    for d in r["dias"]:
        if not d["cerrado"]:
            assert d["cambios_tras_cierre"] is None
            continue
        assert d["cambios_tras_cierre"] == caja.resumen_dia(conn, d["fecha"])["cambios_tras_cierre"], d["fecha"]
        cambiadas += d["cambios_tras_cierre"] is not None
    assert dia(r, d2)["cambios_tras_cierre"]["entrega_ahora"] == 0
    assert dia(r, d2)["cambios_tras_cierre"]["esperado_al_cerrar"] == dia(r, d2)["cambios_tras_cierre"]["esperado_ahora"]
    assert cambiadas == r["totales"]["cambiadas"] == 4


# ---------------------------------------------------------------------------------------------------------------------
# La web
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def dia_cambiado(admin, venta):
    assert venta(admin, valor=54000).status_code == 200
    r = admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"50000": 1, "2000": 2}, "entrega": 4000})
    assert r.status_code == 200, r.text
    assert venta(admin, valor=20000).status_code == 200      # la administradora registra después del cierre
    return admin


def test_la_api_del_calendario_lo_trae(dia_cambiado, cajero, permisos):
    j = dia_cambiado.get("/api/calendario?anio=2026&mes=3").json()
    d = dia(j, DIA)
    assert d["cambios_tras_cierre"] == {"esperado_al_cerrar": 54000, "esperado_ahora": 74000, "contado": 54000,
                                        "diferencia_ahora": -20000, "entrega_al_cerrar": 4000, "entrega_ahora": 4000}
    assert j["totales"]["cambiadas"] == 1
    assert dia(cajero.get("/api/calendario?anio=2026&mes=3").json(), DIA)["cambios_tras_cierre"] == d["cambios_tras_cierre"]
    # sin «informes» el cajero no recibe las entregas (como el total de entregas del día y del mes)
    permisos(informes=False)
    c = dia(cajero.get("/api/calendario?anio=2026&mes=3").json(), DIA)["cambios_tras_cierre"]
    assert (c["esperado_al_cerrar"], c["esperado_ahora"]) == (54000, 74000)
    assert c["entrega_al_cerrar"] is None and c["entrega_ahora"] is None


# ---------------------------------------------------------------------------------------------------------------------
# La pantalla (lo que se ve lo prueba el guion de la corrección con Edge; aquí, que el comportamiento lo use)
# ---------------------------------------------------------------------------------------------------------------------
def _js() -> str:
    return (APP_DIR / "static" / "js" / "caja_mes.js").read_text(encoding="utf-8")


def _metodo(js: str, nombre: str) -> str:
    m = re.search(r"\n    " + nombre + r"\([^)]*\) \{\n(.*?)\n    \},?\n", js, re.S)
    assert m, f"caja_mes.js no tiene {nombre}()"
    return m.group(1)


def test_la_pantalla_lo_dice():
    js = _js()
    # la celda: «Cambió», en ámbar, como «Cambió tras el cierre» de la caja del día
    # (también si lo que cambió es la base: QA1-cifras-02, tests/test_caja_mes_base_tras_cierre.py)
    assert re.search(r"const cambioTrasCierre = x => x\.estado === 'cerrada' && "
                     r"!!\(x\.cambios_tras_cierre \|\| x\.base_tras_cierre\);", js)
    assert "if (cambioTrasCierre(x)) return 'Cambió';" in _metodo(js, "textoEstado")
    assert "if (cambioTrasCierre(x)) return 'alerta';" in _metodo(js, "claseEstado")
    # su texto ya no dice «El cuadre cuadró» a secas
    desc = _metodo(js, "descripcion")
    assert "Cambió después del cierre" in desc and "Al cerrar" in desc
    # el cuadre del mes no dice «sin diferencias» sin advertirlo
    assert "cambiadas" in _metodo(js, "notaCuadre") and "después del cierre" in _metodo(js, "notaCuadre")
    # «Por hacer»: «Revisar la caja del …»
    hacer = _metodo(js, "porHacer")
    assert "fraseDia(x)" in hacer and "Revisar la caja del" in hacer and "después del cierre" in hacer
    assert "fraseCambio(x.cambios_tras_cierre)" in js
    # «Diferencias de cuadre» tampoco dice «cuadraron» sin advertirlo
    assert "cambiadas" in _metodo(js, "vacioDiferencias")
    html = (APP_DIR / "templates" / "caja_mes.html").read_text(encoding="utf-8")
    assert re.search(r'<span x-show="hayCambios\(\)"><span class="punto punto-alerta"></span>Cambió tras el cierre</span>',
                     html)
    assert re.search(r"\n    hayCambios\(\) \{", js), "la leyenda usa hayCambios(), que caja_mes.js debe tener"


# ---------------------------------------------------------------------------------------------------------------------
# Inicio: el pendiente de la administradora
# ---------------------------------------------------------------------------------------------------------------------
def _lista(conn, usuario=ADMIN) -> dict[str, dict]:
    return {i["clave"]: i for i in pendientes.calcular(conn, usuario, HOY)["items"]}


def test_el_pendiente_de_inicio(conn):
    with db.transaccion(conn):
        for u in (ADMIN, CAJERO):
            conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (?, ?, ?, 'x', ?)",
                         (u["id"], u["usuario"], u["nombre"], u["rol"]))
    mov(conn, DIA, 54000)
    cerrar(conn, DIA, 54000, entrega=4000)
    assert "caja_cambio_tras_cierre" not in _lista(conn)
    mov(conn, DIA, 20000, categoria_id=_cat(conn, "recaudo"), descripcion="Pago de crédito")
    p = _lista(conn)["caja_cambio_tras_cierre"]
    assert p == {"clave": "caja_cambio_tras_cierre", "nivel": "media",
                 "titulo": "Revisar la caja del martes 10 de marzo",
                 "detalle": f"Cambió después del cierre: al cerrar debía haber {pesos(54000)}; con los cambios, "
                            f"{pesos(74000)}.",
                 "cantidad": 1, "valor": None, "enlace": f"/caja/{DIA}", "texto_enlace": "Revisar"}
    assert "caja_cambio_tras_cierre" not in _lista(conn, CAJERO)          # el cajero no puede reabrirla
    # otro día cambiado: una sola línea para los dos
    mov(conn, "2026-03-12", 10000)
    cerrar(conn, "2026-03-12", 80000)
    mov(conn, "2026-03-12", 3000, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion="Resma")
    p = _lista(conn)["caja_cambio_tras_cierre"]
    assert p["titulo"] == "Revisar 2 cajas que cambiaron después del cierre"
    assert p["detalle"] == "Cambiaron: 10 y 12 de marzo. Empiece por la del martes 10 de marzo."
    assert p["enlace"] == f"/caja/{DIA}" and p["cantidad"] == 2
    # se resuelve al reabrir y cerrar de nuevo
    for f, contado in ((DIA, 70000), ("2026-03-12", 77000)):
        with db.transaccion(conn):
            caja.reabrir(conn, f, 1, motivo="Cerrar con los cambios")
        cerrar(conn, f, contado)
    assert "caja_cambio_tras_cierre" not in _lista(conn)


def test_el_pendiente_no_mira_los_meses_cerrados(conn):
    mov(conn, DIA, 54000)
    cerrar(conn, DIA, 54000)
    mov(conn, DIA, 1000, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion="Lápiz")
    assert "caja_cambio_tras_cierre" in _lista(conn)
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 3)")
    assert "caja_cambio_tras_cierre" not in _lista(conn)      # ya no se puede reabrir: nada que hacer
    assert dia(el_mes(conn), DIA)["cambios_tras_cierre"] is not None   # la celda sí lo sigue diciendo
