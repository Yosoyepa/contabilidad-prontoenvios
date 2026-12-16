"""Caja del día (app/services/caja.py y app/web/caja.py): base, cuadre, cierre, reapertura y lo que ve el cajero.

Cada prueba dice el hallazgo que comprueba: REN-01 (la base suma el efectivo de los días sin cerrar), REN-05 (cuentas
inactivas con su nombre), REN-07 y CJ7 (vendido, recibido y crédito sin pagar), SER-04 (cuadre viejo tras reabrir y
cambios después del cierre), SER-05 (base distinta de la propuesta), SER-16 (fechas imposibles y días futuros), F15
(cajero sin «Movimientos de otros días»), F16 (avisos y largos de guía) e IM2/IM4 (la hoja impresa).
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from app import db
from app.services import caja, cartera, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import ErrorValidacion

DIA = "2026-03-10"
D1, D2, D3 = "2026-03-02", "2026-03-03", "2026-03-04"
SIN_PERMISO = ("No tiene permiso para ver los movimientos de otros días. Si lo necesita, pídale a la administradora "
               "que se lo habilite en Configuración.")


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas (servicio, sin servidor web)
# ---------------------------------------------------------------------------------------------------------------------
def _cu(conn) -> dict[str, int]:
    return mv.cuentas_por_clave(conn)


def _cat(conn, clave: str) -> int:
    return Categorizador(conn).id_por_clave(clave)


def mov(conn, fecha, valor, tipo="ingreso", cuenta="efectivo", **extra) -> int:
    with db.transaccion(conn):
        if extra.pop("credito", False):
            extra["tercero_id"] = terceros.obtener_o_crear(conn, extra.pop("cliente", "Cliente"))
            return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, es_credito=True, **extra)
        return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, cuenta_id=_cu(conn)[cuenta], **extra)


def cerrar(conn, fecha, contado, entrega=0, **extra) -> dict:
    with db.transaccion(conn):
        return caja.cerrar(conn, fecha, {"otros": contado}, entrega, **extra)


def bitacora(conn, accion: str) -> str:
    return db.escalar(conn, "SELECT detalle FROM bitacora WHERE accion = ? ORDER BY id DESC LIMIT 1", (accion,))


# ---------------------------------------------------------------------------------------------------------------------
# REN-01: la base propuesta suma el efectivo de los días que no se cerraron o se reabrieron
# ---------------------------------------------------------------------------------------------------------------------
def test_base_con_un_dia_sin_cerrar_que_consigno(conn):
    mov(conn, D1, 600000)
    cerrar(conn, D1, 600000)                       # quedan 600.000
    with db.transaccion(conn):                     # el día 2 se consignan 500.000 y no se cierra
        mv.crear(conn, fecha=D2, tipo="transferencia", valor=500000, cuenta_id=_cu(conn)["efectivo"],
                 cuenta_destino_id=_cu(conn)["banco"])
    r = caja.resumen_dia(conn, D3)
    assert r["base_sugerida"] == 100000 and r["base_inicial"] == 100000 and r["base_guardada"] is None
    assert r["ultimo_cierre"] == {"fecha": D1, "queda": 600000, "cambio": 0}     # cambio: QA1-cifras-02
    assert r["dias_en_base"] == [{"fecha": D2, "efecto": -500000, "reabierta": False}]
    c = cerrar(conn, D3, 100000)                   # al contar lo que de verdad hay, no sale un faltante falso
    assert c["cierre"]["diferencia"] == 0 and c["cierre"]["efectivo_esperado"] == 100000


def test_base_con_un_dia_reabierto(conn):
    mov(conn, D1, 50000)
    cerrar(conn, D1, 50000)                        # quedan 50.000
    mov(conn, D2, 30000)                           # ventas en efectivo
    mov(conn, D2, 9000, credito=True)              # el crédito no entra a la caja
    mov(conn, D2, 4000, cuenta="nequi1")           # Nequi tampoco
    anulada = mov(conn, D2, 7000)
    with db.transaccion(conn):
        mv.anular(conn, anulada, "repetida")
    assert caja.sugerir_base(conn, D3) == 80000
    cerrar(conn, D2, 80000, entrega=30000)         # se entregan 30.000: quedan 50.000
    assert caja.sugerir_base(conn, D3) == 50000 and caja.resumen_dia(conn, D3)["dias_en_base"] == []
    with db.transaccion(conn):
        caja.reabrir(conn, D2, None)               # la entrega del cierre se anula: vuelve a haber 80.000
    r = caja.resumen_dia(conn, D3)
    assert r["base_sugerida"] == 80000
    assert r["dias_en_base"] == [{"fecha": D2, "efecto": 30000, "reabierta": True}]


def test_sin_cierres_la_base_es_cero(conn):
    mov(conn, D1, 10000)
    r = caja.resumen_dia(conn, D2)
    assert r["base_sugerida"] == 0 and r["ultimo_cierre"] is None and r["dias_en_base"] == []


# ---------------------------------------------------------------------------------------------------------------------
# SER-05: una base distinta de la propuesta se acepta, con su nota y las dos cifras en la bitácora
# ---------------------------------------------------------------------------------------------------------------------
def test_base_distinta_de_la_propuesta(conn):
    mov(conn, D1, 50000)
    cerrar(conn, D1, 50000)
    with db.transaccion(conn):
        caja.guardar_base(conn, D2, 20000, None, nota="Se pagó el arriendo con la base")
    detalle = bitacora(conn, "base_caja")
    assert "20000" in detalle and "50000" in detalle and "Se pagó el arriendo con la base" in detalle
    r = caja.resumen_dia(conn, D2)
    assert (r["base_inicial"], r["base_guardada"], r["base_sugerida"], r["base_distinta"]) == (20000, 20000, 50000, True)
    with db.transaccion(conn):
        caja.guardar_base(conn, D2, 50000, None)        # sin nota también se acepta
    assert caja.resumen_dia(conn, D2)["base_distinta"] is False
    with pytest.raises(ErrorValidacion):
        with db.transaccion(conn):
            caja.guardar_base(conn, D2, -1, None)


def test_el_primer_dia_no_avisa_base_distinta(conn):
    with db.transaccion(conn):
        caja.guardar_base(conn, D1, 100000, None)
    r = caja.resumen_dia(conn, D1)
    assert r["base_inicial"] == 100000 and r["base_distinta"] is False


# ---------------------------------------------------------------------------------------------------------------------
# CJ7, CJ8, REN-07: vendido y recibido por separado; los pagos de crédito no son ventas; crédito sin pagar
# ---------------------------------------------------------------------------------------------------------------------
def test_vendido_recibido_y_credito_sin_pagar(conn):
    envios, recaudo = _cat(conn, "envios"), _cat(conn, "recaudo")
    mov(conn, DIA, 10000, guia="G1", categoria_id=envios)
    credito = mov(conn, DIA, 12000, guia="G2", categoria_id=envios, credito=True, cliente="Notaría Primera")
    mov(conn, DIA, 5000, cuenta="nequi1")                                  # venta sin guía
    mov(conn, DIA, 7000, guia="G0", categoria_id=recaudo)                  # pago de un crédito anterior
    mov(conn, DIA, 3000, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion="Papel")
    mov(conn, DIA, 50000, tipo="egreso", categoria_id=_cat(conn, "propietaria"), descripcion="Entrega")
    t = caja.resumen_dia(conn, DIA)["totales"]
    assert (t["vendido"], t["recibido"], t["ventas"], t["creditos"], t["recaudos"]) == (27000, 22000, 15000, 12000, 7000)
    assert (t["n_ventas"], t["n_contado"], t["n_creditos"], t["n_recaudos"], t["n_gastos"], t["n_entregas"]) == (
        3, 2, 1, 1, 1, 1)
    assert (t["creditos_sin_pagar"], t["n_creditos_sin_pagar"], t["n_guias"]) == (12000, 1, 2)
    assert (t["gastos"], t["entregas"]) == (3000, 50000)                   # las entregas no son gastos
    ef = next(c for c in t["por_cuenta"] if c["clave"] == "efectivo")
    assert (ef["ventas"], ef["n_ventas"], ef["recaudos"], ef["n_recaudos"], ef["ingresos"]) == (10000, 1, 7000, 1, 17000)
    assert (ef["egresos"], ef["retiros"], ef["neto"]) == (3000, 50000, -36000)
    with db.transaccion(conn):
        cartera.cobrar(conn, [credito], "2026-03-12", _cu(conn)["nequi1"], None)
    t = caja.resumen_dia(conn, DIA)["totales"]
    assert (t["creditos"], t["creditos_sin_pagar"], t["n_creditos_sin_pagar"]) == (12000, 0, 0)


def test_cuenta_inactiva_con_su_nombre(conn):
    mov(conn, DIA, 5000, cuenta="nequi2")
    nombre = db.escalar(conn, "SELECT nombre FROM cuentas WHERE clave = 'nequi2'")
    with db.transaccion(conn):
        conn.execute("UPDATE cuentas SET activa = 0 WHERE clave IN ('nequi2', 'banco')")
    t = caja.resumen_dia(conn, DIA)["totales"]
    n2 = next(c for c in t["por_cuenta"] if c["clave"] == "nequi2")
    assert n2["cuenta"] == nombre and n2["activa"] is False and n2["ventas"] == 5000
    assert not any(c["cuenta"].startswith("Cuenta ") for c in t["por_cuenta"])
    assert not any(c["clave"] == "banco" for c in t["por_cuenta"])        # inactiva y sin movimiento: no sale


# ---------------------------------------------------------------------------------------------------------------------
# El cuadre: la entrega del cierre va aparte de lo que debe haber
# ---------------------------------------------------------------------------------------------------------------------
def test_cuadre_y_entrega_del_cierre(conn):
    cu = _cu(conn)
    with db.transaccion(conn):
        caja.guardar_base(conn, DIA, 10000, None)
    mov(conn, DIA, 20000)
    mov(conn, DIA, 3000, tipo="egreso", categoria_id=_cat(conn, "cafeteria"), descripcion="Tintos")
    mov(conn, DIA, 2000, tipo="egreso", categoria_id=_cat(conn, "propietaria"), descripcion="Entrega")
    with db.transaccion(conn):
        mv.crear(conn, fecha=DIA, tipo="transferencia", valor=1000, cuenta_id=cu["efectivo"],
                 cuenta_destino_id=cu["banco"])
        mv.crear(conn, fecha=DIA, tipo="transferencia", valor=500, cuenta_id=cu["banco"], cuenta_destino_id=cu["efectivo"])
    c = caja.resumen_dia(conn, DIA)["cuadre"]
    assert (c["base"], c["recibido"], c["n_recibido"], c["gastos"], c["n_gastos"]) == (10000, 20000, 1, 3000, 1)
    assert (c["entregas"], c["n_entregas"], c["entradas"], c["salidas"], c["debe_haber"]) == (2000, 1, 500, 1000, 24500)
    assert c["entrega_cierre"] == 0
    r = cerrar(conn, DIA, 24500, entrega=20000)
    assert (r["cierre"]["efectivo_esperado"], r["cierre"]["diferencia"], r["cierre"]["queda_en_caja"]) == (24500, 0, 4500)
    assert r["cuadre"]["debe_haber"] == 24500 and r["cuadre"]["entrega_cierre"] == 20000 and r["cuadre"]["entregas"] == 2000
    assert r["efectivo_esperado"] == 4500 and r["cambios_tras_cierre"] is None
    assert r["cierre"]["cerrado_por_nombre"] is None and r["cierre"]["importado"] is False


# ---------------------------------------------------------------------------------------------------------------------
# SER-04: reabrir guarda el cuadre anterior en la bitácora; cambios después del cierre
# ---------------------------------------------------------------------------------------------------------------------
def test_reabrir_con_motivo(conn):
    mov(conn, DIA, 50000)
    cerrar(conn, DIA, 50000, entrega=30000)
    with db.transaccion(conn):
        caja.reabrir(conn, DIA, None, motivo="Faltó registrar un gasto")
    detalle = bitacora(conn, "reabrir_caja")
    assert detalle.startswith(DIA) and "Motivo: Faltó registrar un gasto" in detalle
    assert "contado $ 50.000" in detalle and "entrega $ 30.000" in detalle and "queda $ 20.000" in detalle
    r = caja.resumen_dia(conn, DIA)
    assert r["cerrado"] is False and r["cambios_tras_cierre"] is None
    assert r["reapertura"]["motivo"] == "Faltó registrar un gasto" and r["reapertura"]["en"]
    assert r["cuadre"]["entrega_cierre"] == 0 and r["efectivo_esperado"] == 50000
    with db.transaccion(conn):                     # la llamada de antes, sin motivo, sigue sirviendo
        caja.cerrar(conn, DIA, {"otros": 50000}, 0)
        caja.reabrir(conn, DIA, None)
    assert caja.resumen_dia(conn, DIA)["reapertura"]["motivo"] is None


def test_cambios_despues_del_cierre(conn):
    mov(conn, DIA, 50000)
    cerrar(conn, DIA, 50000, entrega=30000)
    mov(conn, DIA, 10000, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion="Resma")
    r = caja.resumen_dia(conn, DIA)
    assert r["cerrado"] is True
    assert r["cambios_tras_cierre"] == {"esperado_al_cerrar": 50000, "esperado_ahora": 40000, "contado": 50000,
                                        "diferencia_ahora": 10000, "entrega_al_cerrar": 30000, "entrega_ahora": 30000}
    entrega = db.escalar(conn, "SELECT id FROM movimientos WHERE origen = 'cierre'")
    with db.transaccion(conn):
        mv.anular(conn, entrega, "prueba")
    assert caja.resumen_dia(conn, DIA)["cambios_tras_cierre"]["entrega_ahora"] == 0


def test_el_cuadre_importado_no_se_compara(conn):
    mov(conn, DIA, 50000)
    with db.transaccion(conn):
        imp = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('C.xlsx', 'x', "
                           "'caja_diaria')").lastrowid
        conn.execute("INSERT INTO cierres(fecha, efectivo_contado, efectivo_esperado, diferencia, cerrado, cerrado_en, "
                     "importacion_id) VALUES (?, 1000, 2000, -1000, 1, '2026-03-20 10:00:00', ?)", (DIA, imp))
    r = caja.resumen_dia(conn, DIA)
    assert r["cerrado"] is True and r["cierre"]["importado"] is True and r["cambios_tras_cierre"] is None


def test_un_dia_importado_que_se_reabre_y_se_cierra_queda_como_cierre_del_programa(conn):
    """IM-P5 (pedido de Importar): la administradora reabre un día importado, pone la base y lo vuelve a cerrar con su
    conteo. Ese cierre ya es suyo: no dice «importado», guarda la base con que se cuadró, compara el cuadre con lo que
    cambie después (SER-04) y en las diferencias de cuadre no va como «Importado de Excel». Antes la fila conservaba
    el importacion_id de la importación y seguía siendo un cuadre importado, sin comparar."""
    from app.services import calendario

    mov(conn, DIA, 50000)
    with db.transaccion(conn):
        imp = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('C.xlsx', 'x', "
                           "'caja_diaria')").lastrowid
        conn.execute("INSERT INTO cierres(fecha, base_inicial, efectivo_contado, efectivo_esperado, diferencia, cerrado, "
                     "cerrado_en, importacion_id) VALUES (?, 0, 1000, 2000, -1000, 1, '2026-03-20 10:00:00', ?)",
                     (DIA, imp))
        caja.reabrir(conn, DIA, None, motivo="Contar la caja")
        caja.guardar_base(conn, DIA, 20000, None)
    r = cerrar(conn, DIA, 70000, entrega=60000)
    assert r["cierre"]["importado"] is False and r["cierre"]["importacion_id"] is None
    assert (r["base_inicial"], r["cierre"]["base_inicial"]) == (20000, 20000)
    assert (r["cierre"]["efectivo_esperado"], r["cierre"]["diferencia"], r["cierre"]["queda_en_caja"]) == (70000, 0, 10000)
    assert r["cambios_tras_cierre"] is None
    mov(conn, DIA, 5000, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion="Resma")
    cambios = caja.resumen_dia(conn, DIA)["cambios_tras_cierre"]
    assert cambios is not None and (cambios["esperado_al_cerrar"], cambios["esperado_ahora"]) == (70000, 65000)
    (persona,) = calendario.diferencias(conn, DIA, DIA)["por_cajero"]
    assert persona["importado"] is False and persona["cuadres"] == 1


# ---------------------------------------------------------------------------------------------------------------------
# SER-16: nadie cierra un día que todavía no llega
# ---------------------------------------------------------------------------------------------------------------------
def test_no_se_cierra_un_dia_futuro(conn):
    manana = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ErrorValidacion) as e:
        with db.transaccion(conn):
            caja.cerrar(conn, manana, {}, 0)
    assert "todavía no llega" in str(e.value)
    assert not caja.dia_cerrado(conn, manana)


def test_no_se_guarda_la_base_de_un_dia_futuro(conn):
    """SER-16 (revisión): la base de un día que todavía no llega tampoco se guarda; antes se aceptaba (la revisión la
    guardó para el 31 de diciembre) y ese día habría arrancado con una base vieja en vez de la propuesta."""
    manana = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ErrorValidacion) as e:
        with db.transaccion(conn):
            caja.guardar_base(conn, manana, 50000, None)
    assert "todavía no llega" in str(e.value)
    assert db.escalar(conn, "SELECT COUNT(*) FROM cierres WHERE fecha = ?", (manana,)) == 0
    with db.transaccion(conn):                     # la de hoy sí
        caja.guardar_base(conn, date.today().isoformat(), 50000, None)
    assert caja.resumen_dia(conn, date.today().isoformat())["base_guardada"] == 50000


# ---------------------------------------------------------------------------------------------------------------------
# F16: largos de guía de esta oficina (con 2 % o más de las últimas guías)
# ---------------------------------------------------------------------------------------------------------------------
def test_largos_de_guia(conn):
    efectivo = _cu(conn)["efectivo"]
    with db.transaccion(conn):
        for i in range(5):
            conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, guia) VALUES (?, 'ingreso', ?, 1000, ?)",
                         (DIA, efectivo, f"{6110841000000 + i}"))
    assert caja.largos_guia(conn) == []            # con tan pocas guías no se avisa nada
    with db.transaccion(conn):
        for i, largo in enumerate([13] * 75 + [12] * 19 + [9]):
            conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, guia) VALUES (?, 'ingreso', ?, 1000, ?)",
                         (DIA, efectivo, str(10 ** (largo - 1) + i)))
    assert caja.largos_guia(conn) == [12, 13]      # la de 9 cifras es menos del 2 %


# ---------------------------------------------------------------------------------------------------------------------
# Por la API
# ---------------------------------------------------------------------------------------------------------------------
def test_cajero_sin_movimientos_ve_hoy_y_los_dias_abiertos(admin, cajero, permisos, venta):
    """F15: sin «Movimientos de otros días» el cajero abre hoy y los días anteriores que sigan abiertos (para
    cerrarlos); los cerrados y los futuros lo llevan a /caja con el aviso de por qué (comun.ir_sin_permiso; PS-1,
    QA1-cajero-17) y la API responde 403 con la frase."""
    hoy = date.today().isoformat()
    abierto, cerrado = DIA, "2026-03-09"
    futuro = (date.today() + timedelta(days=1)).isoformat()
    assert venta(admin, guia="A1", fecha=abierto).status_code == 200
    assert venta(admin, guia="C1", fecha=cerrado).status_code == 200
    assert admin.post(f"/api/caja/{cerrado}/cerrar", json={"conteo": {"otros": 12000}, "entrega": 0}).status_code == 200
    permisos(movimientos=False)
    for ruta in ("/caja", f"/caja/{hoy}", f"/caja/{abierto}", f"/imprimir/caja/{abierto}", f"/api/caja/{abierto}",
                 f"/api/caja/{hoy}"):
        assert cajero.get(ruta, follow_redirects=False).status_code == 200, ruta
    for ruta in (f"/caja/{cerrado}", f"/caja/{futuro}", f"/imprimir/caja/{cerrado}", f"/imprimir/caja/{futuro}"):
        r = cajero.get(ruta, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/caja?sin-permiso=movimientos", ruta
    for ruta in (f"/api/caja/{cerrado}", f"/api/caja/{futuro}"):
        r = cajero.get(ruta)
        assert r.status_code == 403, ruta
        assert r.json() == {"detail": SIN_PERMISO, "mensaje": SIN_PERMISO, "permiso": "movimientos"}
    for ruta in (f"/caja/{cerrado}", f"/imprimir/caja/{cerrado}", f"/api/caja/{cerrado}", f"/api/caja/{futuro}"):
        assert admin.get(ruta, follow_redirects=False).status_code == 200, ruta
    permisos(movimientos=True)
    assert cajero.get(f"/api/caja/{cerrado}").status_code == 200
    assert cajero.get(f"/caja/{cerrado}", follow_redirects=False).status_code == 200


def test_fechas_imposibles_lejanas_y_futuras(admin, cajero):
    assert admin.get("/api/caja/2026-02-30").status_code == 400
    lejos = (date.today() + timedelta(days=800)).isoformat()
    r = admin.get(f"/api/caja/{lejos}")
    assert r.status_code == 400 and "año" in r.json()["detail"]
    r = admin.get(f"/caja/{lejos}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/caja"
    manana = (date.today() + timedelta(days=1)).isoformat()
    for quien in (admin, cajero):
        r = quien.post(f"/api/caja/{manana}/cerrar", json={"conteo": {}, "entrega": 0})
        assert r.status_code == 400 and "todavía no llega" in r.json()["detail"]
    assert admin.get(f"/api/caja/{manana}").json()["cerrado"] is False


def test_diferencias_de_cuadre_con_la_url_del_contrato(admin, cajero, permisos, venta):
    """F07 (pedido de Caja · mes): /api/caja/diferencias es la tabla de diferencias de cuadre, la misma de
    /api/calendario/diferencias, y no una fecha que no sirve (antes respondía 400 «La fecha … no es válida»)."""
    assert venta(admin, guia="D1", fecha=DIA).status_code == 200
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 9000}, "entrega": 0}).status_code == 200
    params = {"desde": "2026-03-01", "hasta": "2026-03-31"}
    a = admin.get("/api/caja/diferencias", params=params)
    assert a.status_code == 200, a.text
    assert a.json() == admin.get("/api/calendario/diferencias", params=params).json()
    assert a.json()["filas"]
    permisos(movimientos=False)
    assert cajero.get("/api/caja/diferencias", params=params).status_code == 403
    assert admin.get(f"/api/caja/{DIA}").status_code == 200          # las fechas siguen siendo fechas


def test_caja_mes_sin_el_mes_lleva_al_mes_de_hoy(admin):
    r = admin.get("/caja/mes", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/caja/mes/{date.today().isoformat()[:7]}"


def test_el_dia_trae_lo_que_la_pantalla_necesita(admin, venta):
    assert venta(admin, guia="6110841000001", valor=12000).status_code == 200
    r = admin.get(f"/api/caja/{DIA}").json()
    assert r["avisos"] == {"venta_desde": 200000, "gasto_desde": 500000}
    assert r["comprobante_automatico"] is True and r["largos_guia"] == [] and r["denominaciones"]
    assert r["totales"]["vendido"] == 12000 and r["cuadre"]["debe_haber"] == 12000
    assert r["certipostal"] == {"estado": "sin_comparar", "diferencias": None}
    admin.put("/api/config", json={"aviso_venta_desde": "0", "comprobante_automatico": "no"})
    r = admin.get(f"/api/caja/{DIA}").json()
    assert r["avisos"]["venta_desde"] == 0 and r["comprobante_automatico"] is False


def test_base_con_nota_por_la_api(admin, venta, sql):
    assert venta(admin, guia="B1", valor=50000, fecha="2026-03-09").status_code == 200
    assert admin.post("/api/caja/2026-03-09/cerrar", json={"conteo": {"otros": 50000}, "entrega": 0}).status_code == 200
    r = admin.post(f"/api/caja/{DIA}/base", json={"base": 20000, "nota": "Se pagó el arriendo"})
    assert r.status_code == 200, r.text
    assert (r.json()["base_inicial"], r.json()["base_sugerida"], r.json()["base_distinta"]) == (20000, 50000, True)
    detalle = sql("SELECT detalle FROM bitacora WHERE accion = 'base_caja' ORDER BY id DESC LIMIT 1")[0]["detalle"]
    assert "20000" in detalle and "50000" in detalle and "Se pagó el arriendo" in detalle


def test_la_base_de_otro_dia_por_la_api(admin, cajero, permisos, venta):
    """SER-16 y F15 en la base (revisión): nadie guarda la base de un día que no llega (400 con la frase), y el cajero
    sin «Movimientos de otros días» no la guarda en un día que no puede abrir (403, como GET /api/caja/{fecha})."""
    hoy = date.today().isoformat()
    manana = (date.today() + timedelta(days=1)).isoformat()
    r = admin.post(f"/api/caja/{manana}/base", json={"base": 1000})
    assert r.status_code == 400 and "todavía no llega" in r.json()["detail"]
    cerrado = "2026-03-09"
    assert venta(admin, guia="C1", fecha=cerrado).status_code == 200
    assert admin.post(f"/api/caja/{cerrado}/cerrar", json={"conteo": {"otros": 12000}, "entrega": 0}).status_code == 200
    permisos(movimientos=False)
    for fecha in (cerrado, manana):
        r = cajero.post(f"/api/caja/{fecha}/base", json={"base": 1000})
        assert r.status_code == 403, fecha
        assert r.json()["mensaje"] == SIN_PERMISO
    for fecha in (hoy, DIA):                       # hoy y un día anterior que sigue abierto, sí
        r = cajero.post(f"/api/caja/{fecha}/base", json={"base": 1000})
        assert r.status_code == 200 and r.json()["base_guardada"] == 1000, fecha


def test_reabrir_con_motivo_por_la_api(admin, cajero, venta, sql):
    assert venta(admin, guia="R1", valor=30000).status_code == 200
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 30000}, "entrega": 10000}).status_code == 200
    assert cajero.post(f"/api/caja/{DIA}/reabrir", json={"motivo": "x"}).status_code == 403
    r = admin.post(f"/api/caja/{DIA}/reabrir", json={"motivo": "Faltó registrar un gasto"})
    assert r.status_code == 200 and r.json()["cerrado"] is False
    assert r.json()["reapertura"]["motivo"] == "Faltó registrar un gasto"
    assert r.json()["reapertura"]["por"] == "Administradora"
    detalle = sql("SELECT detalle FROM bitacora WHERE accion = 'reabrir_caja' ORDER BY id DESC LIMIT 1")[0]["detalle"]
    assert detalle.startswith(DIA) and "Faltó registrar un gasto" in detalle and "contado $ 30.000" in detalle
    assert admin.post(f"/api/caja/{DIA}/reabrir").status_code == 200          # sin cuerpo (ya abierta): nada


def test_cerrar_hace_la_copia_de_seguridad(admin, venta, monkeypatch):
    from app.services import respaldo
    llamadas = []
    monkeypatch.setattr(respaldo, "copia_tras_cierre", lambda s: llamadas.append(s))
    assert venta(admin, guia="K1").status_code == 200
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 12000}, "entrega": 0}).status_code == 200
    assert len(llamadas) == 1


def test_si_la_copia_falla_la_caja_queda_cerrada(admin, venta, monkeypatch):
    from app.services import respaldo

    def falla(_):
        raise OSError("disco lleno")
    monkeypatch.setattr(respaldo, "copia_tras_cierre", falla)
    assert venta(admin, guia="K2").status_code == 200
    r = admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 12000}, "entrega": 0})
    assert r.status_code == 200 and r.json()["cerrado"] is True
    assert admin.get(f"/api/caja/{DIA}").json()["cerrado"] is True


# ---------------------------------------------------------------------------------------------------------------------
# La hoja impresa (IM2, IM4, SER-04)
# ---------------------------------------------------------------------------------------------------------------------
def _firmas(html: str) -> str:
    return html[html.index('class="doc-firmas'):html.index('class="doc-pie')]


def _seccion(html: str, titulo: str) -> str:
    """Desde el título `titulo` de la hoja hasta el final de su tabla."""
    i = html.index(titulo)
    return html[i:html.index("</table>", i)]


def _texto(html: str) -> str:
    """El texto, sin etiquetas y con un espacio entre celdas: «Efectivo $ 30.000 $ 15.000»."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ").replace("\xa0", " ")).strip()


def test_la_hoja_la_firma_quien_cerro(admin, cajero, venta):
    assert venta(cajero, guia="F1", valor=20000).status_code == 200
    assert cajero.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 20000}, "entrega": 0}).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    firmas = _firmas(h)
    assert "Elaboró" in firmas and "Cajero" in firmas and "Administradora" not in firmas
    assert "Vendido" in h and "Recibido" in h and "Efectivo contado" in h


def test_la_hoja_de_un_dia_reabierto_no_muestra_el_cuadre_viejo(admin, venta):
    assert venta(admin, guia="P1", valor=30000).status_code == 200
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 30000}, "entrega": 10000}).status_code == 200
    assert "Efectivo contado" in admin.get(f"/imprimir/caja/{DIA}").text
    assert admin.post(f"/api/caja/{DIA}/reabrir", json={"motivo": "Corrección"}).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    cuadre = _seccion(h, "Cuadre de efectivo")
    assert "Queda en caja" not in h and "Entrega de cierre" not in cuadre
    # el contado del cierre anterior no sale: el renglón queda en blanco, para llenarlo a mano
    assert '<tr class="a-mano"><td>Efectivo contado</td><td class="cifra"></td></tr>' in cuadre
    assert "todavía no se ha cerrado" in h


def test_la_hoja_dice_si_el_dia_cambio_despues_del_cierre(admin, venta, cuentas):
    assert venta(admin, guia="M1", valor=30000).status_code == 200
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 30000}, "entrega": 0}).status_code == 200
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 5000,
                                             "cuenta_id": cuentas["efectivo"], "descripcion": "Tintos"})
    assert r.status_code == 200, r.text
    h = admin.get(f"/imprimir/caja/{DIA}").text
    assert "Este día se modificó después del cierre" in h


def test_la_hoja_no_llama_por_cobrar_lo_que_ya_se_pago(admin, venta, cuentas):
    """REN-07 (revisión): en «Ventas por forma de pago» la fila es «A crédito», lo vendido a crédito; lo que sigue
    sin pagar va aparte y solo si queda algo. Decía «A crédito · por cobrar» aunque los créditos ya se hubieran pagado."""
    a = venta(admin, guia="CR1", valor=20000, es_credito=True, cuenta_id=None, tercero_nombre="Cliente Uno")
    b = venta(admin, guia="CR2", valor=15000, es_credito=True, cuenta_id=None, tercero_nombre="Cliente Dos")
    assert a.status_code == 200 and b.status_code == 200, a.text + b.text

    def cobrar(credito) -> int:
        return admin.post("/api/cartera/cobrar", json={"credito_ids": [credito.json()["id"]], "fecha": DIA,
                                                       "cuenta_id": cuentas["efectivo"]}).status_code

    assert cobrar(a) == 200
    formas = _texto(_seccion(admin.get(f"/imprimir/caja/{DIA}").text, "Ventas por forma de pago"))
    assert "por cobrar" not in formas
    assert "A crédito · sin pagar $ 15.000 2 $ 35.000" in formas
    assert cobrar(b) == 200
    formas = _texto(_seccion(admin.get(f"/imprimir/caja/{DIA}").text, "Ventas por forma de pago"))
    assert "A crédito 2 $ 35.000" in formas and "por cobrar" not in formas and "sin pagar" not in formas


def test_nombres_cortos_de_las_cuentas():
    """Revisión (diseño, CUENTA_CORTA de documento.html): en las columnas angostas de la hoja la cuenta va sin lo que
    lleva entre paréntesis al final, salvo que así se confunda con otra."""
    from app.web import caja as caja_web
    assert caja_web.nombres_cortos(["Efectivo (caja)", "Nequi 1", "Banco Caja Social"]) == {
        "Efectivo (caja)": "Efectivo", "Nequi 1": "Nequi 1", "Banco Caja Social": "Banco Caja Social"}
    assert caja_web.nombres_cortos(["Nequi (Local)", "Nequi (Oficina)", "Efectivo (caja)", "Efectivo"]) == {
        "Nequi (Local)": "Nequi (Local)", "Nequi (Oficina)": "Nequi (Oficina)", "Efectivo (caja)": "Efectivo (caja)",
        "Efectivo": "Efectivo"}


def test_en_la_lista_de_la_hoja_nada_se_monta_sobre_el_valor(admin, venta, cuentas):
    """Revisión: «Efectivo (caja)», la cuenta de siempre, no cabía en la columna «Pago» de la lista de ventas (50 px)
    y se montaba sobre el valor; el total de la lista se salía de su columna. Como en el diseño: la forma de pago va
    corta en las columnas angostas («Efectivo»; el crédito, «Crédito», y si se pagó lo dice el detalle) y los totales
    ocupan «Pago» y «Valor». Las tablas anchas (por forma de pago, resumen por cuenta) llevan el nombre completo."""
    assert venta(admin, guia="E1", valor=30000).status_code == 200
    c = venta(admin, guia="E2", valor=9000, es_credito=True, cuenta_id=None, tercero_nombre="Cliente Uno")
    assert c.status_code == 200
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [c.json()["id"]], "fecha": DIA,
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    assert admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 5000, "cuenta_id": cuentas["efectivo"],
                                                "descripcion": "Tintos"}).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    ventas = _seccion(h, "Ventas del día")
    assert '<td class="p">Efectivo</td>' in ventas and "Efectivo (caja)" not in ventas
    assert '<td class="p">Crédito</td>' in ventas and "Cliente Uno · pagado" in ventas
    assert '<td class="v" colspan="2">39.000</td>' in ventas
    pagos = _seccion(h, "Pagos de créditos <span>")
    assert '<td class="p">Efectivo</td>' in pagos and '<td class="v" colspan="2">9.000</td>' in pagos
    assert "Efectivo (caja)" not in _seccion(h, "Gastos y entregas")
    assert "Efectivo (caja)" in _seccion(h, "Ventas por forma de pago") and "Efectivo (caja)" in _seccion(h, "Resumen por cuenta")


def test_la_hoja_de_un_dia_sin_cerrar_se_cuadra_y_se_firma_a_mano(admin, venta):
    """ui.md §2.3, conservar (revisión): sin cierre en el programa, el cuadre trae los renglones en blanco para llenar
    a mano (efectivo contado, diferencia y entregado) y la hoja lleva las tres firmas. No traía ni lo uno ni lo otro."""
    assert venta(admin, guia="A1", valor=30000).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    cuadre = _seccion(h, "Cuadre de efectivo")
    for renglon in ("Efectivo contado", "Diferencia", "Entregado"):
        assert f'<tr class="a-mano"><td>{renglon}</td><td class="cifra"></td></tr>' in cuadre, renglon
    assert "Elaboró Nombre y firma Recibe el efectivo Nombre y firma Revisó Nombre y fecha" in _texto(_firmas(h))
    # cerrada, el cuadre lleva las cifras del cierre y no quedan renglones en blanco
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 30000}, "entrega": 0}).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    assert 'class="a-mano"' not in h
    assert "Elaboró Administradora · cerró la caja Recibe el efectivo Nombre y firma" in _texto(_firmas(h))


def test_las_firmas_no_quedan_solas_y_la_ultima_hoja_dice_el_dia(admin, venta):
    """Revisión: en papel (carta), la hoja de un día corto que no cabía en una hoja dejaba la segunda con solo las
    firmas y el pie, y el pie no decía de qué día era. Las firmas pasan con lo último que se firma (break-before:
    avoid; el PDF de Edge lo cumple: la segunda hoja trae el último renglón con su encabezado) y el pie dice el día."""
    from app.config import APP_DIR

    assert venta(admin, guia="P1", valor=30000).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    assert "Caja del día sin cerrar · 10 mar 2026" in _texto(h[h.index('class="doc-pie'):h.index("</footer>")])
    assert admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"otros": 30000}, "entrega": 0}).status_code == 200
    h = admin.get(f"/imprimir/caja/{DIA}").text
    assert "Cierre de caja · 10 mar 2026" in _texto(h[h.index('class="doc-pie'):h.index("</footer>")])
    assert "<h1>Cierre de caja</h1>" in h and "<title>Cierre de caja del 10/03/2026 · " in h
    css = (APP_DIR / "static" / "css" / "paginas" / "caja.css").read_text(encoding="utf-8")
    assert ".doc-hoja .doc-firmas { break-before: avoid; page-break-before: avoid; }" in css


def test_en_creditos_del_dia_el_cliente_se_lee_completo(admin, venta):
    """Diseño (NOTAS, debilidades): en la lista impresa el detalle se corta con «…», pero «el nombre completo de cada
    cliente está en Créditos del día». Ahí también se cortaba («Cliente Prueba Uno · paga…»): ahora baja de renglón."""
    nombre = "Comercializadora de Repuestos del Sur Limitada"
    r = venta(admin, guia="CL1", valor=20000, es_credito=True, cuenta_id=None, tercero_nombre=nombre)
    assert r.status_code == 200, r.text
    creditos = _seccion(admin.get(f"/imprimir/caja/{DIA}").text, "Créditos del día")
    assert f'<td class="doc-concepto">{nombre}</td>' in creditos and 'class="corta"' not in creditos


def test_la_hoja_trae_los_anulados_tachados_y_el_resumen_por_cuenta(admin, venta, cuentas):
    """ui.md §2.3, conservar (revisión): los anulados salen tachados, sin número y sin sumar (antes no salían: solo
    «N registros anulados no salen en esta hoja»), y el resumen por cuenta dice lo que entró y salió de cada cuenta
    que tuvo movimiento ese día (no estaba)."""
    nombres = {c["id"]: c["nombre"] for c in admin.get("/api/catalogos").json()["cuentas"]}
    assert venta(admin, guia="V1", valor=30000).status_code == 200
    mala = venta(admin, guia="V2", valor=45000)
    assert mala.status_code == 200
    r = admin.post(f"/api/movimientos/{mala.json()['id']}/anular", json={"motivo": "Se registró dos veces"})
    assert r.status_code == 200, r.text
    assert venta(admin, guia="N1", valor=8000, cuenta_id=cuentas["nequi1"]).status_code == 200
    for cuerpo in ({"tipo": "egreso", "valor": 5000, "cuenta_id": cuentas["efectivo"], "descripcion": "Tintos"},
                   {"tipo": "transferencia", "valor": 10000, "cuenta_id": cuentas["efectivo"],
                    "cuenta_destino_id": cuentas["banco"]}):
        r = admin.post("/api/movimientos", json={"fecha": DIA, **cuerpo})
        assert r.status_code == 200, r.text
    h = admin.get(f"/imprimir/caja/{DIA}").text
    assert "no salen en esta hoja" not in h
    anulados = _seccion(h, "Registros anulados")
    assert "<s>Guía V2</s>" in anulados and "<s>45.000</s>" in anulados and "Se registró dos veces" in anulados
    ventas = _texto(_seccion(h, "Ventas del día"))
    assert "V2" not in ventas and "Total vendido · 2 registros 38.000" in ventas
    resumen = _texto(_seccion(h, "Resumen por cuenta"))
    assert f"{nombres[cuentas['efectivo']]} $ 30.000 $ 15.000" in resumen
    assert f"{nombres[cuentas['nequi1']]} $ 8.000 $ 0" in resumen
    assert f"{nombres[cuentas['banco']]} $ 10.000 $ 0" in resumen
    assert nombres[cuentas["nequi2"]] not in resumen               # sin movimiento, no sale
