"""Inicio: el tablero (app/services/tablero.py y GET /api/tablero).

El servicio se prueba con una fecha fija (HOY = martes 10 de marzo de 2026); la API, con la fecha de hoy del computador.
Las claves de siempre (dia.totales, dia.n_movimientos, mes, serie, cartera, saldos, dias_sin_cerrar, permisos,
reducido) las fijan tambien test_api, test_permisos, test_pendientes y test_cuentas_saldos.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import pytest

from app.config import APP_DIR
from app.services import caja as caja_srv
from app.services import informes, tablero

JS = APP_DIR / "static" / "js" / "inicio.js"
HOY = "2026-03-10"                     # martes
AYER = "2026-03-09"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}
PERMISOS_COMPLETOS = {"informes": True, "bancos": True, "movimientos": True, "cartera": True}


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def base(conn):
    for u in (ADMIN, CAJERO):
        conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (?, ?, ?, 'x', ?)",
                     (u["id"], u["usuario"], u["nombre"], u["rol"]))
    conn.commit()
    return conn


def _id(conn, tabla: str, clave: str) -> int:
    return conn.execute(f"SELECT id FROM {tabla} WHERE clave = ?", (clave,)).fetchone()[0]


def _cliente(conn, nombre: str) -> int:
    fila = conn.execute("SELECT id FROM terceros WHERE nombre = ?", (nombre,)).fetchone()
    if fila:
        return fila[0]
    return conn.execute("INSERT INTO terceros(nombre, nombre_norm) VALUES (?, ?)", (nombre, nombre.upper())).lastrowid


def mov(conn, fecha: str = HOY, valor: int = 10000, tipo: str = "ingreso", *, categoria: str | None = None,
        credito: bool = False, cliente: str | None = None, guia: str | None = None, anulado: int = 0,
        cuenta: str = "efectivo", importado: bool = False, cobrado_en: str | None = None,
        creado_en: str | None = None) -> int:
    cat = categoria or ("otros_gastos" if tipo == "egreso" else "envios")
    importacion = None
    if importado:
        importacion = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) "
                                   "VALUES ('libro.xlsx', 'x', 'caja_diaria')").lastrowid
    mid = conn.execute(
        """INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, es_credito, guia, tercero_id, origen,
                                   importacion_id, anulado, cobrado_en, creado_en, creado_por)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
        (fecha, tipo, None if credito else _id(conn, "cuentas", cuenta), _id(conn, "categorias", cat), valor,
         1 if credito else 0, guia, _cliente(conn, cliente) if cliente else None,
         "importacion" if importado else "manual", importacion, anulado, cobrado_en,
         creado_en or f"{fecha} 09:00:00")).lastrowid
    conn.commit()
    return mid


def cierre(conn, fecha: str, *, queda: int | None = 50000, cerrado: int = 1, contado: int | None = None,
           esperado: int | None = None, entrega: int = 0, base: int = 0, cerrado_en: str | None = None,
           cerrado_por: int | None = 1, importado: bool = False) -> None:
    contado = queda + entrega if contado is None and queda is not None else contado
    esperado = contado if esperado is None else esperado
    importacion = None
    if importado:
        importacion = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) "
                                   "VALUES ('libro.xlsx', 'x', 'caja_diaria')").lastrowid
    conn.execute(
        """INSERT INTO cierres(fecha, base_inicial, efectivo_contado, efectivo_esperado, diferencia, entrega_cierre,
                               queda_en_caja, cerrado, cerrado_por, cerrado_en, importacion_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (fecha, base, contado, esperado, None if contado is None else contado - esperado, entrega, queda, cerrado,
         cerrado_por, cerrado_en or f"{fecha} 18:00:00", importacion))
    conn.commit()


def calcular(conn, usuario=None, hoy=HOY, permisos=None, momento=None) -> dict:
    return tablero.calcular(conn, usuario or ADMIN, hoy=hoy, permisos=permisos, momento=momento)


# ---------------------------------------------------------------------------------------------------------------------
# Claves
# ---------------------------------------------------------------------------------------------------------------------
CLAVES = {"hoy", "ahora", "dia", "mes", "serie", "cartera", "saldos", "dias_sin_cerrar", "ultimo_movimiento",
          "total_movimientos", "permisos", "reducido", "pendientes", "puesta_en_marcha", "errores"}
CLAVES_DIA = {"fecha", "estado", "cerrado", "totales", "efectivo_esperado", "n_movimientos", "base", "base_guardada",
              "base_sugerida_de", "vendido", "contado", "credito", "pagos_creditos", "gastos", "entregas", "n_ventas",
              "n_creditos", "n_pagos", "n_gastos", "n_entregas", "n_guias", "n_sin_guia", "cuentas_contado",
              "ultimo_registro", "cierre", "mes_cerrado", "hora_cierre_habitual", "sugerir_cierre"}


def test_claves_de_siempre_y_las_nuevas(base):
    t = calcular(base)
    assert set(t) == CLAVES
    assert set(t["dia"]) == CLAVES_DIA
    assert t["hoy"] == HOY and t["ahora"][:10] == date.today().isoformat()
    assert t["permisos"] == PERMISOS_COMPLETOS and t["reducido"] is False
    assert t["pendientes"] == {"total": t["pendientes"]["total"], "items": t["pendientes"]["items"]}
    assert t["puesta_en_marcha"]["total"] == 7 and t["errores"] == []


def test_api_mismas_claves_para_todos(admin, cajero, permisos):
    completo = admin.get("/api/tablero").json()
    assert set(completo) == CLAVES and set(completo["dia"]) == CLAVES_DIA
    assert completo["puesta_en_marcha"]["total"] == 7
    t = cajero.get("/api/tablero").json()
    assert set(t) == CLAVES and t["puesta_en_marcha"] is None          # la puesta en marcha es de la administradora
    permisos(informes=False, bancos=False, movimientos=False, cartera=False)
    t = cajero.get("/api/tablero").json()
    assert set(t) == CLAVES and set(t["dia"]) == CLAVES_DIA
    assert (t["mes"], t["serie"], t["cartera"], t["saldos"]) == (None, [], None, [])


# ---------------------------------------------------------------------------------------------------------------------
# El día
# ---------------------------------------------------------------------------------------------------------------------
def test_caja_sin_abrir_con_la_base_del_ultimo_cierre(base):
    d = calcular(base)["dia"]
    assert d["estado"] == "sin_abrir" and d["cerrado"] is False and d["base"] == 0 and d["base_sugerida_de"] is None
    assert d["vendido"] == 0 and d["n_movimientos"] == 0 and d["ultimo_registro"] is None and d["cierre"] is None
    cierre(base, "2026-03-07", queda=50000)
    cierre(base, AYER, queda=None, importado=True)          # importado y sin «quedó»: no sirve de base
    d = calcular(base)["dia"]
    assert d["estado"] == "sin_abrir" and d["base"] == 50000 and d["base_guardada"] is False
    assert d["base_sugerida_de"] == {"fecha": "2026-03-07", "valor": 50000, "queda": 50000, "dias_sin_cerrar": 0}
    assert d["efectivo_esperado"] == 50000


def test_base_sugerida_con_dias_sin_cerrar_es_la_de_la_caja(base):
    """Revisión: después del último cierre quedaron días sin cerrar. La caja propone lo que quedó MÁS lo que entró y
    salió de la caja esos días; Inicio decía «base sugerida $ 50.000» con «Efectivo esperado $ 76.000» al lado."""
    cierre(base, "2026-03-07", queda=50000)
    mov(base, "2026-03-08", 30000)                                  # sin cerrar: ese efectivo sigue en la caja
    mov(base, "2026-03-08", 9000, credito=True, cliente="Ana")      # a crédito: no es efectivo
    mov(base, "2026-03-09", 4000, tipo="egreso")
    d = calcular(base)["dia"]
    r = caja_srv.resumen_dia(base, HOY)
    assert d["estado"] == "sin_abrir" and d["base"] == r["base_sugerida"] == 76000 == d["efectivo_esperado"]
    assert d["base_sugerida_de"] == {"fecha": "2026-03-07", "valor": 76000, "queda": 50000, "dias_sin_cerrar": 2}
    js = JS.read_text(encoding="utf-8")                             # la nota de la cabeza de «Hoy» lo dice
    assert "dias_sin_cerrar" in js[js.index("get estadoCaja()"):js.index("get botones()")]


def test_caja_abierta_con_la_base_guardada_o_con_registros(base):
    base.execute("INSERT INTO cierres(fecha, base_inicial) VALUES (?, 80000)", (HOY,))
    base.commit()
    d = calcular(base)["dia"]
    assert d["estado"] == "abierta" and d["base"] == 80000 and d["base_guardada"] is True
    base.execute("DELETE FROM cierres")
    base.commit()
    mov(base, valor=12000, guia="G1", creado_en=f"{HOY} 08:15:00")
    mov(base, valor=3000, creado_en=f"{HOY} 11:40:00")
    mov(base, valor=9999, anulado=1, creado_en=f"{HOY} 12:00:00")      # anulado: no cuenta ni es el último
    d = calcular(base)["dia"]
    assert d["estado"] == "abierta" and d["base_guardada"] is False
    assert d["n_movimientos"] == 2 and d["ultimo_registro"] == f"{HOY} 11:40:00"
    assert d["n_guias"] == 1 and d["n_sin_guia"] == 1


def test_caja_cerrada_trae_lo_que_quedo(base):
    mov(base, valor=60000)
    cierre(base, HOY, contado=58000, esperado=60000, entrega=8000, queda=50000, cerrado_en=f"{HOY} 18:05:00")
    d = calcular(base)["dia"]
    assert d["estado"] == "cerrada" and d["cerrado"] is True
    assert d["cierre"] == {"contado": 58000, "esperado": 60000, "diferencia": -2000, "entrega": 8000,
                           "queda_en_caja": 50000, "cerrado_por": "Administradora",
                           "cerrado_en": f"{HOY} 18:05:00"}
    # reabierta: vuelve a estar abierta y sin cuadre
    base.execute("UPDATE cierres SET cerrado = 0 WHERE fecha = ?", (HOY,))
    base.commit()
    d = calcular(base)["dia"]
    assert d["estado"] == "abierta" and d["cierre"] is None


def test_vendido_es_contado_mas_credito(base):
    mov(base, valor=12000, guia="A1")
    mov(base, valor=7000, guia="A2", cuenta="nequi1")
    mov(base, valor=8000, guia="C1", credito=True, cliente="Cliente Uno")
    mov(base, valor=5000, categoria="recaudo", guia="VIEJA")             # pago de un crédito: no es venta ni guía
    mov(base, valor=4000, tipo="egreso")
    mov(base, valor=3000, tipo="egreso", categoria="propietaria")          # entrega: no es gasto
    d = calcular(base)["dia"]
    assert (d["vendido"], d["contado"], d["credito"]) == (27000, 19000, 8000)
    assert (d["pagos_creditos"], d["gastos"], d["entregas"]) == (5000, 4000, 3000)
    assert (d["n_ventas"], d["n_creditos"], d["n_pagos"], d["n_gastos"], d["n_entregas"]) == (2, 1, 1, 1, 1)
    assert d["n_guias"] == 3 and d["n_sin_guia"] == 0
    assert d["cuentas_contado"] == ["Efectivo (caja)", "Nequi 1"]           # de la que más recibió a la que menos
    # efectivo esperado: base 0 + lo que entró y salió de la caja (Nequi no)
    assert d["efectivo_esperado"] == 12000 + 5000 - 4000 - 3000
    assert d["totales"]["ventas"] == 19000 and d["totales"]["creditos"] == 8000     # los de siempre


def test_hora_habitual_de_cierre_y_sugerencia(base):
    for i, hora in enumerate(["18:00", "18:10", "18:20", "18:05", "17:55"]):
        cierre(base, f"2026-03-0{i + 2}", cerrado_en=f"2026-03-0{i + 2} {hora}:00")
    cierre(base, "2026-03-01", cerrado_en="2026-03-01 07:00:00", importado=True)   # importado: no cuenta
    mov(base)
    d = calcular(base, momento=datetime(2026, 3, 10, 15, 0))["dia"]
    assert d["hora_cierre_habitual"] == "18:05" and d["sugerir_cierre"] is False
    d = calcular(base, momento=datetime(2026, 3, 10, 17, 40))["dia"]
    assert d["sugerir_cierre"] is True
    # sin historia suficiente no se sugiere nada
    base.execute("DELETE FROM cierres WHERE fecha > '2026-03-03'")
    base.commit()
    d = calcular(base, momento=datetime(2026, 3, 10, 19, 0))["dia"]
    assert d["hora_cierre_habitual"] is None and d["sugerir_cierre"] is False


def test_api_dia_con_base_cierre_y_entrega(admin, cuentas, sql):
    hoy = date.today().isoformat()
    assert admin.post(f"/api/caja/{hoy}/base", json={"base": 50000}).status_code == 200
    t = admin.get("/api/tablero").json()
    assert t["dia"]["estado"] == "abierta" and t["dia"]["base"] == 50000 and t["dia"]["base_guardada"] is True
    r = admin.post("/api/movimientos", json={"fecha": hoy, "tipo": "ingreso", "valor": 30000,
                                             "cuenta_id": cuentas["efectivo"], "guia": "H1"})
    assert r.status_code == 200, r.text
    r = admin.post(f"/api/caja/{hoy}/cerrar", json={"conteo": {"otros": 79000}, "entrega": 29000})
    assert r.status_code == 200, r.text
    d = admin.get("/api/tablero").json()["dia"]
    assert d["estado"] == "cerrada" and d["vendido"] == 30000
    assert d["cierre"]["queda_en_caja"] == 50000 and d["cierre"]["diferencia"] == -1000
    assert d["cierre"]["entrega"] == 29000 and d["cierre"]["cerrado_por"] == "Administradora"
    assert d["entregas"] == 29000                       # la entrega del cierre es entrega, no gasto
    assert d["gastos"] == 0


# ---------------------------------------------------------------------------------------------------------------------
# El mes
# ---------------------------------------------------------------------------------------------------------------------
def test_mes_frente_a_los_mismos_dias_del_mes_anterior(base):
    mov(base, "2026-03-02", 10000)
    mov(base, "2026-03-10", 2000, credito=True, cliente="Ana")
    mov(base, "2026-03-11", 99000)                         # después de hoy: no cuenta
    mov(base, "2026-03-05", 1000, categoria="recaudo")
    mov(base, "2026-03-06", 3000, tipo="egreso")
    mov(base, "2026-03-06", 500, tipo="egreso", categoria="propietaria")
    mov(base, "2026-02-04", 8000)
    mov(base, "2026-02-09", 2000, tipo="egreso")
    mov(base, "2026-02-20", 70000)                         # después del 10 de febrero: no entra en la comparación
    m = calcular(base)["mes"]
    assert (m["anio"], m["mes"], m["nombre_mes"], m["nombre_mes_anterior"]) == (2026, 3, "marzo", "febrero")
    assert (m["desde"], m["hasta"]) == ("2026-03-01", HOY)
    assert (m["anterior_desde"], m["anterior_hasta"]) == ("2026-02-01", "2026-02-10")
    assert m["totales"]["ventas"] == 10000 and m["totales"]["ingresos"] == 11000
    assert m["totales"]["neto"] == 8000 and m["totales"]["flujo"] == 7500 and m["totales"]["creditos"] == 2000
    assert m["mes_anterior"]["ventas"] == 8000 and m["mes_anterior"]["gastos"] == 2000
    filas = {f["clave"]: f for f in m["comparativo"]}
    assert [f["clave"] for f in m["comparativo"]] == ["ventas", "recaudos", "ingresos", "gastos", "neto", "retiros",
                                                      "flujo", "creditos"]
    assert [f["operador"] for f in m["comparativo"]] == ["", "+", "=", "−", "=", "−", "=", ""]
    assert filas["ventas"]["actual"] == 10000 and filas["ventas"]["anterior"] == 8000
    assert filas["ventas"]["variacion"] == 25.0
    assert filas["recaudos"]["variacion"] is None          # el mes anterior fue 0: no hay variación que decir
    assert filas["gastos"]["variacion"] == 50.0
    assert filas["ingresos"]["tipo"] == "subtotal" and filas["flujo"]["tipo"] == "total"
    assert filas["creditos"]["tipo"] == "aparte" and m["credito_sin_pagar"] == 2000
    assert filas["recaudos"]["concepto"] == "Pagos de créditos"


def test_mes_anterior_mas_corto(base):
    mov(base, "2026-02-28", 5000)
    m = calcular(base, hoy="2026-03-31")["mes"]
    assert (m["anterior_desde"], m["anterior_hasta"]) == ("2026-02-01", "2026-02-28")
    assert m["mes_anterior"]["ventas"] == 5000
    m = calcular(base, hoy="2026-01-15")["mes"]
    assert (m["anterior_desde"], m["anterior_hasta"], m["nombre_mes_anterior"]) == ("2025-12-01", "2025-12-15",
                                                                                     "diciembre")


def test_gastos_del_mes_por_categoria_con_su_id(base):
    mov(base, "2026-03-02", 9000, tipo="egreso", categoria="otros_gastos")
    mov(base, "2026-03-03", 1000, tipo="egreso", categoria="otros_gastos")
    mov(base, "2026-03-03", 7000, tipo="egreso", categoria="propietaria")      # entrega: no es gasto
    m = calcular(base)["mes"]
    otros = _id(base, "categorias", "otros_gastos")
    assert m["categorias_egreso"] == [{"categoria_id": otros, "categoria": m["categorias_egreso"][0]["categoria"],
                                       "valor": 10000, "n": 2}]
    assert m["categorias_resto"] == {"n": 0, "valor": 0}


def test_entregas_del_cierre_con_la_regla_de_la_caja_y_de_informes(base):
    """Revisión: un egreso registrado al cerrar la caja (origen «cierre») es entrega a la propietaria aunque su
    categoría sea otra (datos de antes). La caja y los informes lo cuentan así; Inicio lo sumaba como gasto del
    negocio en el mes, en la gráfica, en «Gastos del mes» y en la cuenta de gastos del día."""
    mov(base, "2026-03-05", 20000)
    mov(base, "2026-03-06", 3000, tipo="egreso")
    for fecha in ("2026-03-05", HOY):
        mid = mov(base, fecha, 8000, tipo="egreso")
        base.execute("UPDATE movimientos SET origen = 'cierre' WHERE id = ?", (mid,))
    base.commit()
    t = calcular(base)
    m = t["mes"]
    assert (m["totales"]["gastos"], m["totales"]["retiros"]) == (3000, 16000)
    assert [c["valor"] for c in m["categorias_egreso"]] == [3000]
    # La serie (del 9 de febrero a hoy) da por día lo mismo que el informe del mes (los días sin movimientos, en cero)
    por_dia = {d["fecha"]: d for mes in (2, 3) for d in informes.mensual(base, 2026, mes)["dias"]}
    for d in t["serie"]:
        regla = por_dia.get(d["fecha"], {})
        for clave in ("ventas", "recaudos", "creditos", "gastos", "retiros", "ingresos", "neto", "flujo"):
            assert d[clave] == regla.get(clave, 0), (d["fecha"], clave)
    d = t["dia"]
    assert (d["gastos"], d["entregas"], d["n_gastos"], d["n_entregas"]) == (0, 8000, 0, 1)


def test_serie_de_30_dias_con_lo_vendido(base):
    mov(base, HOY, 10000)
    mov(base, HOY, 5000, credito=True, cliente="Ana")
    mov(base, "2026-02-09", 7000)                          # hace 29 días: entra
    mov(base, "2026-02-08", 7000)                          # hace 30: no
    serie = calcular(base)["serie"]
    assert len(serie) == 30 and serie[0]["fecha"] == "2026-02-09" and serie[-1]["fecha"] == HOY
    assert serie[-1]["vendido"] == 15000 and serie[-1]["ventas"] == 10000 and serie[-1]["n"] == 2
    assert serie[0]["vendido"] == 7000 and serie[1]["n"] == 0
    for clave in ("ventas", "recaudos", "creditos", "gastos", "retiros", "ingresos", "neto", "flujo"):
        assert clave in serie[-1]


def test_movimientos_en_total_sin_anulados(base):
    mov(base, "2026-03-01")
    mov(base, "2026-03-02", anulado=1)
    t = calcular(base)
    assert t["total_movimientos"] == 1 and t["ultimo_movimiento"] == "2026-03-01"


# ---------------------------------------------------------------------------------------------------------------------
# Cartera y saldos
# ---------------------------------------------------------------------------------------------------------------------
def test_clientes_que_mas_deben_sin_el_grupo_sin_cliente(base):
    for _ in range(3):
        mov(base, "2026-03-01", 10000, credito=True, cliente="Ana", guia="A")
    mov(base, "2026-02-15", 50000, credito=True, cliente="Beto")
    mov(base, "2026-03-03", 12000, credito=True)
    mov(base, "2025-12-03", 8000, credito=True)
    mov(base, "2026-03-04", 99000, credito=True, cliente="Pagado", cobrado_en="2026-03-05")
    c = calcular(base)["cartera"]
    assert [x["nombre"] for x in c["clientes"]] == ["Beto", "Ana"]
    assert all(x["tercero_id"] for x in c["clientes"])
    ana = c["clientes"][1]
    assert (ana["pendientes"], ana["valor"], ana["desde"], ana["hasta"]) == (3, 30000, "2026-03-01", "2026-03-01")
    assert c["sin_cliente"] == {"n_creditos": 2, "valor": 20000, "desde": "2025-12-03"}
    assert (c["total"], c["n_creditos"], c["n_clientes"]) == (100000, 6, 2)


def test_cartera_sin_creditos_sin_cliente(base):
    mov(base, "2026-03-01", 10000, credito=True, cliente="Ana")
    c = calcular(base)["cartera"]
    assert c["sin_cliente"] is None and c["n_clientes"] == 1


def test_saldos_con_sin_partida_y_el_ultimo_cuadre(base):
    cierre(base, "2026-03-07", queda=40000)
    saldos = {c["clave"]: c for c in calcular(base)["saldos"]}
    assert list(saldos) == ["efectivo", "nequi1", "nequi2", "banco"]
    efectivo = saldos["efectivo"]
    assert efectivo["sin_partida"] is True and efectivo["es_caja"] is True and efectivo["inactiva"] is False
    assert efectivo["segun_ultimo_cuadre"]["fecha"] == "2026-03-07"
    assert efectivo["segun_ultimo_cuadre"]["valor"] == 40000
    assert saldos["nequi1"]["segun_ultimo_cuadre"] is None and saldos["nequi1"]["es_caja"] is False
    base.execute("UPDATE cuentas SET saldo_inicial = 40000, fecha_saldo_inicial = '2026-03-01' WHERE clave = 'efectivo'")
    base.commit()
    efectivo = {c["clave"]: c for c in calcular(base)["saldos"]}["efectivo"]
    assert efectivo["sin_partida"] is False and efectivo["saldo"] == 40000
    assert efectivo["segun_ultimo_cuadre"]["coincide"] is True


def test_cuenta_desactivada_con_saldo_sigue_en_los_saldos(base):
    """Revisión, repetición de REN-05: se desactiva Nequi 2 con dinero; su saldo no puede desaparecer de Inicio."""
    mov(base, "2026-03-02", 6000, cuenta="nequi2")
    base.execute("UPDATE cuentas SET activa = 0 WHERE clave = 'nequi2'")
    base.commit()
    saldos = {c["clave"]: c for c in calcular(base)["saldos"]}
    assert saldos["nequi2"]["inactiva"] is True and saldos["nequi2"]["saldo"] == 6000
    assert list(saldos)[-1] == "nequi2"                       # las activas primero


def test_api_saldos_iguales_a_los_de_cuentas(admin, cuentas):
    assert admin.post("/api/movimientos", json={"fecha": date.today().isoformat(), "tipo": "ingreso", "valor": 9000,
                                                "cuenta_id": cuentas["nequi1"]}).status_code == 200
    en_inicio = {c["id"]: c["saldo"] for c in admin.get("/api/tablero").json()["saldos"]}
    assert en_inicio == {c["id"]: c["saldo"] for c in admin.get("/api/cuentas/saldos").json()}
    assert en_inicio[cuentas["nequi1"]] == 9000


# ---------------------------------------------------------------------------------------------------------------------
# Lo que ve cada uno (F15) y los pendientes
# ---------------------------------------------------------------------------------------------------------------------
def test_cajero_sin_informes_solo_el_dia_y_sus_pendientes(base):
    mov(base, HOY, 12000)
    t = calcular(base, usuario=CAJERO, permisos={**PERMISOS_COMPLETOS, "informes": False})
    assert t["reducido"] is True and t["dia"]["vendido"] == 12000
    assert (t["mes"], t["serie"], t["cartera"], t["saldos"]) == (None, [], None, [])
    assert t["puesta_en_marcha"] is None and isinstance(t["pendientes"]["items"], list)
    t = calcular(base, usuario=CAJERO, permisos={**PERMISOS_COMPLETOS, "bancos": False, "cartera": False})
    assert t["mes"] is not None and t["serie"] and (t["cartera"], t["saldos"]) == (None, [])
    t = calcular(base, usuario=CAJERO, permisos=PERMISOS_COMPLETOS)
    assert t["mes"] and t["cartera"] and t["saldos"] and t["reducido"] is False and t["puesta_en_marcha"] is None


def test_pendientes_iguales_a_los_de_la_api(admin, cajero, permisos, sql):
    ayer = (date.today() - timedelta(days=1)).isoformat()
    sql("UPDATE config SET valor = ? WHERE clave = 'fecha_inicio_uso'", ((date.today() - timedelta(days=5)).isoformat(),))
    sql("INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor) "
        "VALUES (?, 'ingreso', 1, (SELECT id FROM categorias WHERE clave = 'envios'), 12000)", (ayer,))
    for cliente in (admin, cajero):
        t = cliente.get("/api/tablero").json()
        assert t["pendientes"] == cliente.get("/api/pendientes").json()
    assert any(i["clave"].startswith("caja_sin_cerrar") for i in admin.get("/api/tablero").json()["pendientes"]["items"])


def test_un_fallo_en_una_parte_no_tumba_el_tablero(base, monkeypatch, caplog):
    def roto(*a, **k):
        raise RuntimeError("se dañó")

    monkeypatch.setattr(tablero.pendientes_srv, "calcular", roto)
    monkeypatch.setattr(tablero.puesta_en_marcha, "calcular", roto)
    with caplog.at_level(logging.ERROR, logger="contabilidad.inicio"):
        t = calcular(base)
    assert t["pendientes"] == {"total": 0, "items": [], "error": True}
    assert t["puesta_en_marcha"] is None and t["dia"]["estado"] == "sin_abrir"
    assert t["errores"] == ["pendientes", "puesta_en_marcha"]
    assert "se dañó" in caplog.text


def test_el_mes_la_cartera_o_los_saldos_que_fallan_no_tumban_el_dia(base, admin, monkeypatch, caplog):
    """Revisión: solo los pendientes, la puesta en marcha y los días sin cerrar estaban protegidos. Si fallaba el mes,
    la gráfica, la cartera o los saldos (por ejemplo, un cambio en cuentas.saldos), Inicio entero decía «No se
    pudieron cargar las cifras» y /api/tablero daba 500: tampoco se veía el día ni el botón de la caja."""
    def roto(*a, **k):
        raise RuntimeError("se dañó")

    mov(base, HOY, 12000)
    monkeypatch.setattr(tablero.cuentas_srv, "saldos", roto)
    monkeypatch.setattr(tablero, "_cartera", roto)
    with caplog.at_level(logging.ERROR, logger="contabilidad.inicio"):
        t = calcular(base)
    assert t["dia"]["vendido"] == 12000 and t["mes"] is not None and len(t["serie"]) == 30
    assert (t["cartera"], t["saldos"], t["errores"]) == (None, [], ["cartera", "saldos"])
    assert "se dañó" in caplog.text
    monkeypatch.setattr(tablero, "_mes", roto)
    monkeypatch.setattr(tablero, "_serie", roto)
    r = admin.get("/api/tablero")
    assert r.status_code == 200 and r.json()["errores"] == ["mes", "serie", "cartera", "saldos"]
    assert r.json()["dia"]["estado"] == "sin_abrir" and (r.json()["mes"], r.json()["serie"]) == (None, [])


def test_base_en_uso_rapida(base):
    """Un tablero con algo de historia se arma rápido (lo pide la página al abrir y al volver a la ventana)."""
    import time

    dia = date(2025, 1, 1)
    filas = []
    envios = _id(base, "categorias", "envios")
    caja_id = _id(base, "cuentas", "efectivo")
    for i in range(6000):
        f = (dia + timedelta(days=i % 430)).isoformat()
        filas.append((f, "ingreso", caja_id, envios, 1000 + i, 0, None, f"{f} 09:00:00"))
    base.executemany("INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, es_credito, tercero_id, "
                     "creado_en) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", filas)
    base.commit()
    inicio = time.perf_counter()
    calcular(base, hoy="2026-03-10")
    assert time.perf_counter() - inicio < 1.5
