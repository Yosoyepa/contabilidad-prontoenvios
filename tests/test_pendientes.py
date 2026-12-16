"""Pendientes (F03): registro de revisiones, las revisiones base, lo que ve cada rol y la API.

Las revisiones se prueban con una fecha fija (HOY = viernes 20 de marzo de 2026) llamando al servicio; la API, con la
fecha de hoy del computador.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

import pytest

from app import db
from app.services import pendientes, pendientes_base
from app.util import fecha_larga, pesos

HOY = "2026-03-20"                     # viernes
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}
CLAVE_ADMIN = "prueba-admin-123"


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def base(conn):
    """Base nueva con dos usuarios, fecha de inicio de uso 1 de febrero y saldos iniciales puestos."""
    for u in (ADMIN, CAJERO):
        conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (?, ?, ?, 'x', ?)",
                     (u["id"], u["usuario"], u["nombre"], u["rol"]))
    db.set_config(conn, "fecha_inicio_uso", "2026-02-01")
    conn.execute("UPDATE cuentas SET fecha_saldo_inicial = '2026-01-01'")
    conn.commit()
    return conn


def _id(conn, tabla: str, clave: str) -> int:
    return conn.execute(f"SELECT id FROM {tabla} WHERE clave = ?", (clave,)).fetchone()[0]


def mov(conn, fecha: str, valor: int = 12000, tipo: str = "ingreso", *, por: dict | None = None,
        importado: bool = False, categoria: str | None = None, guia: str | None = None, anulado: int = 0,
        credito: bool = False, cliente: str | None = None, descripcion: str | None = None,
        origen: str = "manual", cobrado_en: str | None = None) -> int:
    importacion = None
    if importado:
        importacion = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) "
                                   "VALUES ('libro.xlsx', 'x', 'caja_diaria')").lastrowid
    tercero = None
    if cliente:
        fila = conn.execute("SELECT id FROM terceros WHERE nombre = ?", (cliente,)).fetchone()
        tercero = fila[0] if fila else conn.execute(
            "INSERT INTO terceros(nombre, nombre_norm) VALUES (?, ?)", (cliente, cliente.upper())).lastrowid
    cat = _id(conn, "categorias", categoria) if categoria else (
        _id(conn, "categorias", "otros_gastos") if tipo == "egreso" else _id(conn, "categorias", "envios"))
    mid = conn.execute(
        """INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, es_credito, guia, tercero_id,
                                   descripcion, origen, importacion_id, anulado, creado_por, cobrado_en)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (fecha, tipo, None if credito else _id(conn, "cuentas", "efectivo"), cat, valor, 1 if credito else 0, guia,
         tercero, descripcion, "importacion" if importado else origen, importacion, anulado,
         (por or ADMIN)["id"], cobrado_en)).lastrowid
    conn.commit()
    return mid


def cerrar(conn, fecha: str, diferencia: int = 0) -> None:
    conn.execute("INSERT INTO cierres(fecha, cerrado, diferencia, efectivo_contado, efectivo_esperado) "
                 "VALUES (?, 1, ?, 0, 0) ON CONFLICT(fecha) DO UPDATE SET cerrado = 1, diferencia = excluded.diferencia",
                 (fecha, diferencia))
    conn.commit()


def lista(conn, usuario=None, hoy=HOY) -> dict[str, dict]:
    return {i["clave"]: i for i in pendientes.calcular(conn, usuario or ADMIN, hoy)["items"]}


def largo(fecha: str) -> str:
    """Como texto_dia: «jueves 19 de marzo» (con el año si no es el de HOY)."""
    texto = fecha_larga(fecha)
    return texto.rsplit(" de ", 1)[0] if fecha[:4] == HOY[:4] else texto


@pytest.fixture
def registro(monkeypatch):
    """Registro vacio solo para la prueba (las revisiones de verdad quedan como estaban)."""
    pendientes.cargar_modulos()
    vacio: dict = {}
    monkeypatch.setattr(pendientes, "REVISIONES", vacio)
    return vacio


# ---------------------------------------------------------------------------------------------------------------------
# Registro de revisiones
# ---------------------------------------------------------------------------------------------------------------------
def test_registro_orden_roles_y_lineas(registro, base):
    @pendientes.revision("prueba_baja", orden=1)
    def baja(conn, ctx):
        return [{"titulo": "Algo menor", "nivel": "baja"}]

    @pendientes.revision("prueba_alta", roles=("admin", "cajero"), orden=50)
    def alta(conn, ctx):
        return [{"titulo": "Algo urgente", "nivel": "alta", "detalle": "Ya.", "cantidad": 2, "valor": 5000,
                 "enlace": "/caja", "texto_enlace": "Ir", "otra_cosa": 1}]

    @pendientes.revision("prueba_media", orden=10)
    def media(conn, ctx):
        return [{"titulo": "Uno"}, {"titulo": "Dos", "clave": "prueba_media:dos"}]

    @pendientes.revision("prueba_nada", roles=("admin", "cajero"))
    def nada(conn, ctx):
        return []

    r = pendientes.calcular(base, ADMIN, HOY)
    assert [i["clave"] for i in r["items"]] == ["prueba_alta", "prueba_media:1", "prueba_media:dos", "prueba_baja"]
    assert r["total"] == 4 and pendientes.conteo(base, ADMIN, HOY) == {"total": 4}
    assert r["items"][0] == {"clave": "prueba_alta", "nivel": "alta", "titulo": "Algo urgente", "detalle": "Ya.",
                             "cantidad": 2, "valor": 5000, "enlace": "/caja", "texto_enlace": "Ir"}
    assert r["items"][1] == {"clave": "prueba_media:1", "nivel": "media", "titulo": "Uno", "detalle": "",
                             "cantidad": 1, "valor": None, "enlace": None, "texto_enlace": None}
    # el cajero solo ve las revisiones de su rol
    assert [i["clave"] for i in pendientes.calcular(base, CAJERO, HOY)["items"]] == ["prueba_alta"]
    assert pendientes.conteo(base, CAJERO, HOY) == {"total": 1}
    # sin sesion, nada
    assert pendientes.calcular(base, None, HOY) == {"total": 0, "items": []}


def test_una_revision_que_falla_no_tumba_la_lista(registro, base, caplog):
    @pendientes.revision("prueba_falla", orden=1)
    def falla(conn, ctx):
        raise RuntimeError("se rompió")

    @pendientes.revision("prueba_mala", orden=2)
    def mala(conn, ctx):
        return [{"detalle": "sin título"}, {"titulo": "Nivel raro", "nivel": "urgente"},
                {"titulo": "Valor raro", "valor": "mucho"}, {"titulo": "Bien"},
                {"titulo": "Enlace de afuera", "enlace": "https://otro.sitio/", "texto_enlace": "Ir"}]

    @pendientes.revision("prueba_texto", orden=3)
    def texto(conn, ctx):
        return "no es una lista"

    @pendientes.revision("prueba_sigue", orden=4)
    def sigue(conn, ctx):
        return [{"titulo": "Esta sí"}]

    with caplog.at_level(logging.WARNING, logger="contabilidad.pendientes"):
        r = pendientes.calcular(base, ADMIN, HOY)
    assert [i["titulo"] for i in r["items"]] == ["Bien", "Enlace de afuera", "Esta sí"]
    assert r["items"][1]["enlace"] is None and r["items"][1]["texto_enlace"] is None
    registro_texto = caplog.text
    for clave in ("prueba_falla", "prueba_mala", "prueba_texto"):
        assert clave in registro_texto
    assert "se rompió" in registro_texto


def test_registrar_revisa_lo_que_recibe(registro):
    def f(conn, ctx):
        return []

    def g(conn, ctx):
        return []

    with pytest.raises(ValueError):
        pendientes.registrar("x", f, roles=("dueña",))
    with pytest.raises(ValueError):
        pendientes.registrar("x", f, permiso="todo")
    with pytest.raises(ValueError):
        pendientes.registrar("con:dos", f)
    pendientes.registrar("x", f)
    pendientes.registrar("x", f)                     # la misma funcion otra vez (p. ej. al recargar): se acepta
    with pytest.raises(ValueError):
        pendientes.registrar("x", g)                  # otra funcion con la misma clave: no
    pendientes.quitar("x")
    assert "x" not in pendientes.REVISIONES


def test_permiso_del_cajero(registro, base):
    @pendientes.revision("prueba_cartera", roles=("admin", "cajero"), permiso="cartera")
    def cartera(conn, ctx):
        return [{"titulo": "Cobrar"}]

    assert "prueba_cartera" in lista(base, CAJERO)
    db.set_config(base, "permisos_cajero", '{"cartera": false}')
    assert "prueba_cartera" not in lista(base, CAJERO)
    assert "prueba_cartera" in lista(base, ADMIN)


def test_modulos_de_las_areas(monkeypatch, caplog):
    assert pendientes.MODULOS == ("pendientes_base", "pendientes_caja", "pendientes_cartera", "pendientes_cuentas",
                                  "pendientes_gastos", "pendientes_config", "pendientes_copias")
    real = pendientes._importar
    pedidos = []

    def importar(nombre):
        pedidos.append(nombre)
        if nombre == "pendientes_caja":
            raise SyntaxError("error en el archivo del área")
        return real(nombre)

    monkeypatch.setattr(pendientes, "_importar", importar)
    with caplog.at_level(logging.ERROR, logger="contabilidad.pendientes"):
        cargados = pendientes.cargar_modulos()
    assert pedidos == list(pendientes.MODULOS)            # uno que falla no detiene a los demas
    assert "pendientes_base" in cargados and "pendientes_caja" not in cargados
    assert "pendientes_caja" in caplog.text
    assert {"caja_sin_cerrar", "cuentas_sin_saldo", "gastos_sin_soporte", "diferencias_caja", "guias_repetidas",
            "cartera_vencida"} <= set(pendientes.REVISIONES)


def test_textos():
    assert pendientes.texto_dia("2026-03-19", HOY) == "jueves 19 de marzo"
    assert pendientes.texto_dia("2025-12-31", HOY) == "miércoles 31 de diciembre de 2025"
    assert pendientes.cantidad(1, "día", "días") == "1 día"
    assert pendientes.cantidad(1234, "día", "días") == "1.234 días"
    assert pendientes.enumerar(["a"]) == "a"
    assert pendientes.enumerar(["a", "b"]) == "a y b"
    assert pendientes.enumerar(["a", "b", "c"]) == "a, b y c"
    assert pendientes.enumerar(["a", "b", "c", "d", "e"]) == "a, b, c y 2 más"


# ---------------------------------------------------------------------------------------------------------------------
# Revisiones base
# ---------------------------------------------------------------------------------------------------------------------
def test_caja_sin_cerrar(base):
    mov(base, "2026-03-17", 20000)
    mov(base, "2026-03-17", 50000, "egreso")
    mov(base, "2026-03-19", 8000, por=CAJERO)
    mov(base, "2026-03-19", 12000, credito=True, cliente="Cliente Uno")       # vendido a credito tambien cuenta
    mov(base, "2026-03-19", 30000, categoria="recaudo")                       # un cobro no es venta
    mov(base, "2026-03-18", 9000, anulado=1)                                 # anulado: no hay nada que cerrar
    mov(base, HOY, 5000)                                                     # hoy no cuenta
    c = lista(base)["caja_sin_cerrar"]
    assert c == {"clave": "caja_sin_cerrar", "nivel": "alta", "titulo": "Cerrar la caja de 2 días",
                 "detalle": f"Empiece por el más antiguo, el {largo('2026-03-17')}. Entre todos suman 5 registros y "
                            f"{pesos(40000)} vendido.",
                 "cantidad": 2, "valor": 40000, "enlace": "/caja/2026-03-17", "texto_enlace": "Cerrar"}
    assert lista(base, CAJERO)["caja_sin_cerrar"] == c          # la caja es de los dos

    cerrar(base, "2026-03-17")
    c = lista(base)["caja_sin_cerrar"]
    assert c["titulo"] == "Cerrar la caja del jueves 19 de marzo" and c["cantidad"] == 1
    assert c["detalle"] == f"Quedó abierta: 3 registros y {pesos(20000)} vendido."
    assert c["enlace"] == "/caja/2026-03-19" and c["valor"] == 20000

    cerrar(base, "2026-03-19")
    assert "caja_sin_cerrar" not in lista(base)


def test_caja_sin_cerrar_mira_desde_el_inicio_de_uso(base):
    mov(base, "2026-01-20", 7000)                            # antes de la fecha de inicio de uso
    mov(base, "2026-02-03", 7000, importado=True)            # importado: su caja se cerro en el Excel
    assert "caja_sin_cerrar" not in lista(base)
    mov(base, "2026-03-02", 4000, "egreso")
    c = lista(base)["caja_sin_cerrar"]
    assert c["detalle"] == "Quedó abierta: 1 registro, sin ventas."

    # sin fecha de inicio de uso: desde el primer movimiento registrado en el programa (no importado)
    db.set_config(base, "fecha_inicio_uso", "")
    assert lista(base)["caja_sin_cerrar"]["cantidad"] == 2         # 20 de enero y 2 de marzo
    # un dia de un mes cerrado no se puede cerrar: no se pide
    base.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 1)")
    assert lista(base)["caja_sin_cerrar"]["cantidad"] == 1


def test_programa_sin_usar_no_pide_la_operacion(conn):
    """Base con solo historia importada y sin fecha de inicio: nada de la operacion diaria."""
    sin_usuario = {"id": None}
    mov(conn, "2026-03-02", 150000, "egreso", importado=True, por=sin_usuario)
    mov(conn, "2026-03-18", 7000, importado=True, por=sin_usuario, guia="G1")
    mov(conn, "2026-03-19", 7000, importado=True, por=sin_usuario, guia="G1")
    cerrar(conn, "2026-03-02", diferencia=-90000)
    claves = set(lista(conn))
    assert claves == {"cuentas_sin_saldo"}


def test_cuentas_sin_saldo_inicial(base):
    assert "cuentas_sin_saldo" not in lista(base)
    base.execute("UPDATE cuentas SET fecha_saldo_inicial = NULL WHERE clave = 'banco'")
    c = lista(base)["cuentas_sin_saldo"]
    assert c == {"clave": "cuentas_sin_saldo", "nivel": "baja", "titulo": "Poner el saldo inicial de Banco Caja Social",
                 "detalle": "Sin él, el saldo de la cuenta no se puede calcular.", "cantidad": 1, "valor": None,
                 "enlace": "/cuentas?saldos=partida", "texto_enlace": "Poner saldo"}
    base.execute("UPDATE cuentas SET fecha_saldo_inicial = NULL")
    base.execute("UPDATE cuentas SET activa = 0 WHERE clave = 'nequi2'")        # una cuenta inactiva no se pide
    c = lista(base)["cuentas_sin_saldo"]
    assert c["titulo"] == "Poner el saldo inicial de 3 cuentas" and c["cantidad"] == 3
    assert c["detalle"] == ("Efectivo (caja), Nequi 1 y Banco Caja Social. Sin él, el saldo de cada cuenta no se puede "
                            "calcular.")
    assert c["texto_enlace"] == "Poner saldos"
    assert "cuentas_sin_saldo" not in lista(base, CAJERO)


def test_gastos_sin_soporte(base):
    uno = mov(base, "2026-03-10", 250000, "egreso", descripcion="Arriendo del local", por=CAJERO)
    mov(base, "2026-02-27", 100000, "egreso", descripcion="Papelería")           # mes anterior, justo el umbral
    mov(base, "2026-01-30", 300000, "egreso")                                     # hace dos meses: no
    mov(base, "2026-03-11", 99999, "egreso")                                      # por debajo del umbral
    mov(base, "2026-03-12", 500000, "egreso", categoria="propietaria")           # entrega: no es gasto
    mov(base, "2026-03-12", 400000, "egreso", origen="cierre", categoria="propietaria")
    mov(base, "2026-03-13", 700000, "egreso", anulado=1)
    con_soporte = mov(base, "2026-03-14", 800000, "egreso")
    base.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta) VALUES (?, 'f.jpg', 'x/f.jpg')", (con_soporte,))
    borrado = mov(base, "2026-03-15", 120000, "egreso")
    base.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta, borrado_en) "
                 "VALUES (?, 'f.jpg', 'x/f.jpg', '2026-03-16 10:00:00')", (borrado,))
    base.commit()

    g = lista(base)["gastos_sin_soporte"]
    assert g == {"clave": "gastos_sin_soporte", "nivel": "media", "titulo": "Adjuntar el soporte de 3 gastos",
                 "detalle": f"Son gastos de {pesos(100000)} o más de este mes y del anterior; suman {pesos(470000)}.",
                 "cantidad": 3, "valor": 470000,
                 "enlace": "/movimientos?tipo=gasto&soporte=sin&valor_min=100000&desde=2026-02-01&hasta=2026-03-20",
                 "texto_enlace": "Ver gastos"}
    # el enlace muestra en Movimientos esos mismos 3 gastos (sin las entregas, los anulados ni los que tienen soporte)
    from urllib.parse import parse_qsl, urlsplit

    from app.web.movimientos import _filtro_movimientos
    p = dict(parse_qsl(urlsplit(g["enlace"]).query))
    where, params = _filtro_movimientos(base, p["desde"], p["hasta"], p["tipo"], None, None, None, None, None,
                                        soporte=p["soporte"], valor_min=int(p["valor_min"]))
    vistos = base.execute(f"SELECT m.valor FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id "
                          f"WHERE {where}", params).fetchall()
    assert sorted(v for (v,) in vistos) == [100000, 120000, 250000]

    # el cajero ve solo los suyos
    g = lista(base, CAJERO)["gastos_sin_soporte"]
    assert g["titulo"] == f"Adjuntar el soporte de un gasto de {pesos(250000)}"
    assert g["detalle"] == "«Arriendo del local», del martes 10 de marzo."
    assert g["enlace"] == "/caja/2026-03-10" and g["texto_enlace"] == "Adjuntar" and g["cantidad"] == 1
    base.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta) VALUES (?, 'f.jpg', 'x/f.jpg')", (uno,))
    assert "gastos_sin_soporte" not in lista(base, CAJERO)

    # cajero sin la casilla «movimientos»: el enlace lleva a la caja del dia mas antiguo
    mov(base, "2026-03-03", 200000, "egreso", por=CAJERO)
    mov(base, "2026-03-04", 200000, "egreso", por=CAJERO)
    assert lista(base, CAJERO)["gastos_sin_soporte"]["enlace"].startswith("/movimientos?")
    db.set_config(base, "permisos_cajero", '{"movimientos": false}')
    assert lista(base, CAJERO)["gastos_sin_soporte"]["enlace"] == "/caja/2026-03-03"

    # 0 = no avisar
    db.set_config(base, "aviso_soporte_desde", "0")
    assert "gastos_sin_soporte" not in lista(base)


def test_gastos_sin_soporte_desde_el_inicio_de_uso(base):
    db.set_config(base, "fecha_inicio_uso", "2026-03-05")
    mov(base, "2026-03-04", 300000, "egreso")
    mov(base, "2026-03-06", 300000, "egreso", descripcion=None)
    g = lista(base)["gastos_sin_soporte"]
    assert g["cantidad"] == 1 and g["detalle"] == "«Otros gastos», del viernes 6 de marzo."


def test_diferencias_de_caja(base):
    cerrar(base, "2026-03-18", diferencia=-330900)
    cerrar(base, "2026-03-12", diferencia=4999)                 # menos que el aviso (5.000): no
    cerrar(base, "2026-03-11", diferencia=0)
    d = lista(base)["diferencias_caja"]
    assert d == {"clave": "diferencias_caja", "nivel": "media", "titulo": "Revisar el cuadre del miércoles 18 de marzo",
                 "detalle": f"Faltaron {pesos(330900)} en la caja.", "cantidad": 1, "valor": 330900,
                 "enlace": "/caja/2026-03-18", "texto_enlace": "Ver cuadre"}
    cerrar(base, "2026-03-05", diferencia=12000)
    cerrar(base, "2026-01-10", diferencia=90000)                # hace mas de 60 dias: no
    d = lista(base)["diferencias_caja"]
    assert d["titulo"] == "Revisar 2 cuadres de caja con diferencia" and d["cantidad"] == 2
    assert d["detalle"] == (f"En los últimos 60 días faltaron {pesos(330900)} y sobraron {pesos(12000)}. "
                            "El más reciente es del miércoles 18 de marzo.")
    assert d["valor"] == 342900 and d["enlace"] == "/caja/2026-03-18"
    db.set_config(base, "aviso_diferencia_caja", "0")             # 0 = cualquier diferencia
    assert lista(base)["diferencias_caja"]["cantidad"] == 3
    assert "diferencias_caja" not in lista(base, CAJERO)


def test_guias_repetidas(base):
    mov(base, "2026-03-16", 9000, guia="700100")
    dos = mov(base, "2026-03-19", 9000, guia="700100")
    mov(base, "2026-03-19", 9000, guia="700200")
    mov(base, "2026-03-19", 9000, guia="700200", anulado=1)               # anulada: no cuenta
    mov(base, "2026-03-19", 9000, guia="700300", categoria="recaudo")
    mov(base, "2026-03-19", 9000, guia="700300")                           # un cobro con la guia no es otra venta
    mov(base, "2026-03-02", 9000, guia="700400")
    mov(base, "2026-03-05", 9000, guia="700400")                           # las dos hace mas de 7 dias: no
    g = lista(base)["guias_repetidas"]
    assert g == {"clave": "guias_repetidas", "nivel": "media",
                 "titulo": "Revisar la guía 700100: está registrada 2 veces",
                 "detalle": f"Ventas del lunes 16 de marzo y del jueves 19 de marzo por {pesos(18000)} en total.",
                 "cantidad": 1, "valor": None, "enlace": "/movimientos?q=700100&todas=1", "texto_enlace": "Ver"}
    mov(base, "2026-03-20", 9000, guia="700500", credito=True, cliente="Cliente Uno")
    mov(base, "2025-11-03", 9000, guia="700500", importado=True)           # repetida contra una vieja: si
    g = lista(base)["guias_repetidas"]
    assert g["titulo"] == "Revisar 2 guías registradas más de una vez" and g["cantidad"] == 2
    assert g["detalle"] == "En los últimos 7 días: 700500 y 700100."
    assert g["enlace"] == "/movimientos?q=700500&todas=1" and g["texto_enlace"] == "Ver la primera"
    base.execute("UPDATE movimientos SET anulado = 1 WHERE id = ?", (dos,))
    assert lista(base)["guias_repetidas"]["cantidad"] == 1
    assert "guias_repetidas" not in lista(base, CAJERO)


def test_cartera_vencida(base):
    mov(base, "2026-02-17", 8000, credito=True, cliente="Cliente Uno")      # 31 dias: vencido
    mov(base, "2026-02-18", 6000, credito=True, cliente="Cliente Uno")      # 30 dias justos: aun no
    mov(base, "2026-01-05", 5000, credito=True)                             # sin cliente: no
    mov(base, "2026-01-05", 5000, credito=True, cliente="Cliente Dos", cobrado_en="2026-02-01")
    mov(base, "2026-01-05", 5000, credito=True, cliente="Cliente Dos", anulado=1)
    c = lista(base)["cartera_vencida"]
    assert c == {"clave": "cartera_vencida", "nivel": "media",
                 "titulo": "Cobrar los créditos vencidos de Cliente Uno",
                 "detalle": f"Debe {pesos(8000)} en 1 crédito con más de 30 días; el más antiguo es del martes 17 de febrero.",
                 "cantidad": 1, "valor": 8000, "enlace": c["enlace"], "texto_enlace": "Cobrar"}
    uno = base.execute("SELECT id FROM terceros WHERE nombre = 'Cliente Uno'").fetchone()[0]
    assert c["enlace"] == f"/cartera?cliente={uno}"
    mov(base, "2025-12-01", 70000, credito=True, cliente="Cliente Tres", importado=True)   # la cartera mira todo
    c = lista(base)["cartera_vencida"]
    assert c["titulo"] == "Cobrar a 2 clientes con créditos de más de 30 días" and c["cantidad"] == 2
    assert c["detalle"] == f"Deben {pesos(78000)} en 2 créditos; el más antiguo es del lunes 1 de diciembre de 2025."
    assert c["enlace"] == "/cartera" and c["texto_enlace"] == "Ver cartera" and c["valor"] == 78000
    db.set_config(base, "cartera_plazo_dias", "120")
    assert "cartera_vencida" not in lista(base)
    db.set_config(base, "cartera_plazo_dias", "29")
    assert lista(base)["cartera_vencida"]["valor"] == 84000
    assert "cartera_vencida" not in lista(base, CAJERO)


def test_orden_de_la_lista(base):
    base.execute("UPDATE cuentas SET fecha_saldo_inicial = NULL WHERE clave = 'banco'")
    mov(base, "2026-02-01", 8000, credito=True, cliente="Cliente Uno")
    mov(base, "2026-03-10", 250000, "egreso")
    mov(base, "2026-03-19", 9000, guia="1")
    mov(base, "2026-03-19", 9000, guia="1")
    cerrar(base, "2026-03-10", diferencia=-10000)
    # el cierre del 10 (debía haber $ 0) no cuenta el gasto de ese día: la caja cambió después del cierre
    # (caja_cambio_tras_cierre, de pendientes_caja.py, QA1-cajero-04), justo después de los cuadres con diferencia
    assert list(lista(base)) == ["caja_sin_cerrar", "guias_repetidas", "diferencias_caja", "caja_cambio_tras_cierre",
                                 "cartera_vencida", "gastos_sin_soporte", "cuentas_sin_saldo"]
    assert list(lista(base, CAJERO)) == ["caja_sin_cerrar"]


def test_fechas_sin_cerrar_para_el_tablero(base):
    for dia in ("2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09", "2026-03-10",
                "2026-03-11", "2026-03-12", "2026-03-13", "2026-03-16", "2026-03-17"):
        mov(base, dia)
    fechas = pendientes_base.fechas_sin_cerrar(base, ADMIN, HOY)
    assert fechas == ["2026-03-17", "2026-03-16", "2026-03-13", "2026-03-12", "2026-03-11", "2026-03-10",
                      "2026-03-09", "2026-03-06", "2026-03-05", "2026-03-04"]          # las 10 mas recientes


# ---------------------------------------------------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------------------------------------------------
def _hace(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def test_api_pendientes(admin, cajero, venta, sql):
    sql("UPDATE cuentas SET fecha_saldo_inicial = '2020-01-01'")
    r = admin.get("/api/pendientes")
    assert r.status_code == 200 and r.json() == {"total": 0, "items": []}
    assert admin.get("/api/pendientes/conteo").json() == {"total": 0}

    # el primer uso dejo la fecha de inicio de uso en hoy: lo de antes no cuenta
    assert sql("SELECT valor FROM config WHERE clave = 'fecha_inicio_uso'")[0]["valor"] == date.today().isoformat()
    assert venta(admin, guia="V1", fecha=_hace(2)).status_code == 200
    assert admin.get("/api/pendientes/conteo").json() == {"total": 0}

    assert admin.put("/api/config", json={"fecha_inicio_uso": _hace(10)}).status_code == 200
    assert venta(cajero, guia="V2", fecha=_hace(1)).status_code == 200
    r = admin.get("/api/pendientes").json()
    assert [i["clave"] for i in r["items"]] == ["caja_sin_cerrar"] and r["total"] == 1
    assert r["items"][0]["enlace"] == f"/caja/{_hace(2)}"
    assert cajero.get("/api/pendientes").json() == r
    assert cajero.get("/api/pendientes/conteo").json() == {"total": 1}

    # el tablero (Inicio anterior) toma los dias sin cerrar de la misma revision
    assert admin.get("/api/tablero").json()["dias_sin_cerrar"] == [_hace(1), _hace(2)]


def test_api_pendientes_pide_sesion(app):
    from fastapi.testclient import TestClient

    cliente = TestClient(app)
    assert cliente.get("/api/pendientes").status_code == 401
    assert cliente.get("/api/pendientes/conteo").status_code == 401


def test_primer_uso_no_cambia_una_fecha_de_inicio_ya_puesta(app):
    from fastapi.testclient import TestClient

    c = db.conectar(app.state.settings.db_path)
    try:
        with db.transaccion(c):
            db.set_config(c, "fecha_inicio_uso", "2026-01-15")
    finally:
        c.close()
    r = TestClient(app).post("/primer-uso", data={"negocio": "N", "nombre": "A", "usuario": "admin",
                                                  "clave": CLAVE_ADMIN, "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303
    c = db.conectar(app.state.settings.db_path)
    try:
        assert db.get_config(c, "fecha_inicio_uso") == "2026-01-15"
    finally:
        c.close()
