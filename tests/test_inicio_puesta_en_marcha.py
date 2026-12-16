"""Inicio: puesta en marcha (F06). Siete pasos cuyo «hecho» se deduce de los datos y se puede marcar a mano; solo la
administradora. GET /api/puesta-en-marcha, PUT /api/puesta-en-marcha/pasos/{clave}, PUT /api/puesta-en-marcha/oculta.
"""
from __future__ import annotations

import pytest
from starlette.routing import Match

from app import db
from app.services import puesta_en_marcha as pm

PASOS = ["negocio", "personas", "importar", "cartera", "saldos", "copia", "pistola"]
ENLACES = {"negocio": "/configuracion/negocio", "personas": "/configuracion/usuarios", "importar": "/importar",
           "cartera": "/cartera/depurar", "saldos": "/cuentas?saldos=partida", "copia": "/configuracion/copias",
           "pistola": "/configuracion/escaner"}


def _pasos(cliente) -> dict[str, dict]:
    r = cliente.get("/api/puesta-en-marcha")
    assert r.status_code == 200, r.text
    return {p["clave"]: p for p in r.json()["pasos"]}


def _marcar(cliente, clave, hecho):
    r = cliente.put(f"/api/puesta-en-marcha/pasos/{clave}", json={"hecho": hecho})
    assert r.status_code == 200, r.text
    return {p["clave"]: p for p in r.json()["pasos"]}


def _bitacora(sql, accion):
    return sql("SELECT usuario_id, accion, entidad, detalle FROM bitacora WHERE accion = ? ORDER BY id", (accion,))


# ---------------------------------------------------------------------------------------------------------------------
# Forma
# ---------------------------------------------------------------------------------------------------------------------
def test_siete_pasos_en_orden_con_su_enlace(conn):
    r = pm.calcular(conn)
    assert [p["clave"] for p in r["pasos"]] == PASOS and r["total"] == 7
    assert [p["numero"] for p in r["pasos"]] == list(range(1, 8))
    for p in r["pasos"]:
        assert set(p) == {"clave", "numero", "titulo", "detalle", "hecho", "deducido", "marcado", "enlace",
                          "texto_enlace"}
        assert p["enlace"] == ENLACES[p["clave"]] and p["titulo"] and p["detalle"] and p["texto_enlace"]
    assert set(r) == {"oculta", "completa", "hechos", "total", "siguiente", "pasos"}


def _pagina_existe(app, ruta: str) -> bool:
    alcance = {"type": "http", "path": ruta.split("?", 1)[0], "method": "GET", "root_path": "", "query_string": b"",
               "headers": []}
    return any(r.matches(alcance)[0] == Match.FULL for r in app.router.routes)


def test_enlaces_del_contrato_a_paginas_que_existen(admin, app):
    """Cada paso lleva a la pantalla del contrato, esa pantalla está en el programa y abre; Inicio da los mismos pasos."""
    assert not _pagina_existe(app, "/no-existe")
    for p in admin.get("/api/puesta-en-marcha").json()["pasos"]:
        assert p["enlace"] == ENLACES[p["clave"]], p
        assert _pagina_existe(app, p["enlace"]), p
        assert admin.get(p["enlace"]).status_code == 200, p
    pasos = admin.get("/api/tablero").json()["puesta_en_marcha"]["pasos"]
    assert pasos == admin.get("/api/puesta-en-marcha").json()["pasos"]


def test_base_nueva(admin):
    r = admin.get("/api/puesta-en-marcha").json()
    pasos = {p["clave"]: p for p in r["pasos"]}
    assert [c for c in PASOS if pasos[c]["hecho"]] == ["cartera"]     # sin créditos importados no hay nada que depurar
    assert r["hechos"] == 1 and r["completa"] is False and r["oculta"] is False and r["siguiente"] == "negocio"
    assert "NIT" in pasos["negocio"]["detalle"]
    assert all(p["marcado"] is False for p in pasos.values())


# ---------------------------------------------------------------------------------------------------------------------
# Lo que se deduce de los datos
# ---------------------------------------------------------------------------------------------------------------------
def test_cada_paso_se_deduce_de_los_datos(admin, cajero, sql):
    assert admin.put("/api/config", json={"nit": "900.123.456-7", "direccion": "Calle 18 # 25-30",
                                          "telefono": "602 7210000"}).status_code == 200
    importacion = sql("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('caja.xlsx', 'x', "
                      "'caja_diaria') RETURNING id")[0]["id"]
    sql("INSERT INTO movimientos(fecha, tipo, categoria_id, valor, es_credito, origen, importacion_id) VALUES "
        "('2025-10-01', 'ingreso', (SELECT id FROM categorias WHERE clave = 'envios'), 15000, 1, 'importacion', ?)",
        (importacion,))
    pasos = _pasos(admin)
    assert pasos["negocio"]["hecho"] and pasos["personas"]["hecho"] and pasos["importar"]["hecho"]
    assert pasos["cartera"]["hecho"] is False and "1 crédito" in pasos["cartera"]["detalle"]
    sql("INSERT INTO config(clave, valor) VALUES ('cartera_depurada', '2026-03-12')")
    assert _pasos(admin)["cartera"]["hecho"] is True
    sql("UPDATE cuentas SET fecha_saldo_inicial = '2026-03-01'")
    sql("INSERT INTO config(clave, valor) VALUES ('carpeta_respaldo_externo', 'E:\\Copias')")
    pasos = _pasos(admin)
    assert pasos["saldos"]["hecho"] is True and pasos["copia"]["hecho"] is False      # falta la primera copia
    sql("INSERT INTO config(clave, valor) VALUES ('respaldo_externo_ultimo', '2026-03-12 18:30:00')")
    assert admin.put("/api/config", json={"pistola_probada": "si"}).status_code == 200
    r = admin.get("/api/puesta-en-marcha").json()
    assert r["completa"] is True and r["hechos"] == 7 and r["siguiente"] is None
    assert all(p["deducido"] and not p["marcado"] for p in r["pasos"])


def test_fechas_sin_el_anio_en_curso_como_el_resto_de_inicio(admin, sql):
    """Revisión: «la última importación, el domingo 6 de diciembre de 2026» al lado de «Cerrar la caja del domingo 6 de
    diciembre»: en Inicio el año solo se dice si no es el de hoy."""
    from datetime import date
    hoy = date.today()
    sql("INSERT INTO importaciones(archivo, sha256, plantilla, creado_en) VALUES ('c.xlsx', 'x', 'caja_diaria', ?)",
        (f"{hoy.isoformat()} 08:00:00",))
    sql("INSERT INTO config(clave, valor) VALUES ('cartera_depurada', ?)", (hoy.isoformat(),))
    sql("UPDATE cuentas SET fecha_saldo_inicial = ?", (hoy.isoformat(),))
    pasos = _pasos(admin)
    for clave in ("importar", "cartera", "saldos"):
        assert str(hoy.year) not in pasos[clave]["detalle"], pasos[clave]["detalle"]
        assert f"{hoy.day} de " in pasos[clave]["detalle"], pasos[clave]["detalle"]
    sql("UPDATE importaciones SET creado_en = '2024-03-05 08:00:00'")
    assert "5 de marzo de 2024" in _pasos(admin)["importar"]["detalle"]


def test_depurar_no_da_otra_cifra_de_creditos_sin_cliente(admin, sql):
    """Revisión: en la misma pantalla, Pendientes («Depurar la cartera importada»: «480 no tienen cliente», todos los
    créditos sin cliente) y este paso, con el mismo título («663 créditos importados…; 452 sin cliente», solo los
    importados): dos cifras para lo mismo. El paso dice cuántos importados faltan por pagar; los que no tienen cliente
    ya los cuentan Pendientes y «Créditos sin cliente»."""
    importacion = sql("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('caja.xlsx', 'x', 'caja_diaria') "
                      "RETURNING id")[0]["id"]
    for origen, imp in (("importacion", importacion), ("manual", None)):
        sql("INSERT INTO movimientos(fecha, tipo, categoria_id, valor, es_credito, origen, importacion_id) VALUES "
            "('2025-10-01', 'ingreso', (SELECT id FROM categorias WHERE clave = 'envios'), 15000, 1, ?, ?)", (origen, imp))
    detalle = _pasos(admin)["cartera"]["detalle"].replace("\xa0", " ")         # pesos() usa espacio duro
    assert detalle == "1 crédito importado sin pagar por $ 15.000.", detalle


def test_importar_cuenta_libros_no_reportes_ni_deshechos(admin, sql):
    sql("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('r.xlsx', 'a', 'reporte_plataforma')")
    sql("INSERT INTO importaciones(archivo, sha256, plantilla, deshecha) VALUES ('m.xlsx', 'b', 'mensual', 1)")
    assert _pasos(admin)["importar"]["hecho"] is False
    sql("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('m.xlsx', 'c', 'mensual')")
    assert _pasos(admin)["importar"]["hecho"] is True


def test_los_pasos_dicen_saldo_inicial(conn):
    """Decisión 1 del glosario: «saldo inicial», nunca «saldo de partida». En la misma pantalla la nota de cada cuenta
    dice «Sin saldo inicial · Configurar» y Pendientes «Poner el saldo inicial de …»; el paso decía «Poner los saldos de
    partida»."""
    titulos = {p["clave"]: p["titulo"] for p in pm.calcular(conn)["pasos"]}
    assert titulos["saldos"] == "Poner los saldos iniciales"
    assert not any("partida" in t for t in titulos.values())


def test_nombra_a_todos_si_solo_sobraria_uno(admin, sql):
    """Revisión: con las cuatro cuentas de fábrica sin saldo inicial decía «Falta en Efectivo (caja), Nequi 1,
    Nequi 2 y 1 más»: «1 más» ocupa lo mismo que el nombre que esconde. Con cinco o más sí se resume."""
    assert _pasos(admin)["saldos"]["detalle"] == "Falta en Efectivo (caja), Nequi 1, Nequi 2 y Banco Caja Social."
    sql("INSERT INTO cuentas(nombre, tipo, orden) VALUES ('Daviplata', 'digital', 9)")
    assert _pasos(admin)["saldos"]["detalle"] == "Falta en Efectivo (caja), Nequi 1, Nequi 2 y 2 más."
    for nombre in ("Ana", "Beto", "Carla", "Dora"):
        sql("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES (?, ?, 'x', 'cajero')", (nombre.lower(), nombre))
    cajeros = [r["nombre"] for r in sql("SELECT nombre FROM usuarios WHERE rol != 'admin' AND activo = 1 ORDER BY nombre")]
    assert len(cajeros) == 4
    detalle = _pasos(admin)["personas"]["detalle"]
    assert detalle.startswith(f"Cajeros: {', '.join(cajeros[:3])} y {cajeros[3]}.") and "más" not in detalle


def test_saldos_iniciales_miran_solo_las_cuentas_activas(admin, sql):
    sql("UPDATE cuentas SET fecha_saldo_inicial = '2026-03-01' WHERE clave != 'banco'")
    paso = _pasos(admin)["saldos"]
    assert paso["hecho"] is False and "Banco Caja Social" in paso["detalle"]
    sql("UPDATE cuentas SET activa = 0 WHERE clave = 'banco'")
    assert _pasos(admin)["saldos"]["hecho"] is True


# ---------------------------------------------------------------------------------------------------------------------
# Marcar a mano
# ---------------------------------------------------------------------------------------------------------------------
def test_empezar_sin_historia_y_volver_atras(admin, sql):
    pasos = _marcar(admin, "importar", True)
    assert pasos["importar"]["hecho"] is True and pasos["importar"]["deducido"] is False
    assert pasos["importar"]["marcado"] is True and "sin" in pasos["importar"]["detalle"]
    pasos = _marcar(admin, "importar", False)                 # igual a lo deducido: se quita la marca
    assert pasos["importar"]["hecho"] is False and pasos["importar"]["marcado"] is False
    lineas = _bitacora(sql, "puesta_en_marcha_paso")
    assert len(lineas) == 2 and all(x["usuario_id"] and x["entidad"] == "puesta_en_marcha" for x in lineas)
    assert "Traer los libros de Excel" in lineas[0]["detalle"] and "hecho" in lineas[0]["detalle"]
    assert "pendiente" in lineas[1]["detalle"]


def test_marcar_pendiente_lo_que_los_datos_dan_por_hecho(admin):
    pasos = _marcar(admin, "cartera", False)
    assert pasos["cartera"]["hecho"] is False and pasos["cartera"]["deducido"] is True
    assert pasos["cartera"]["marcado"] is True


def test_marcar_dos_veces_lo_mismo_no_repite_la_bitacora(admin, sql):
    _marcar(admin, "negocio", True)
    _marcar(admin, "negocio", True)
    assert len(_bitacora(sql, "puesta_en_marcha_paso")) == 1


def test_la_pistola_se_marca_en_su_propia_clave(admin, sql):
    pasos = _marcar(admin, "pistola", True)
    assert pasos["pistola"]["hecho"] is True and pasos["pistola"]["deducido"] is True
    assert sql("SELECT valor FROM config WHERE clave = 'pistola_probada'")[0]["valor"] == "si"
    pasos = _marcar(admin, "pistola", False)
    assert pasos["pistola"]["hecho"] is False
    assert sql("SELECT valor FROM config WHERE clave = 'pistola_probada'")[0]["valor"] == "no"


def test_marcas_danadas_no_rompen_nada(conn):
    db.set_config(conn, "puesta_en_marcha_marcas", "esto no es JSON")
    conn.commit()
    r = pm.calcular(conn)
    assert r["total"] == 7 and all(p["marcado"] is False for p in r["pasos"])
    db.set_config(conn, "puesta_en_marcha_marcas", '{"negocio": "si", "otra": true, "importar": true}')
    conn.commit()
    pasos = {p["clave"]: p for p in pm.calcular(conn)["pasos"]}
    assert pasos["importar"]["marcado"] is True and pasos["negocio"]["marcado"] is False


# ---------------------------------------------------------------------------------------------------------------------
# Ocultar y volver a mostrar
# ---------------------------------------------------------------------------------------------------------------------
def test_ocultar_y_volver_a_mostrar(admin, sql):
    r = admin.put("/api/puesta-en-marcha/oculta", json={"oculta": True})
    assert r.status_code == 200 and r.json()["oculta"] is True
    assert sql("SELECT valor FROM config WHERE clave = 'puesta_en_marcha_oculta'")[0]["valor"] == "si"
    assert admin.get("/api/tablero").json()["puesta_en_marcha"]["oculta"] is True
    r = admin.put("/api/puesta-en-marcha/oculta", json={"oculta": False})
    assert r.status_code == 200 and r.json()["oculta"] is False
    assert [x["detalle"] for x in _bitacora(sql, "puesta_en_marcha_ocultar")] == ["Ocultó la puesta en marcha de Inicio."]
    assert [x["detalle"] for x in _bitacora(sql, "puesta_en_marcha_mostrar")] == [
        "Volvió a mostrar la puesta en marcha en Inicio."]


# ---------------------------------------------------------------------------------------------------------------------
# Quién puede
# ---------------------------------------------------------------------------------------------------------------------
def test_solo_la_administradora(cajero, sql):
    assert cajero.get("/api/puesta-en-marcha").status_code == 403
    assert cajero.put("/api/puesta-en-marcha/pasos/negocio", json={"hecho": True}).status_code == 403
    assert cajero.put("/api/puesta-en-marcha/oculta", json={"oculta": True}).status_code == 403
    assert sql("SELECT COUNT(*) AS n FROM config WHERE clave LIKE 'puesta_en_marcha%'")[0]["n"] == 0


@pytest.mark.parametrize("cuerpo", [{}, {"hecho": "tal vez"}, {"hecho": None}])
def test_datos_que_no_sirven(admin, cuerpo):
    assert admin.put("/api/puesta-en-marcha/pasos/negocio", json=cuerpo).status_code in (400, 422)


def test_paso_que_no_existe(admin):
    r = admin.put("/api/puesta-en-marcha/pasos/otro", json={"hecho": True})
    assert r.status_code == 404 and "paso" in r.json()["detail"]
