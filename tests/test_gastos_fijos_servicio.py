"""Gastos fijos (F10), servicio: validacion, estado de cada mes, reconocimiento del pago (palabras, valor, enlace a
mano), aviso de valor distinto, sugerencias desde la historia y lo que ve Pendientes.

Fechas fijas: HOY = viernes 20 de marzo de 2026.
"""
from __future__ import annotations

import pytest

from app import db
from app.services import gastos_fijos as gf
from app.services import pendientes
from app.services.periodos import MesCerrado
from app.util import ErrorValidacion

HOY = "2026-03-20"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}


@pytest.fixture
def base(conn):
    conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (1, 'admin', 'Administradora', "
                 "'x', 'admin')")
    db.set_config(conn, "fecha_inicio_uso", "2025-01-01")
    conn.commit()
    return conn


def _id(conn, tabla: str, clave: str) -> int:
    return conn.execute(f"SELECT id FROM {tabla} WHERE clave = ?", (clave,)).fetchone()[0]


def gasto(conn, fecha: str, valor: int, descripcion: str, *, categoria: str = "servicios_publicos",
          cuenta: str = "efectivo", anulado: int = 0, tipo: str = "egreso") -> int:
    mid = conn.execute(
        """INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, descripcion, anulado, creado_por)
           VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
        (fecha, tipo, _id(conn, "cuentas", cuenta), _id(conn, "categorias", categoria), valor, descripcion,
         anulado)).lastrowid
    conn.commit()
    return mid


def crear(conn, hoy: str = HOY, **datos) -> int:
    datos.setdefault("mes_inicio", "2025-01")           # sin primer mes seria el de hoy (marzo de 2026)
    with db.transaccion(conn):
        return gf.crear(conn, datos, 1, hoy=hoy)


def del_mes(conn, anio: int, mes: int, hoy: str = HOY) -> dict[str, dict]:
    return {i["nombre"]: i for i in gf.del_mes(conn, anio, mes, hoy)["items"]}


# ---------------------------------------------------------------------------------------------------------------------
# Validacion
# ---------------------------------------------------------------------------------------------------------------------
def test_validar_limpia_los_datos(base):
    datos = gf.validar(base, {"nombre": "  Energía   eléctrica ", "dia": "15", "valor_aprox": "95.000",
                              "patron": "Energía*, LUZ, luz,  cedenar* ", "excluir": ""}, hoy=HOY)
    assert datos["nombre"] == "Energía eléctrica" and datos["dia"] == 15 and datos["valor_aprox"] == 95000
    assert datos["cada_meses"] == 1 and datos["activo"] == 1
    assert datos["mes_inicio"] == "2026-03"                       # sin primer mes: desde el mes de hoy
    assert datos["patron"] == "energía*, luz, cedenar*" and datos["excluir"] == ""
    assert datos["categoria_id"] is None and datos["cuenta_id"] is None
    datos = gf.validar(base, {"nombre": "Agua", "dia": 5, "cada_meses": 2, "mes_inicio": ""}, hoy=HOY)
    assert datos["mes_inicio"] == "2026-03"
    datos = gf.validar(base, {"nombre": "Agua", "dia": 5, "cada_meses": 2, "mes_inicio": "2026-01-01"}, hoy=HOY)
    assert datos["mes_inicio"] == "2026-01"


@pytest.mark.parametrize("cambio, frase", [
    ({"nombre": "   "}, "nombre"),
    ({"nombre": "x" * 61}, "largo"),
    ({"dia": 0}, "entre 1 y 31"),
    ({"dia": 32}, "entre 1 y 31"),
    ({"dia": "quince"}, "entre 1 y 31"),
    ({"valor_aprox": -5}, "valor"),
    ({"valor_aprox": "mucho"}, "valor"),
    ({"cada_meses": 0}, "entre 1 y 12"),
    ({"cada_meses": 13}, "entre 1 y 12"),
    ({"mes_inicio": "2026-13"}, "primer mes"),
    ({"categoria_id": 99999}, "categoría"),
    ({"cuenta_id": 99999}, "cuenta"),
    ({"patron": "*"}, "palabra"),
    ({"excluir": "x" * 201}, "largo"),
])
def test_validar_rechaza_con_una_frase(base, cambio, frase):
    datos = {"nombre": "Internet", "dia": 10, "valor_aprox": 90000, **cambio}
    with pytest.raises(ErrorValidacion, match=frase):
        gf.validar(base, datos, hoy=HOY)


def test_la_categoria_debe_ser_de_gastos(base):
    with pytest.raises(ErrorValidacion, match="gastos"):
        gf.validar(base, {"nombre": "X", "dia": 1, "categoria_id": _id(base, "categorias", "envios")}, hoy=HOY)


def test_nombre_repetido(base):
    crear(base, nombre="Internet", dia=10)
    with pytest.raises(ErrorValidacion, match="Ya hay un gasto fijo"):
        crear(base, nombre="INTERNET", dia=12)
    gid = base.execute("SELECT id FROM gastos_fijos").fetchone()[0]
    gf.validar(base, {"nombre": "internet", "dia": 12}, gid=gid, hoy=HOY)       # el mismo puede cambiar mayusculas


def test_crear_editar_y_borrar_dejan_bitacora(base):
    gid = crear(base, nombre="Internet", dia=10, valor_aprox=90000)
    with db.transaccion(base):
        gf.editar(base, gid, {"nombre": "Internet oficina", "dia": 12, "valor_aprox": 94000}, 1, hoy=HOY)
    with db.transaccion(base):       # guardar sin cambiar nada no llena el Historial de renglones vacíos
        gf.editar(base, gid, {"nombre": "Internet oficina", "dia": 12, "valor_aprox": 94000}, 1, hoy=HOY)
    mid = gasto(base, "2026-03-12", 94000, "pago internet")
    with db.transaccion(base):
        gf.enlazar(base, gid, mid, 1)
    with db.transaccion(base):
        gf.borrar(base, gid, 1)
    assert base.execute("SELECT gasto_fijo_id FROM movimientos WHERE id = ?", (mid,)).fetchone()[0] is None
    acciones = [tuple(f) for f in base.execute("SELECT accion, entidad FROM bitacora ORDER BY id")]
    assert acciones == [("crear", "gasto_fijo"), ("editar", "gasto_fijo"), ("enlazar_gasto_fijo", "movimiento"),
                        ("borrar", "gasto_fijo")]
    with pytest.raises(gf.NoExiste):
        gf.editar(base, gid, {"nombre": "X", "dia": 1}, 1, hoy=HOY)


# ---------------------------------------------------------------------------------------------------------------------
# Estado del mes
# ---------------------------------------------------------------------------------------------------------------------
def test_pagado_pendiente_y_vencido(base):
    crear(base, nombre="Energía", dia=15, valor_aprox=100000, patron="energia*, luz")
    mid = gasto(base, "2026-03-14", 98000, "Pago energía marzo")
    marzo = del_mes(base, 2026, 3)["Energía"]
    assert marzo["estado"] == "pagado" and marzo["vence"] == "2026-03-15" and marzo["dias_atraso"] == 0
    assert marzo["pagado"] == {"fecha": "2026-03-14", "valor": 98000, "movimiento_id": mid}
    abril = del_mes(base, 2026, 4, hoy="2026-04-10")["Energía"]
    assert abril["estado"] == "pendiente" and abril["pagado"] is None and abril["dias_atraso"] == 0
    abril = del_mes(base, 2026, 4, hoy="2026-04-19")["Energía"]
    assert abril["estado"] == "vencido" and abril["dias_atraso"] == 4
    assert del_mes(base, 2026, 4, hoy="2026-04-15")["Energía"]["estado"] == "pendiente"     # el dia que vence


def test_contrato_del_mes_para_informes(base):
    crear(base, nombre="Energía", dia=15, valor_aprox=100000, patron="luz")
    crear(base, nombre="Agua", dia=5, valor_aprox=60000, cada_meses=2, mes_inicio="2026-02", patron="agua")
    pausado = crear(base, nombre="Arriendo viejo", dia=1, valor_aprox=900000)
    base.execute("UPDATE gastos_fijos SET activo = 0 WHERE id = ?", (pausado,))
    gasto(base, "2026-03-16", 101000, "PAGO LUZ")
    r = gf.del_mes(base, 2026, 3, HOY)
    assert set(r) == {"items", "total_aprox", "total_pagado"}
    assert [i["nombre"] for i in r["items"]] == ["Energía", "Agua"]    # primero los que tocan; sin los pausados
    for i in r["items"]:
        assert set(i) == {"id", "nombre", "dia", "valor_aprox", "estado", "pagado", "vence", "dias_atraso"}
    agua = r["items"][1]
    assert agua["estado"] == "no_aplica" and agua["vence"] is None and agua["pagado"] is None
    assert r["total_aprox"] == 100000 and r["total_pagado"] == 101000              # lo que no aplica no suma


def test_dia_31_es_el_ultimo_dia_del_mes(base):
    crear(base, nombre="Arriendo", dia=31, valor_aprox=800000)
    assert del_mes(base, 2026, 2)["Arriendo"]["vence"] == "2026-02-28"
    assert del_mes(base, 2026, 4, hoy="2026-04-01")["Arriendo"]["vence"] == "2026-04-30"


def test_cada_dos_meses(base):
    crear(base, nombre="Agua", dia=5, cada_meses=2, mes_inicio="2026-01")
    assert del_mes(base, 2026, 1)["Agua"]["estado"] == "vencido"
    assert del_mes(base, 2026, 2)["Agua"]["estado"] == "no_aplica"
    assert del_mes(base, 2026, 3)["Agua"]["estado"] == "vencido"
    assert del_mes(base, 2025, 12)["Agua"]["estado"] == "no_aplica"        # antes del primer mes


def test_antes_del_primer_mes_no_cuenta_como_vencido(base):
    crear(base, nombre="Internet", dia=10, valor_aprox=90000, patron="internet*", mes_inicio="2026-03")
    gasto(base, "2026-01-11", 90000, "pago internet enero")
    assert del_mes(base, 2026, 2)["Internet"]["estado"] == "no_aplica"
    assert del_mes(base, 2026, 1)["Internet"]["estado"] == "pagado"          # pero si se pago, se ve
    assert del_mes(base, 2026, 3)["Internet"]["estado"] == "vencido"


# ---------------------------------------------------------------------------------------------------------------------
# Reconocer el pago
# ---------------------------------------------------------------------------------------------------------------------
def test_reconoce_por_palabras_sin_las_de_excluir_y_con_un_valor_parecido(base):
    crear(base, nombre="Agua", dia=20, valor_aprox=88000, patron="agua, acueducto*", excluir="bolsa*")
    gasto(base, "2026-03-03", 3000, "agua en bolsa", categoria="cafeteria")
    gasto(base, "2026-03-04", 2500, "agua", categoria="cafeteria")               # valor muy distinto: no es el recibo
    gasto(base, "2026-03-05", 88000, "agua", anulado=1)                         # anulado: no cuenta
    assert del_mes(base, 2026, 3)["Agua"]["estado"] == "pendiente"
    mid = gasto(base, "2026-03-18", 91000, "Pago recibo ACUEDUCTO")
    assert del_mes(base, 2026, 3)["Agua"]["pagado"]["movimiento_id"] == mid


def test_sin_valor_aproximado_cualquier_valor_sirve(base):
    crear(base, nombre="Agua", dia=20, patron="acueducto*")
    gasto(base, "2026-03-18", 5000, "acueducto")
    assert del_mes(base, 2026, 3)["Agua"]["estado"] == "pagado"


def test_dos_gastos_con_las_mismas_palabras_se_reparten_por_valor(base):
    crear(base, nombre="Internet oficina", dia=13, valor_aprox=94000, patron="internet*")
    crear(base, nombre="Internet casa", dia=22, valor_aprox=62500, patron="internet*")
    casa = gasto(base, "2026-03-12", 62500, "pago internet")
    oficina = gasto(base, "2026-03-13", 94000, "pago internet")
    mes = del_mes(base, 2026, 3)
    assert mes["Internet oficina"]["pagado"]["movimiento_id"] == oficina
    assert mes["Internet casa"]["pagado"]["movimiento_id"] == casa


def test_el_enlace_a_mano_gana_y_no_se_repite(base):
    energia = crear(base, nombre="Energía", dia=15, valor_aprox=100000, patron="luz")
    otro = crear(base, nombre="Celular", dia=15, valor_aprox=100000, patron="pago*")
    a_mano = gasto(base, "2026-03-02", 99000, "pago Cedenar")                  # no dice «luz»
    gasto(base, "2026-03-15", 100000, "pago luz")
    with db.transaccion(base):
        gf.enlazar(base, energia, a_mano, 1)
    mes = del_mes(base, 2026, 3)
    assert mes["Energía"]["pagado"]["movimiento_id"] == a_mano
    # el pago enlazado no lo toma otro gasto fijo, aunque sus palabras coincidan
    assert mes["Celular"]["pagado"]["movimiento_id"] != a_mano
    with db.transaccion(base):
        gf.soltar(base, energia, a_mano, 1)
    assert del_mes(base, 2026, 3)["Energía"]["pagado"]["movimiento_id"] != a_mano
    assert otro


def test_enlazar_revisa_el_movimiento_y_el_mes(base):
    gid = crear(base, nombre="Energía", dia=15)
    ingreso = gasto(base, "2026-03-02", 9000, "venta", categoria="envios", tipo="ingreso")
    anulado = gasto(base, "2026-03-02", 9000, "luz", anulado=1)
    for mid, frase in ((ingreso, "gasto"), (anulado, "anulado"), (999999, "no existe")):
        with pytest.raises(ErrorValidacion, match=frase), db.transaccion(base):
            gf.enlazar(base, gid, mid, 1)
    viejo = gasto(base, "2026-01-15", 99000, "luz enero")
    base.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 1)")
    base.commit()
    with pytest.raises(MesCerrado), db.transaccion(base):
        gf.enlazar(base, gid, viejo, 1)
    with pytest.raises(gf.NoExiste), db.transaccion(base):
        gf.enlazar(base, 999999, viejo, 1)


def test_aviso_si_el_valor_se_aparta_mas_de_20_por_ciento(base):
    crear(base, nombre="Energía", dia=15, valor_aprox=100000, patron="luz")
    crear(base, nombre="Internet", dia=10, valor_aprox=90000, patron="internet*")
    gasto(base, "2026-03-14", 130000, "pago luz")
    gasto(base, "2026-03-09", 99000, "pago internet")
    lista = {g["nombre"]: g for g in gf.listar(base, 2026, 3, HOY)}
    assert lista["Energía"]["mes"]["distinto"] == 30
    assert lista["Internet"]["mes"]["distinto"] is None                  # 10 %: dentro de lo normal
    assert lista["Energía"]["mes"]["pagado"]["por"] == "palabras"


def test_candidatos_para_enlazar(base):
    gid = crear(base, nombre="Energía", dia=15, valor_aprox=100000)
    cerca = gasto(base, "2026-03-15", 99000, "Cedenar")
    lejos = gasto(base, "2026-03-02", 5000, "tinto", categoria="cafeteria")
    gasto(base, "2026-04-02", 99000, "abril")                                   # otro mes
    lista = gf.candidatos(base, gid, 2026, 3)
    assert [c["id"] for c in lista] == [cerca, lejos]                           # el valor mas parecido primero
    assert [c["id"] for c in gf.candidatos(base, gid, 2026, 3, "tin")] == [lejos]


# ---------------------------------------------------------------------------------------------------------------------
# Sugerencias desde la historia
# ---------------------------------------------------------------------------------------------------------------------
def _historia(conn):
    for mes, luz, dia in (("2025-10", 82000, 18), ("2025-11", 79000, 19), ("2025-12", 85000, 17),
                          ("2026-01", 80500, 18), ("2026-02", 81000, 20)):
        gasto(conn, f"{mes}-{dia:02d}", luz, f"PAGO LUZ {dia}45")
        gasto(conn, f"{mes}-13", 94000, "pago internet oficina")
        gasto(conn, f"{mes}-22", 62500, "pago internet bachue")
        for d in (2, 3, 4, 9, 10):
            gasto(conn, f"{mes}-{d:02d}", 3000 + d * 100, "cafeteria", categoria="cafeteria")
        gasto(conn, f"{mes}-25", 500000, "envio dinero a la propietaria", categoria="propietaria")
    gasto(conn, "2026-01-05", 120000, "pago contador")                          # una sola vez


def test_sugerencias_desde_la_historia(base):
    _historia(base)
    sugerencias = {s["nombre"]: s for s in gf.sugerencias(base, HOY)}
    assert set(sugerencias) == {"Energía", "Internet", "Internet bachue"}
    luz = sugerencias["Energía"]
    assert luz["dia"] == 18 and luz["valor_aprox"] == 81000 and luz["meses"] == 5 and luz["cada_meses"] == 1
    assert luz["patron"] == "energia*, luz, cedenar*, electricidad"
    assert luz["categoria_id"] == _id(base, "categorias", "servicios_publicos")
    assert luz["ultimo"] == {"fecha": "2026-02-20", "valor": 81000} and luz["reciente"] is True
    assert sugerencias["Internet"]["patron"] == "internet*, intenet*, wifi"
    assert sugerencias["Internet"]["excluir"] == "bachue"
    assert sugerencias["Internet bachue"]["patron"] == "bachue" and sugerencias["Internet bachue"]["valor_aprox"] == 62500
    # la que ya es gasto fijo no se vuelve a sugerir
    crear(base, nombre="Luz", dia=18, patron="luz")
    assert "Energía" not in {s["nombre"] for s in gf.sugerencias(base, HOY)}


def test_sugerencias_que_empiezan_igual(base):
    """Dos pagos distintos con la misma primera palabra: cada uno con su nombre, sin repetir la palabra que lo distingue
    ni numerarlo, y siempre la misma palabra (no depende del orden de un conjunto)."""
    for mes in ("2025-10", "2025-11", "2025-12", "2026-01", "2026-02"):
        gasto(base, f"{mes}-22", 47600, "1781 despachos colon aranzu")
        gasto(base, f"{mes}-08", 22800, "1774 despachos terminal caja")
    sugerencias = {s["nombre"]: s for s in gf.sugerencias(base, HOY)}
    assert set(sugerencias) == {"Despachos colon", "Despachos terminal"}
    assert sugerencias["Despachos terminal"]["patron"] == "terminal"
    assert sugerencias["Despachos colon"]["patron"] == "despachos*"
    assert sugerencias["Despachos colon"]["excluir"] == "terminal"


def test_sugerencia_sin_palabra_propia_no_se_numera_si_ya_se_distingue(base):
    """Sin una palabra que la distinga de la otra, toma el nombre de su último pago; el número queda solo si se repite."""
    for mes in ("2025-10", "2025-11", "2025-12", "2026-01", "2026-02"):
        gasto(base, f"{mes}-22", 47600, "despachos colon")
    for n, mes in enumerate(("2025-10", "2025-11", "2025-12", "2026-01", "2026-02")):
        gasto(base, f"{mes}-08", 22800, ("despachos terminal norte", "despachos sur", "despachos centro",
                                         "despachos oriente", "despachos terminal")[n])
    nombres = {s["nombre"] for s in gf.sugerencias(base, HOY)}
    assert nombres == {"Despachos colon", "Despachos terminal"}


def test_sin_historia_no_hay_sugerencias(base):
    assert gf.sugerencias(base, HOY) == []


def test_sugerencia_de_un_recibo_que_cambia_de_valor(base):
    """La energía cambia con el consumo (de 60.000 a 105.000, como en los datos de la oficina): es un solo gasto fijo
    con todos sus meses y el valor del medio, no uno con la mitad de los meses y el valor más bajo (que después avisaría
    «se pagó N % más» casi todos los meses)."""
    for mes, valor, dia in (("2025-08", 105110, 18), ("2025-09", 64820, 20), ("2025-10", 77300, 20),
                            ("2025-11", 85240, 16), ("2025-12", 65400, 20), ("2026-01", 60000, 19),
                            ("2026-02", 83860, 19)):
        gasto(base, f"{mes}-{dia:02d}", valor, "pago luz")
    sugerencias = gf.sugerencias(base, HOY)
    assert [s["nombre"] for s in sugerencias] == ["Energía"]
    luz = sugerencias[0]
    assert luz["meses"] == 7 and luz["valor_aprox"] == 77300 and luz["dia"] == 19 and luz["cada_meses"] == 1
    assert luz["mes_inicio"] == "2025-08"


def test_sugerencia_de_un_recibo_de_cada_dos_meses(base):
    """El agua llega cada dos meses (F10): la sugerencia lo dice y empieza en el mes del último pago, para que los meses
    sin recibo no salgan como atrasados. Un pago de todos los meses al que le falta un mes sigue siendo de cada mes."""
    for fecha, valor in (("2025-04-21", 88500), ("2025-06-20", 91000), ("2025-08-25", 72000), ("2025-10-20", 82000),
                         ("2025-12-19", 85000), ("2026-02-20", 79000)):
        gasto(base, fecha, valor, "pago agua")
    # como en los datos de la oficina: un gasto que dice «agua» y no es el recibo, en un mes que sí tuvo recibo
    gasto(base, "2025-06-26", 58000, "compra chelines adornos agua")
    for mes in ("2025-09", "2025-10", "2025-12", "2026-01", "2026-02"):             # noviembre no se registró
        gasto(base, f"{mes}-13", 94000, "pago internet oficina")
    sugerencias = {s["nombre"]: s for s in gf.sugerencias(base, HOY)}
    agua = sugerencias["Agua"]
    assert agua["cada_meses"] == 2 and agua["mes_inicio"] == "2025-04" and agua["meses"] == 6
    assert agua["valor_aprox"] == 82000
    assert sugerencias["Internet"]["cada_meses"] == 1
    with db.transaccion(base):
        gf.crear_varios(base, [agua], 1, hoy=HOY)
    assert del_mes(base, 2026, 3)["Agua"]["estado"] == "no_aplica"                 # marzo no toca: no está atrasado
    assert del_mes(base, 2026, 2)["Agua"]["estado"] == "pagado"
    assert del_mes(base, 2026, 4, hoy="2026-04-02")["Agua"]["estado"] == "pendiente"


def test_la_sugerencia_reconoce_los_pagos_que_la_forman(base):
    """Las palabras con que se agrupó la historia son las mismas con que el gasto fijo reconoce el pago: si se sugirió
    con «pago intenet» (mal escrito) o «electricidad», ese mes no puede quedar como atrasado al agregarlo."""
    meses = ((2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2))
    for (anio, mes), internet, luz in zip(meses, ("pago internet oficina", "PAGO INTENET OFICINA", "pago internet",
                                                  "pago intenet", "pago internet"),
                                          ("pago luz", "pago electricidad", "PAGO ENERGIA ELECTRICA", "pago cedenar",
                                           "pago luz")):
        gasto(base, f"{anio}-{mes:02d}-13", 94000, internet)
        gasto(base, f"{anio}-{mes:02d}-18", 80000, luz)
    sugerencias = gf.sugerencias(base, HOY)
    assert {s["nombre"] for s in sugerencias} == {"Internet", "Energía"}
    with db.transaccion(base):
        gf.crear_varios(base, sugerencias, 1, hoy=HOY)
    for anio, mes in meses:
        estado = del_mes(base, anio, mes)
        assert estado["Internet"]["estado"] == "pagado", (anio, mes)
        assert estado["Energía"]["estado"] == "pagado", (anio, mes)


def test_palabras_que_solo_empiezan_como_un_servicio(base):
    """«Gastos varios» no es el gas ni la «aguapanela» es el agua: un servicio conocido se reconoce por su palabra
    completa (la que después usa el gasto fijo), no por cualquier palabra que empiece igual."""
    for mes in ("2025-10", "2025-11", "2025-12", "2026-01", "2026-02"):
        gasto(base, f"{mes}-05", 10000, "GASTOS VARIOS", categoria="otros_gastos")
        gasto(base, f"{mes}-07", 2500, "aguapanela", categoria="cafeteria")
    nombres = {s["nombre"] for s in gf.sugerencias(base, HOY)}
    assert "Gas" not in nombres and "Agua" not in nombres


def test_no_sugiere_lo_que_solo_parece_mensual(base):
    """Los despachos se pagan varias veces por semana y por muchos valores; a una persona se le paga por trabajos
    sueltos. Entre tantos pagos siempre hay un valor que cae una vez al mes, pero no es un gasto fijo: la lista de
    sugerencias debe quedar corta (F10), con los recibos de verdad."""
    for i, mes in enumerate(("2025-09", "2025-10", "2025-11", "2025-12", "2026-01", "2026-02")):
        for dia in (2, 9, 16, 23):
            gasto(base, f"{mes}-{dia:02d}", 4000, "despacho ipiales", categoria="despachos")
        for dia in (5, 19):
            gasto(base, f"{mes}-{dia:02d}", 12000, "despacho bogota", categoria="despachos")
        gasto(base, f"{mes}-{3 + 4 * i:02d}", 48000, "despacho terminal cajas", categoria="despachos")
        gasto(base, f"{mes}-{6 + 3 * i:02d}", 30000, "pago mauricio", categoria="personal")
        gasto(base, f"{mes}-12", 8000, "pago mauricio", categoria="personal")
        gasto(base, f"{mes}-20", 10000, "pago mauricio", categoria="personal")
        gasto(base, f"{mes}-13", 94000, "pago internet oficina")
    assert [s["nombre"] for s in gf.sugerencias(base, HOY)] == ["Internet"]


def test_una_palabra_cualquiera_pide_mas_historia_que_un_recibo(base):
    """Un recibo conocido (el arriendo) se sugiere con 3 meses. Una palabra cualquiera necesita 4 meses o más y pagarse
    alrededor del mismo día: la contraentrega se paga cuando llega un envío, no un día fijo, y 3 compras de minutos
    pueden ser casualidad."""
    for mes in ("2025-12", "2026-01", "2026-02"):
        gasto(base, f"{mes}-05", 800000, "pago arriendo local")
        gasto(base, f"{mes}-12", 8500, "compra minutos oficina")
    for fecha in ("2025-10-21", "2025-11-12", "2025-12-21", "2026-01-04", "2026-02-18"):
        gasto(base, fecha, 14300, "contraentrega bogota", categoria="otros_gastos")
    assert [s["nombre"] for s in gf.sugerencias(base, HOY)] == ["Arriendo"]


# ---------------------------------------------------------------------------------------------------------------------
# Pendientes
# ---------------------------------------------------------------------------------------------------------------------
def _pendientes(conn, hoy: str) -> dict[str, dict]:
    return {i["titulo"]: i for i in pendientes.calcular(conn, ADMIN, hoy)["items"]
            if i["clave"].startswith("gastos_fijos")}


def test_pendientes_de_gastos_fijos(base):
    desde = {"mes_inicio": "2026-03"}                                             # febrero no cuenta
    energia = crear(base, nombre="Energía", dia=23, valor_aprox=100000, patron="luz", **desde)
    crear(base, nombre="Internet", dia=16, valor_aprox=90000, patron="internet*", **desde)
    crear(base, nombre="Arriendo", dia=20, valor_aprox=800000, patron="arriendo*", **desde)
    crear(base, nombre="Agua", dia=21, valor_aprox=60000, patron="agua", **desde)
    crear(base, nombre="Celular", dia=30, valor_aprox=30000, patron="celular", **desde)   # falta mucho: aun no
    crear(base, nombre="Gas", dia=19, valor_aprox=30000, patron="gas", **desde)
    gasto(base, "2026-03-18", 31000, "pago gas")                                  # pagado: no se avisa
    items = _pendientes(base, HOY)
    assert set(items) == {"Energía: vence en 3 días", "Internet: atrasado 4 días", "Arriendo: vence hoy",
                          "Agua: vence mañana"}
    assert items["Internet: atrasado 4 días"]["nivel"] == "alta"
    assert items["Energía: vence en 3 días"]["nivel"] == "media"
    # el enlace abre Gastos fijos en el mes del aviso, con ese gasto fijo señalado
    assert items["Energía: vence en 3 días"]["enlace"] == f"/configuracion/gastos-fijos?mes=2026-03&gasto={energia}"
    assert items["Energía: vence en 3 días"]["valor"] == 100000
    assert "Internet: atrasado 1 día" in _pendientes(base, "2026-03-17")
    # nada para el cajero
    assert not [i for i in pendientes.calcular(base, {**ADMIN, "id": 2, "rol": "cajero"}, HOY)["items"]
                if i["clave"].startswith("gastos_fijos")]


def test_pendientes_miran_desde_el_inicio_de_uso_y_el_mes_anterior(base):
    crear(base, nombre="Internet", dia=28, valor_aprox=90000, patron="internet*", mes_inicio="2026-03")
    assert _pendientes(base, "2026-03-20") == {}                                # faltan 8 dias: aun no se avisa
    items = _pendientes(base, "2026-04-02")                                     # el de marzo sigue sin pagar
    assert "Internet: atrasado 5 días" in items
    assert items["Internet: atrasado 5 días"]["enlace"].startswith("/configuracion/gastos-fijos?mes=2026-03&")
    db.set_config(base, "fecha_inicio_uso", "2026-04-01")
    base.commit()
    assert "Internet: atrasado 5 días" not in _pendientes(base, "2026-04-02")


def test_pendiente_por_un_pago_muy_distinto(base):
    crear(base, nombre="Energía", dia=15, valor_aprox=100000, patron="luz")
    gasto(base, "2026-03-16", 140000, "pago luz")
    items = _pendientes(base, HOY)
    assert "Energía: se pagó 40 % más de lo habitual" in items
    assert items["Energía: se pagó 40 % más de lo habitual"]["nivel"] == "baja"
    assert items["Energía: se pagó 40 % más de lo habitual"]["enlace"].startswith(
        "/configuracion/gastos-fijos?mes=2026-03&gasto=")
    assert "Energía: se pagó 40 % más de lo habitual" not in _pendientes(base, "2026-03-30")   # ya pasaron 7 dias
