"""Informes, el servicio (app/services/informes.py): estado del mes, comparativo (F17), pagos por persona (F09),
consecutivo de comprobantes (F19) y revision antes de cerrar el mes (F14).

Los datos se arman con SQL (armar_marzo) para tener cifras exactas: marzo de 2026 con ventas de contado, creditos (uno
cobrado), gastos con y sin categoria propia, una entrega a la propietaria y otra de un cierre, un traslado, un anulado y
comprobantes con un salto, un repetido en otro dia y uno de dos renglones. Las pruebas de la API usan lo mismo.
"""
from __future__ import annotations

from datetime import date

import pytest

from app import db
from app.services import informes

NB = " "
MARZO_HOY = date(2026, 12, 7)          # un dia cualquiera despues de marzo: el mes ya termino


def armar_marzo(ejecutar) -> dict:
    """Marzo de 2026, algo de febrero de 2026 y de marzo de 2025. `ejecutar(sql, params)` devuelve filas (dicts)."""
    cat = {r["clave"]: r["id"] for r in ejecutar("SELECT id, clave FROM categorias", ())}
    cta = {r["clave"]: r["id"] for r in ejecutar("SELECT id, clave FROM cuentas", ())}

    def tercero(nombre, tipo):
        return ejecutar("INSERT INTO terceros(nombre, nombre_norm, tipo) VALUES (?, ?, ?) RETURNING id",
                        (nombre, nombre.lower(), tipo))[0]["id"]

    def mov(fecha, tipo, valor, cuenta="efectivo", categoria=None, **campos):
        datos = {"fecha": fecha, "tipo": tipo, "valor": valor, "cuenta_id": cta[cuenta] if cuenta else None,
                 "categoria_id": cat[categoria] if categoria else None, **campos}
        columnas = ", ".join(datos)
        marcas = ", ".join("?" * len(datos))
        return ejecutar(f"INSERT INTO movimientos({columnas}) VALUES ({marcas}) RETURNING id",
                        tuple(datos.values()))[0]["id"]

    d = {"cat": cat, "cta": cta}
    notaria = tercero("Notaría Segunda", "cliente")
    legal = tercero("Acme Service", "cliente")
    d["jorge"] = tercero("Jorge Albán", "empleado")
    d["papeleria_central"] = tercero("Papelería Central", "proveedor")
    # lunes 2 de marzo (caja cerrada)
    d["v1"] = mov("2026-03-02", "ingreso", 10000, categoria="envios", guia="G1")
    d["v2"] = mov("2026-03-02", "ingreso", 20000, "nequi1", "envios", guia="G2")
    d["c1"] = mov("2026-03-02", "ingreso", 15000, None, "envios", guia="G3", es_credito=1, tercero_id=notaria,
                  cobrado_en="2026-03-20")
    d["papeleria"] = mov("2026-03-02", "egreso", 4000, categoria="papeleria", comprobante="101",
                         tercero_id=d["papeleria_central"], descripcion="Resma de papel")
    d["entrega"] = mov("2026-03-02", "egreso", 5000, "nequi1", "propietaria", comprobante="102",
                       descripcion="Envío a la propietaria")
    # martes 3
    d["v3"] = mov("2026-03-03", "ingreso", 300000, categoria="envios", guia="G4")
    d["v4"] = mov("2026-03-03", "ingreso", 3000, categoria="otros_ingresos", comprobante="A-7", descripcion="Fotocopias")
    d["c2"] = mov("2026-03-03", "ingreso", 8000, None, "envios", guia="G5", es_credito=1, tercero_id=legal)
    d["nomina"] = mov("2026-03-03", "egreso", 150000, categoria="personal", comprobante="103", tercero_id=d["jorge"],
                      descripcion="Pago a Jorge Albán")
    d["cierre"] = mov("2026-03-03", "egreso", 7000, categoria="otros_gastos", comprobante="107", origen="cierre",
                      descripcion="Entrega de cierre")
    d["anulada"] = mov("2026-03-03", "ingreso", 99999, categoria="envios", guia="G6", comprobante="104", anulado=1)
    # viernes 20
    d["cobro"] = mov("2026-03-20", "ingreso", 15000, categoria="recaudo", tercero_id=notaria, origen="cobro")
    ejecutar("UPDATE movimientos SET pagado_con_id = ? WHERE id = ?", (d["cobro"], d["c1"]))
    d["sin_categoria"] = mov("2026-03-20", "egreso", 2000, comprobante="106", descripcion="Varios")
    d["bolsas"] = mov("2026-03-20", "egreso", 12000, categoria="otros_gastos", comprobante="106", descripcion="Bolsas")
    d["traslado"] = mov("2026-03-20", "transferencia", 10000, cuenta_destino_id=cta["banco"], descripcion="Consignación")
    # febrero de 2026 y marzo de 2025
    d["febrero"] = mov("2026-02-10", "ingreso", 40000, categoria="envios", guia="F1")
    d["taxi"] = mov("2026-02-10", "egreso", 10000, categoria="transporte", comprobante="107", descripcion="Taxi")
    d["anio_pasado"] = mov("2025-03-05", "ingreso", 25000, categoria="envios", guia="P1")
    ejecutar("INSERT INTO cierres(fecha, cerrado) VALUES ('2026-03-02', 1)", ())
    ejecutar("UPDATE cuentas SET saldo_inicial = 0, fecha_saldo_inicial = '2026-01-01' WHERE clave = 'nequi1'", ())
    return d


@pytest.fixture
def marzo(conn):
    datos = armar_marzo(lambda s, p: db.filas(conn, s, p))
    conn.commit()
    return datos


# ---------------------------------------------------------------------------------------------------------------------
# Estado del mes
# ---------------------------------------------------------------------------------------------------------------------
def test_totales_del_mes_y_la_entrega_de_un_cierre(conn, marzo):
    m = informes.mensual(conn, 2026, 3)
    t = m["totales"]
    assert (t["ventas"], t["recaudos"], t["creditos"]) == (333000, 15000, 23000)
    # la entrega del cierre (origen cierre) es entrega aunque su categoria sea otra: como en Movimientos y Pendientes
    assert (t["gastos"], t["retiros"]) == (168000, 12000)
    assert (t["ingresos"], t["neto"], t["flujo"]) == (348000, 180000, 168000)
    assert set(t) == {"ventas", "recaudos", "creditos", "gastos", "retiros", "ingresos", "neto", "flujo"}
    assert m["mes_anterior"]["ventas"] == 40000 and m["mes_anterior"]["neto"] == 30000


def test_comparacion_con_el_mes_anterior(conn, marzo):
    """El estado del mes se compara con el mes anterior; si el mes esta en curso, con los mismos dias del anterior (asi
    no parece una caida que no es). Si el anterior esta incompleto, se dice."""
    m = informes.mensual(conn, 2026, 3, hoy=MARZO_HOY)
    c = m["comparacion"]
    assert (c["anio"], c["mes"], c["desde"], c["hasta"], c["mismos_dias"]) == (2026, 2, "2026-02-01", "2026-02-28", False)
    assert (c["titulo"], c["rotulo"], c["texto"]) == ("Febrero de 2026", "Febrero", "frente a febrero de 2026")
    assert c["totales"] == m["mes_anterior"]
    assert c["incompleto"] is True and c["nota"] == "mes incompleto: con datos solo del 10"
    m = informes.mensual(conn, 2026, 3, hoy=date(2026, 3, 3))
    c = m["comparacion"]
    assert (c["desde"], c["hasta"], c["mismos_dias"]) == ("2026-02-01", "2026-02-03", True)
    assert c["titulo"] == "Febrero de 2026, del 1 al 3"
    assert c["texto"] == "del 1 al 3, frente a los mismos días de febrero"
    assert c["totales"]["ventas"] == 0 and c["incompleto"] is False
    # enero se compara con diciembre del año anterior: el rotulo lleva el año
    c = informes.mensual(conn, 2026, 1, hoy=MARZO_HOY)["comparacion"]
    assert (c["rotulo"], c["texto"], c["nota"]) == ("Diciembre de 2025", "frente a diciembre de 2025", "sin datos")


def test_dia_por_dia_con_acumulado_del_mes(conn, marzo):
    dias = informes.mensual(conn, 2026, 3)["dias"]
    assert [d["fecha"] for d in dias] == ["2026-03-02", "2026-03-03", "2026-03-20"]
    assert [d["flujo"] for d in dias] == [21000, 146000, 1000]
    assert [d["acumulado"] for d in dias] == [21000, 167000, 168000]
    assert [d["saldo"] for d in dias] == [21000, 167000, 168000]          # nombre anterior, se conserva
    assert [d["dia_semana"] for d in dias] == ["lunes", "martes", "viernes"]
    assert dias[0]["vendido"] == 45000 and dias[1]["vendido"] == 311000


def test_categorias_con_su_id_para_ir_a_movimientos(conn, marzo):
    m = informes.mensual(conn, 2026, 3)
    gastos = [(c["categoria"], c["valor"]) for c in m["categorias_egreso"]]
    assert gastos == [("Pagos a personal", 150000), ("Otros gastos", 12000), ("Papelería y suministros", 4000),
                      ("Sin categoría", 2000)]
    assert m["categorias_egreso"][0]["id"] == marzo["cat"]["personal"]
    assert m["categorias_egreso"][-1]["id"] is None
    ventas = [(c["categoria"], c["valor"], c["contado"], c["credito"]) for c in m["categorias_venta"]]
    assert ventas == [("Envíos y guías", 353000, 330000, 23000), ("Otros ingresos", 3000, 3000, 0)]
    assert sum(c["valor"] for c in m["categorias_venta"]) == m["vendido"] == 356000
    # la lista anterior (lo recibido por categoria, con los pagos de creditos) sigue igual. PE-41: la categoria se busca
    # por su clave y no por el nombre de fabrica, que cambia con la decision 6 del glosario: «Pagos de créditos» (PE-54,
    # seed.py y m0015). En una base que todavia trae el anterior se le pone como lo hace la migracion.
    recaudo = conn.execute("SELECT nombre FROM categorias WHERE clave = 'recaudo'").fetchone()[0]
    assert {c["categoria"]: c["valor"] for c in m["categorias_ingreso"]}[recaudo] == 15000
    conn.execute("UPDATE categorias SET nombre = 'Pagos de créditos' WHERE clave = 'recaudo'")
    m = informes.mensual(conn, 2026, 3)
    assert {c["categoria"]: c["valor"] for c in m["categorias_ingreso"]}["Pagos de créditos"] == 15000


def test_cifras_del_mes_guias_dias_y_cartera_al_cierre(conn, marzo):
    m = informes.mensual(conn, 2026, 3)
    assert (m["guias"], m["registros_venta"], m["dias_trabajados"]) == (5, 6, 2)
    assert m["cartera_al_cierre"] == {"fecha": "2026-03-31", "creditos": 1, "valor": 8000}
    assert m["creditos_sin_pagar"] == {"creditos": 1, "valor": 8000}       # de los vendidos en el mes
    assert m["cobertura"]["incompleto"] is True and m["cobertura"]["nota"] == "con datos del 2 al 20"


def test_mes_en_curso_la_cartera_es_la_de_hoy(conn, marzo):
    # Con el mes en curso, la cartera y lo vendido a crédito sin pagar van al día de hoy (el último día no ha llegado):
    # el 3 de marzo, el crédito de la notaría (cobrado el 20) seguía sin pagar
    m = informes.mensual(conn, 2026, 3, hoy=date(2026, 3, 3))
    assert m["cartera_al_cierre"] == {"fecha": "2026-03-03", "creditos": 2, "valor": 23000}
    assert m["creditos_sin_pagar"] == {"creditos": 2, "valor": 23000}
    # el último día del mes ya pasó: al 31
    assert informes.mensual(conn, 2026, 3, hoy=date(2026, 3, 31))["cartera_al_cierre"]["fecha"] == "2026-03-31"


def test_la_cartera_del_mes_deja_ver_lo_que_no_tiene_cliente():
    """Con los datos reales, dos tercios de la cartera son créditos sin cliente (importados sin nombre). La lista de la
    pantalla mostraba los ocho primeros con «Sin cliente» de último: se perdía y además contaba como un cliente más."""
    detalle = [{"tercero_id": i, "cliente": f"Cliente {i}", "creditos": 2, "valor": 1000 * (20 - i),
                "desde": f"2026-03-{i:02d}"} for i in range(1, 11)]
    detalle.append({"tercero_id": None, "cliente": "Sin cliente", "creditos": 40, "valor": 90000, "desde": "2024-10-01"})
    r = informes.cartera_resumida(detalle)
    assert [c["cliente"] for c in r["clientes"]] == [f"Cliente {i}" for i in range(1, 8)]
    assert r["otros"] == {"n": 3, "creditos": 6, "valor": 12000 + 11000 + 10000, "desde": "2026-03-08"}
    assert r["sin_cliente"] == {"creditos": 40, "valor": 90000, "desde": "2024-10-01"}
    assert r["n_clientes"] == 10
    # con ocho clientes no hay «otros»: el octavo cabe en la lista
    r = informes.cartera_resumida(detalle[:8])
    assert len(r["clientes"]) == 8 and r["otros"] is None and r["sin_cliente"] is None and r["n_clientes"] == 8
    assert informes.cartera_resumida([]) == {"clientes": [], "otros": None, "sin_cliente": None, "n_clientes": 0}


def test_por_cuenta_con_nota_del_saldo_de_partida(conn, marzo):
    """REN-04: si el saldo inicial de la cuenta es de una fecha dentro del mes o posterior, Bancos y Nequi no cuenta
    lo anterior a esa fecha; el informe lo dice para que las dos pantallas no parezcan contradecirse."""
    conn.execute("UPDATE cuentas SET saldo_inicial = 50000, fecha_saldo_inicial = '2026-03-15' WHERE clave = 'banco'")
    conn.commit()
    cuentas = {c["nombre"]: c for c in informes.mensual(conn, 2026, 3)["cuentas"]}
    efectivo = cuentas["Efectivo (caja)"]
    assert (efectivo["entro"], efectivo["salio"]) == (328000, 185000)      # 10+300+3+15 mil; 4+150+7+2+12+10 mil
    assert efectivo["nota"] is None
    assert cuentas["Nequi 1"]["nota"] is None                              # saldo inicial de enero: cuenta todo
    banco = cuentas["Banco Caja Social"]
    assert banco["entro"] == 10000
    assert banco["nota"] == ("Bancos y Nequi cuenta los movimientos desde el 15 de marzo de 2026, cuando se fijó el "
                             "saldo inicial; lo de antes de esa fecha cuenta aquí, pero no en el saldo de esa "
                             "pantalla.")
    assert banco["saldo_desde"] == "2026-03-15"


def test_texto_de_la_variacion():
    assert informes.texto_variacion(333000, 40000) == f"+732,5{NB}%"
    assert informes.texto_variacion(376000, 445000) == f"−15,5{NB}%"
    assert informes.texto_variacion(0, 20000) == f"−100,0{NB}%"
    assert informes.texto_variacion(100, 100) == f"0,0{NB}%"
    assert informes.texto_variacion(5000, 0) == "—" and informes.texto_variacion(0, 0) == "—"


def test_anual_marca_los_meses_sin_datos(conn, marzo):
    a = informes.anual(conn, 2026)
    assert [x["con_datos"] for x in a["meses"]][:4] == [False, True, True, False]
    assert a["meses"][2]["ventas"] == 333000 and a["totales"]["ventas"] == 373000
    gastos = {c["categoria"]: c for c in a["categorias_gasto"]}
    assert gastos["Pagos a personal"]["meses"][2] == 150000 and gastos["Pagos a personal"]["total"] == 150000
    assert gastos["Transporte y mensajería"]["meses"][1] == 10000


# ---------------------------------------------------------------------------------------------------------------------
# Comparativo (F17)
# ---------------------------------------------------------------------------------------------------------------------
def _fila(comp, clave):
    return next(f for f in comp["filas"] if f["clave"] == clave)


def test_comparativo_columnas_y_filas(conn, marzo):
    c = informes.comparativo(conn, 2026, 3, hoy=MARZO_HOY)
    assert [col["clave"] for col in c["columnas"]] == ["este", "anterior", "anio_pasado", "promedio"]
    assert [col["rotulo"] for col in c["columnas"]] == ["Este mes", "Mes anterior", "Mismo mes del año pasado",
                                                         "Promedio de los últimos seis meses"]
    assert [col["titulo"] for col in c["columnas"][:3]] == ["Marzo de 2026", "Febrero de 2026", "Marzo de 2025"]
    assert [f["clave"] for f in c["filas"]] == [
        "vendido", "recibido", "gastos", "entregas", "utilidad", "guias", "promedio_guia", "dias_trabajados",
        "venta_por_dia", "parte_credito", "cartera"]
    v = _fila(c, "vendido")["valores"]
    assert (v["este"], v["anterior"], v["anio_pasado"]) == (356000, 40000, 25000)
    assert _fila(c, "recibido")["valores"]["este"] == 348000
    assert _fila(c, "entregas")["valores"]["este"] == 12000
    assert _fila(c, "utilidad")["valores"]["este"] == 180000
    assert _fila(c, "guias")["valores"]["este"] == 5
    assert _fila(c, "promedio_guia")["valores"]["este"] == 70600              # 353.000 en 5 guias
    assert _fila(c, "dias_trabajados")["valores"]["este"] == 2
    assert _fila(c, "venta_por_dia")["valores"]["este"] == 178000
    assert _fila(c, "parte_credito")["valores"]["este"] == pytest.approx(23000 / 356000)
    assert _fila(c, "cartera")["valores"]["este"] == 8000
    assert _fila(c, "vendido")["formato"] == "pesos" and _fila(c, "parte_credito")["formato"] == "porcentaje"
    assert _fila(c, "guias")["formato"] == "numero"


def test_comparativo_meses_incompletos_y_promedio(conn, marzo):
    c = informes.comparativo(conn, 2026, 3, hoy=MARZO_HOY)
    este, anterior, pasado, promedio = c["columnas"]
    assert este["incompleto"] and este["nota"] == "mes incompleto: con datos del 2 al 20"
    assert anterior["incompleto"] and anterior["nota"] == "mes incompleto: con datos solo del 10"
    # de septiembre de 2025 a febrero de 2026 solo febrero tiene datos (y esta incompleto): el promedio lo dice
    assert promedio["meses_con_datos"] == 1 and promedio["nota"] == "1 mes con datos, incompleto"
    assert _fila(c, "vendido")["valores"]["promedio"] == 40000
    assert pasado["con_datos"] is True


def test_comparativo_del_mes_en_curso_con_los_mismos_dias(conn, marzo):
    c = informes.comparativo(conn, 2026, 3, hoy=date(2026, 3, 3))
    assert c["en_curso"] is True and c["corte"] == 3
    assert c["nota"] == "del 1 al 3 de cada mes"
    este, anterior = c["columnas"][:2]
    assert este["nota"] == "en curso, hasta el 3" and (este["desde"], este["hasta"]) == ("2026-03-01", "2026-03-03")
    assert (anterior["desde"], anterior["hasta"]) == ("2026-02-01", "2026-02-03")
    v = _fila(c, "vendido")["valores"]
    # la venta de febrero fue el 10: del 1 al 3 de febrero no hay datos (se muestra «—», no $ 0)
    assert v["este"] == 356000 and v["anterior"] is None and c["columnas"][1]["nota"] == "sin datos"
    assert _fila(c, "cartera")["valores"]["este"] == 23000     # al 3 de marzo ningun credito se habia cobrado


def test_comparativo_por_dia_de_la_semana_forma_de_pago_y_acumulado(conn, marzo):
    c = informes.comparativo(conn, 2026, 3, hoy=MARZO_HOY)
    semana = {d["dia"]: d for d in c["por_dia_semana"]}
    assert semana["lunes"]["este"] == {"dias": 1, "vendido": 45000, "promedio": 45000}
    assert semana["martes"]["este"]["vendido"] == 311000
    assert semana["martes"]["referencia"] == {"dias": 1, "vendido": 40000, "promedio": 40000}   # 10 de febrero
    pago = {p["clave"]: p for p in c["por_forma_pago"]}
    assert (pago["efectivo"]["este"], pago["nequi1"]["este"], pago["credito"]["este"]) == (313000, 20000, 23000)
    assert pago["efectivo"]["parte_este"] == pytest.approx(313000 / 356000)
    assert pago["efectivo"]["anterior"] == 40000
    acu = c["acumulado_anio"]
    assert (acu["desde"], acu["hasta"], acu["desde_anterior"], acu["hasta_anterior"]) == (
        "2026-01-01", "2026-03-31", "2025-01-01", "2025-03-31")
    fila = {f["clave"]: f for f in acu["filas"]}
    assert (fila["vendido"]["este"], fila["vendido"]["anterior"]) == (396000, 25000)
    assert acu["con_datos_anterior"] is True


def test_acumulado_sin_datos_del_anio_anterior_no_se_muestra_en_cero(conn, marzo):
    # Del 1 de enero al 31 de marzo de 2024 no hay nada: la columna de 2024 va con «—», no con $ 0 ni +100 %
    acu = informes.comparativo(conn, 2025, 3, hoy=MARZO_HOY)["acumulado_anio"]
    assert acu["con_datos_anterior"] is False
    fila = {f["clave"]: f for f in acu["filas"]}
    assert (fila["vendido"]["este"], fila["vendido"]["anterior"]) == (25000, None)
    assert all(f["anterior"] is None for f in acu["filas"])


# ---------------------------------------------------------------------------------------------------------------------
# Pagos por persona (F09) y consecutivo de comprobantes (F19)
# ---------------------------------------------------------------------------------------------------------------------
def test_pagos_por_persona_del_mes_y_del_anio(conn, marzo):
    b = informes.beneficiarios(conn, 2026, 3)
    assert [(p["nombre"], p["total"], p["n"]) for p in b["personas"]] == [("Jorge Albán", 150000, 1),
                                                                         ("Papelería Central", 4000, 1)]
    assert b["personas"][0]["detalle"][0]["id"] == marzo["nomina"]
    assert b["personas"][0]["categorias"] == ["Pagos a personal"]
    # las entregas a la propietaria no son pagos a personas; lo que no tiene «Pagado a» va aparte
    assert b["sin_beneficiario"] == {"n": 2, "total": 14000}
    assert b["total_gastos"] == 168000
    anio = informes.beneficiarios(conn, 2026, None)
    assert anio["mes"] is None and (anio["desde"], anio["hasta"]) == ("2026-01-01", "2026-12-31")
    assert anio["sin_beneficiario"] == {"n": 3, "total": 24000}            # con el taxi de febrero


def test_consecutivo_de_comprobantes_con_saltos_y_repetidos(conn, marzo):
    c = informes.comprobantes(conn, 2026, 3)
    # el consecutivo es el de los comprobantes de egreso (gastos y entregas), como el número que propone la caja
    assert [i["numero"] for i in c["items"]] == ["101", "102", "103", "106", "107"]
    # el 104 es el recibo de una venta anulada: no es de esta serie
    assert c["saltos"] == [{"desde": 104, "hasta": 105, "cantidad": 2, "grande": False}]
    por_numero = {i["numero"]: i for i in c["items"]}
    assert por_numero["106"]["estado"] == "varios" and por_numero["106"]["renglones"] == 2
    assert por_numero["106"]["valor"] == 14000
    assert por_numero["107"]["estado"] == "repetido" and por_numero["107"]["otras_fechas"] == ["2026-02-10"]
    assert por_numero["101"]["estado"] == "normal"
    assert c["otros"] == []
    assert c["resumen"] == {"primero": 101, "ultimo": 107, "serie_desde": 101, "serie_hasta": 107, "aparte": 0,
                            "usados": 5, "faltan": 2, "repetidos": 1, "varios": 1, "anulados": 0, "saltos": 1,
                            "saltos_grandes": 0}
    # el A-7 de las fotocopias es un recibo de caja: va en la otra serie
    assert [o["numero"] for o in c["recibos"]["otros"]] == ["A-7"]
    assert c["recibos"]["otros"][0]["clases"] == ["venta"]


def _con_numero(conn, fecha, tipo, numero, anulado=0):
    cta = db.fila(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")["id"]
    db.filas(conn, """INSERT INTO movimientos(fecha, tipo, valor, cuenta_id, comprobante, anulado)
                      VALUES (?, ?, 1000, ?, ?, ?)""", (fecha, tipo, cta, numero, anulado))


def test_los_recibos_de_caja_son_otra_serie(conn):
    """Con los datos reales, las ventas traen el número del recibo de caja («RECIBO 1463») y los gastos el del comprobante
    de egreso: son dos talonarios con números que se cruzan. Un recibo con el número de un comprobante no lo vuelve
    repetido ni llena un salto del consecutivo de egresos (en mayo de 2025 salían 73 repetidos falsos de 116)."""
    for numero, dia in (("301", 1), ("302", 2), ("304", 6)):
        _con_numero(conn, f"2026-04-{dia:02d}", "egreso", numero)
    _con_numero(conn, "2026-04-08", "ingreso", "302")      # recibo con el número de un comprobante de otro día
    _con_numero(conn, "2026-04-09", "ingreso", "303")      # no llena el salto de los egresos
    _con_numero(conn, "2026-03-15", "ingreso", "301")      # ni vuelve repetido al 301 desde otro mes
    for numero, dia in (("1500", 1), ("1501", 2), ("1503", 3)):
        _con_numero(conn, f"2026-04-{dia:02d}", "ingreso", numero)
    _con_numero(conn, "2026-03-20", "ingreso", "1501")     # este sí: el mismo recibo en otro mes
    conn.commit()
    c = informes.comprobantes(conn, 2026, 4)
    assert [(i["numero"], i["estado"]) for i in c["items"]] == [("301", "normal"), ("302", "normal"), ("304", "normal")]
    assert c["saltos"] == [{"desde": 303, "hasta": 303, "cantidad": 1, "grande": False}]
    assert (c["resumen"]["repetidos"], c["resumen"]["faltan"]) == (0, 1)
    r = c["recibos"]
    assert [i["numero"] for i in r["items"]] == ["302", "303", "1500", "1501", "1503"]
    assert r["saltos"] == [{"desde": 304, "hasta": 1499, "cantidad": 1196, "grande": True},
                           {"desde": 1502, "hasta": 1502, "cantidad": 1, "grande": False}]
    por_numero = {i["numero"]: i for i in r["items"]}
    assert por_numero["1501"]["estado"] == "repetido" and por_numero["1501"]["otras_fechas"] == ["2026-03-20"]
    assert por_numero["302"]["estado"] == "normal" and por_numero["302"]["clases"] == ["venta"]
    assert (r["resumen"]["usados"], r["resumen"]["faltan"], r["resumen"]["repetidos"]) == (5, 1, 1)


def test_un_comprobante_anulado_no_falta_y_los_ceros_a_la_izquierda_no_cambian_el_numero(conn):
    """«0041» y «41» son el mismo comprobante (como en la caja). Un gasto anulado gastó su papel: su número no es un
    número que falte, pero tampoco vuelve repetido al que lo reemplazó otro día."""
    _con_numero(conn, "2026-06-01", "egreso", "0041")
    _con_numero(conn, "2026-06-01", "egreso", "41")          # el mismo comprobante, otro renglón
    _con_numero(conn, "2026-06-02", "egreso", "42", anulado=1)
    _con_numero(conn, "2026-06-03", "egreso", "43")
    _con_numero(conn, "2026-06-04", "egreso", "43", anulado=1)   # anulado: no es otro día con el 43
    _con_numero(conn, "2026-05-20", "egreso", "043")         # otro mes con el mismo número: repetido
    conn.commit()
    c = informes.comprobantes(conn, 2026, 6)
    assert [(i["numero"], i["estado"], i["renglones"]) for i in c["items"]] == [
        ("0041", "varios", 2), ("42", "anulado", 1), ("43", "repetido", 1)]
    assert c["saltos"] == []
    assert c["items"][2]["otras_fechas"] == ["2026-05-20"] and c["items"][2]["fechas"] == ["2026-06-03"]
    r = c["resumen"]
    assert (r["usados"], r["anulados"], r["repetidos"], r["varios"], r["faltan"]) == (3, 1, 1, 1, 0)


def test_un_salto_grande_va_aparte_y_no_cuenta_en_lo_que_falta(conn):
    """Con datos reales aparecen saltos de cientos o miles de números: otra libreta de recibos o un número mal escrito
    (13667 en vez de 1367). No son comprobantes perdidos: van aparte y no se suman a «Faltan»."""
    cta = db.fila(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")["id"]
    for numero, dia in (("201", 2), ("202", 2), ("205", 3), ("13667", 4)):
        db.filas(conn, "INSERT INTO movimientos(fecha, tipo, valor, cuenta_id, comprobante) VALUES (?, 'egreso', 1000, ?, ?)",
                 (f"2026-04-{dia:02d}", cta, numero))
    conn.commit()
    c = informes.comprobantes(conn, 2026, 4)
    assert c["saltos"] == [{"desde": 203, "hasta": 204, "cantidad": 2, "grande": False},
                           {"desde": 206, "hasta": 13666, "cantidad": 13461, "grande": True}]
    r = c["resumen"]
    assert (r["usados"], r["faltan"], r["saltos"], r["saltos_grandes"]) == (4, 2, 1, 1)
    # el encabezado dice la serie del talonario («del 201 al 205»), no «del 201 al 13667»; lo de afuera, aparte
    assert (r["primero"], r["ultimo"]) == (201, 13667)
    assert (r["serie_desde"], r["serie_hasta"], r["aparte"]) == (201, 205, 1)
    assert informes.SALTO_GRANDE == 50
    # 50 números seguidos todavía es un salto corriente
    db.filas(conn, "INSERT INTO movimientos(fecha, tipo, valor, cuenta_id, comprobante) VALUES ('2026-05-02', 'egreso', 1, ?, '1')",
             (cta,))
    db.filas(conn, "INSERT INTO movimientos(fecha, tipo, valor, cuenta_id, comprobante) VALUES ('2026-05-03', 'egreso', 1, ?, '52')",
             (cta,))
    conn.commit()
    assert informes.comprobantes(conn, 2026, 5)["saltos"] == [{"desde": 2, "hasta": 51, "cantidad": 50, "grande": False}]


# ---------------------------------------------------------------------------------------------------------------------
# Relacion de entregas a la propietaria (F12)
# ---------------------------------------------------------------------------------------------------------------------
def test_entregas_del_periodo(conn, marzo):
    e = informes.entregas(conn, "2026-03-01", "2026-03-31")
    assert [(i["id"], i["valor"], i["de_cierre"]) for i in e["items"]] == [(marzo["entrega"], 5000, False),
                                                                          (marzo["cierre"], 7000, True)]
    assert e["items"][0]["detalle"] == "Envío a la propietaria" and e["items"][0]["cuenta"] == "Nequi 1"
    assert e["items"][1]["comprobante"] == "107"
    assert (e["n"], e["total"], e["periodo"]) == (2, 12000, "Del 1 al 31 de marzo de 2026")
    assert e["por_cuenta"] == [{"cuenta": "Efectivo (caja)", "n": 1, "valor": 7000},
                            {"cuenta": "Nequi 1", "n": 1, "valor": 5000}]
    vacio = informes.entregas(conn, "2026-05-01", "2026-05-31")
    assert (vacio["items"], vacio["total"]) == ([], 0)


# ---------------------------------------------------------------------------------------------------------------------
# Revision antes de cerrar el mes (F14)
# ---------------------------------------------------------------------------------------------------------------------
def test_revision_antes_de_cerrar(conn, marzo):
    r = informes.revision(conn, 2026, 3, hoy=MARZO_HOY)
    assert r["puede_cerrar"] is True and r["nombre"] == "Marzo de 2026"
    items = {i["clave"]: i for i in r["items"]}
    assert list(items) == ["dias_sin_cerrar", "gastos_sin_clasificar", "gastos_sin_soporte", "cuentas_sin_verificar",
                           "cartera"]
    dias = items["dias_sin_cerrar"]
    assert dias["estado"] == "aviso" and [d["fecha"] for d in dias["detalle"]] == ["2026-03-03", "2026-03-20"]
    assert dias["enlace"] == "/caja/2026-03-03"
    clasificar = items["gastos_sin_clasificar"]
    assert (clasificar["estado"], clasificar["n"], clasificar["valor"]) == ("aviso", 3, 164000)
    # con las fechas del mes: sin ellas, Clasificar gastos abre el mes en curso (al cerrar marzo el 2 de abril, abril)
    assert clasificar["enlace"] == "/movimientos/clasificar?desde=2026-03-01&hasta=2026-03-31"
    # «u» solo antes de una palabra que empieza por «o»: «en «Otros gastos» o «Pagos a personal»»
    assert clasificar["texto"] == ("3 gastos por $ 164.000 están sin categoría o en «Otros gastos» o «Pagos a "
                                   "personal».").replace("$ ", f"${NB}")
    assert informes.unir_con_o(["«Pagos a personal»", "«Otros gastos»"]) == "«Pagos a personal» u «Otros gastos»"
    assert informes.unir_con_o(["a", "b", "c"]) == "a, b o c" and informes.unir_con_o(["a"]) == "a"
    assert informes.unir_con_o(["Nequi", "Hoteles"]) == "Nequi u Hoteles"
    soporte = items["gastos_sin_soporte"]
    assert (soporte["estado"], soporte["n"]) == ("aviso", 1) and soporte["detalle"][0]["id"] == marzo["nomina"]
    assert soporte["enlace"] == ("/movimientos?tipo=gasto&soporte=sin&valor_min=100000&desde=2026-03-01"
                                 "&hasta=2026-03-31")
    cuentas = items["cuentas_sin_verificar"]
    assert cuentas["estado"] == "aviso" and [c["nombre"] for c in cuentas["detalle"]] == ["Nequi 1"]
    assert cuentas["detalle"][0]["ultima"] is None
    cartera = items["cartera"]
    assert (cartera["estado"], cartera["n"], cartera["valor"]) == ("info", 1, 8000)
    assert r["avisos"] == 4
    for i in r["items"]:
        assert i["texto"] and "!" not in i["texto"] and "¡" not in i["texto"]


def test_revision_sin_pendientes(conn, marzo):
    conn.execute("INSERT INTO cierres(fecha, cerrado) VALUES ('2026-03-03', 1), ('2026-03-20', 1)")
    conn.execute("UPDATE movimientos SET categoria_id = ? WHERE categoria_id IN (?, ?) OR (tipo = 'egreso' AND "
                 "categoria_id IS NULL)", (marzo["cat"]["aseo"], marzo["cat"]["personal"], marzo["cat"]["otros_gastos"]))
    conn.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta) VALUES (?, 'recibo.jpg', 'x/recibo.jpg')",
                 (marzo["nomina"],))
    conn.execute("INSERT INTO verificaciones_saldo(cuenta_id, fecha, saldo_programa, saldo_real, diferencia) "
                 "VALUES (?, '2026-03-28', 0, 0, 0)", (marzo["cta"]["nequi1"],))
    conn.commit()
    r = informes.revision(conn, 2026, 3, hoy=MARZO_HOY)
    estados = {i["clave"]: i["estado"] for i in r["items"]}
    assert estados == {"dias_sin_cerrar": "bien", "gastos_sin_clasificar": "bien", "gastos_sin_soporte": "bien",
                       "cuentas_sin_verificar": "bien", "cartera": "info"}
    assert r["avisos"] == 0


def test_revision_de_un_mes_que_no_ha_terminado(conn, marzo):
    r = informes.revision(conn, 2026, 3, hoy=date(2026, 3, 25))
    assert r["puede_cerrar"] is False
    assert r["motivo"] == "Marzo de 2026 se puede cerrar desde el 1 de abril de 2026."
