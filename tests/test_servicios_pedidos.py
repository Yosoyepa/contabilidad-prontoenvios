"""Pedidos de otras áreas a Servicios compartidos (PE-22 a PE-26 de la revisión de integración).

PE-22  Pendientes: las fechas de las frases con palabras («del martes 17 de febrero», «de hoy») y «Poner el saldo
       inicial» lleva de una vez al cuadro de los saldos iniciales (/cuentas?saldos=partida).
PE-23  El 423 del día cerrado (deps.py) dice el día con palabras: «La caja del martes 10 de marzo ya está cerrada…».
PE-24  El 404 de un archivo para importar que ya no está: «El archivo ya no está guardado en el programa…».
PE-25  Al arrancar se limpia datos/temp aunque la copia automática esté apagada.
PE-26  normalizar_fecha(…, mostrar_valor=False): el mensaje sin la fecha cruda ni comillas rectas (Configuración).
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import claves_config, db
from app.services import pendientes
from app.services.pendientes import texto_dia
from app.util import ErrorValidacion, hoy_local, normalizar_fecha, pesos
from app.web import deps, subidas

HOY = "2026-03-20"                     # viernes
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}


# ---------------------------------------------------------------------------------------------------------------------
# PE-22 · Pendientes
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def base(conn):
    """Base nueva con la administradora, fecha de inicio de uso 1 de febrero y saldos iniciales puestos."""
    conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (1, 'admin', 'Administradora', "
                 "'x', 'admin')")
    db.set_config(conn, "fecha_inicio_uso", "2026-02-01")
    conn.execute("UPDATE cuentas SET fecha_saldo_inicial = '2026-01-01'")
    conn.commit()
    return conn


def _id(conn, tabla: str, clave: str) -> int:
    return conn.execute(f"SELECT id FROM {tabla} WHERE clave = ?", (clave,)).fetchone()[0]


def _venta(conn, fecha: str, valor: int = 9000, *, guia: str | None = None, credito: bool = False,
           cliente: str | None = None) -> int:
    tercero = None
    if cliente:
        fila = conn.execute("SELECT id FROM terceros WHERE nombre = ?", (cliente,)).fetchone()
        tercero = fila[0] if fila else conn.execute(
            "INSERT INTO terceros(nombre, nombre_norm) VALUES (?, ?)", (cliente, cliente.upper())).lastrowid
    mid = conn.execute(
        """INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, es_credito, guia, tercero_id, origen,
                                   creado_por)
           VALUES (?, 'ingreso', ?, ?, ?, ?, ?, ?, 'manual', 1)""",
        (fecha, None if credito else _id(conn, "cuentas", "efectivo"), _id(conn, "categorias", "envios"), valor,
         1 if credito else 0, guia, tercero)).lastrowid
    conn.commit()
    return mid


def _lista(conn, hoy: str = HOY) -> dict[str, dict]:
    return {i["clave"]: i for i in pendientes.calcular(conn, ADMIN, hoy)["items"]}


def test_cartera_vencida_dice_el_credito_mas_antiguo_con_palabras(base):
    _venta(base, "2026-02-17", 8000, credito=True, cliente="Cliente Uno")       # 31 días: vencido
    c = _lista(base)["cartera_vencida"]
    assert c["titulo"] == "Cobrar los créditos vencidos de Cliente Uno"
    assert c["detalle"] == (f"Debe {pesos(8000)} en 1 crédito con más de 30 días; el más antiguo es del "
                            "martes 17 de febrero.")
    _venta(base, "2025-12-01", 70000, credito=True, cliente="Cliente Tres")    # de otro año: con el año
    c = _lista(base)["cartera_vencida"]
    assert c["titulo"] == "Cobrar a 2 clientes con créditos de más de 30 días"
    assert c["detalle"] == (f"Deben {pesos(78000)} en 2 créditos; el más antiguo es del lunes 1 de diciembre "
                            "de 2025.")
    assert "/" not in c["detalle"].replace(pesos(78000), "")


def test_guia_repetida_dice_los_dias_con_palabras(base):
    _venta(base, "2026-03-16", guia="700100")
    _venta(base, "2026-03-19", guia="700100")
    g = _lista(base)["guias_repetidas"]
    assert g["titulo"] == "Revisar la guía 700100: está registrada 2 veces"
    assert g["detalle"] == f"Ventas del lunes 16 de marzo y del jueves 19 de marzo por {pesos(18000)} en total."


def test_guia_repetida_hoy_y_otro_anio(base):
    _venta(base, "2025-11-03", guia="700500")                                  # lunes, del año anterior
    _venta(base, HOY, guia="700500")
    g = _lista(base)["guias_repetidas"]
    assert g["detalle"] == f"Ventas del lunes 3 de noviembre de 2025 y de hoy por {pesos(18000)} en total."


def test_guia_repetida_el_mismo_dia_no_repite_la_fecha(base):
    _venta(base, "2026-03-19", guia="700600")
    _venta(base, "2026-03-19", guia="700600")
    _venta(base, "2026-03-19", guia="700600")
    g = _lista(base)["guias_repetidas"]
    assert g["titulo"] == "Revisar la guía 700600: está registrada 3 veces"
    assert g["detalle"] == f"Ventas del jueves 19 de marzo por {pesos(27000)} en total."
    _venta(base, HOY, guia="700700")
    _venta(base, HOY, guia="700700")
    detalles = [i["detalle"] for i in pendientes.calcular(base, ADMIN, HOY)["items"] if i["clave"] == "guias_repetidas"]
    assert detalles == ["En los últimos 7 días: 700700 y 700600."]


def test_guia_repetida_solo_hoy(base):
    _venta(base, HOY, guia="700800")
    _venta(base, HOY, guia="700800")
    assert _lista(base)["guias_repetidas"]["detalle"] == f"Ventas de hoy por {pesos(18000)} en total."


def test_poner_el_saldo_inicial_lleva_al_cuadro_de_los_saldos(base):
    base.execute("UPDATE cuentas SET fecha_saldo_inicial = NULL WHERE clave = 'banco'")
    c = _lista(base)["cuentas_sin_saldo"]
    assert c["titulo"] == "Poner el saldo inicial de Banco Caja Social"
    assert c["enlace"] == "/cuentas?saldos=partida" and c["texto_enlace"] == "Poner saldo"
    base.execute("UPDATE cuentas SET fecha_saldo_inicial = NULL")
    c = _lista(base)["cuentas_sin_saldo"]
    assert c["titulo"] == "Poner el saldo inicial de 4 cuentas"
    assert c["enlace"] == "/cuentas?saldos=partida" and c["texto_enlace"] == "Poner saldos"


def test_el_enlace_de_los_saldos_abre_bancos_y_nequi(admin):
    r = admin.get("/cuentas?saldos=partida")
    assert r.status_code == 200
    enlaces = {i["clave"]: i["enlace"] for i in admin.get("/api/pendientes").json()["items"]}
    assert enlaces.get("cuentas_sin_saldo") == "/cuentas?saldos=partida"


# ---------------------------------------------------------------------------------------------------------------------
# PE-23 · 423 del día cerrado
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("hoy, esperado", [
    ("2026-12-07", "La caja del martes 10 de marzo ya está cerrada. Pida a la administradora que la reabra."),
    ("2026-03-10", "La caja de hoy ya está cerrada. Pida a la administradora que la reabra."),
    ("2027-01-05", "La caja del martes 10 de marzo de 2026 ya está cerrada. Pida a la administradora que la reabra."),
])
def test_frase_del_dia_cerrado(conn, monkeypatch, hoy, esperado):
    conn.execute("INSERT INTO cierres(fecha, cerrado) VALUES ('2026-03-10', 1)")
    conn.commit()
    monkeypatch.setattr(deps, "hoy_local", lambda: hoy)
    with pytest.raises(HTTPException) as info:
        deps.verificar_dia_abierto(conn, "2026-03-10", CAJERO)
    assert info.value.status_code == 423
    assert info.value.detail == esperado
    assert info.value.datos == {"cerrado": "dia", "fecha": "2026-03-10"}
    assert deps.verificar_dia_abierto(conn, "2026-03-10", ADMIN) == "2026-03-10"   # la administradora sí puede


def test_cuerpo_del_423_del_dia_cerrado(admin, cajero, venta):
    assert venta(admin, guia="G1").status_code == 200
    assert cajero.post("/api/caja/2026-03-10/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 200
    r = venta(cajero, guia="G2")
    assert r.status_code == 423
    frase = (f"La caja del {texto_dia('2026-03-10', hoy_local())} ya está cerrada. Pida a la administradora que la "
             "reabra.")
    assert r.json() == {"detail": frase, "mensaje": frase, "cerrado": "dia", "fecha": "2026-03-10"}
    assert "/" not in frase


def test_cuerpo_del_423_de_la_caja_de_hoy(admin, cajero, venta):
    hoy = hoy_local()
    assert venta(admin, guia="G1", fecha=hoy).status_code == 200
    assert cajero.post(f"/api/caja/{hoy}/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 200
    r = venta(cajero, guia="G2", fecha=hoy)
    assert r.status_code == 423
    assert r.json()["detail"] == "La caja de hoy ya está cerrada. Pida a la administradora que la reabra."


# ---------------------------------------------------------------------------------------------------------------------
# PE-24 · archivo para importar que ya no está
# ---------------------------------------------------------------------------------------------------------------------
FRASE_ARCHIVO = "El archivo ya no está guardado en el programa. Vuelva a elegirlo."


def test_ruta_token_de_un_archivo_que_ya_no_esta(app):
    for malo in ("nada/archivo.xlsx", "../contabilidad.db"):
        with pytest.raises(HTTPException) as info:
            subidas.ruta_token(app.state.settings, malo)
        assert info.value.status_code == 404 and info.value.detail == FRASE_ARCHIVO


def test_vista_previa_de_un_archivo_que_ya_no_esta(admin):
    r = admin.post("/api/importar/vista-previa", json={"token": "nada/archivo.xlsx", "opciones": {}})
    assert r.status_code == 404
    assert r.json()["detail"] == FRASE_ARCHIVO


# ---------------------------------------------------------------------------------------------------------------------
# PE-25 · datos/temp al arrancar
# ---------------------------------------------------------------------------------------------------------------------
def _copia_automatica(app, valor: str) -> None:
    conn = db.conectar(app.state.settings.db_path)
    try:
        with conn:
            db.set_config(conn, "respaldo_automatico", valor)
    finally:
        conn.close()


@pytest.mark.parametrize("automatica", ["no", "si"])
def test_al_arrancar_se_limpia_temp(app, admin, automatica):
    # con `admin` la base ya tiene su administradora: una base sin personas (primer uso sin terminar) no se copia
    s = app.state.settings
    _copia_automatica(app, automatica)
    s.temp_dir.mkdir(parents=True, exist_ok=True)
    propios = [s.temp_dir / "paquete_20261207_010101_abc.db", s.temp_dir / "respaldo_completo_20261207_010101.zip",
               s.temp_dir / "revisar_0123456789ab.db"]
    for p in propios:
        p.write_bytes(b"x")
    ajeno = s.temp_dir / "otra_cosa.txt"
    ajeno.write_bytes(b"x")
    with TestClient(app):
        pass
    assert [p.name for p in propios if p.exists()] == []
    assert ajeno.exists()                                   # lo que no es de las copias (y es reciente) se queda
    copias = list(s.respaldos_dir.glob("contabilidad_*.db"))
    assert len(copias) == (1 if automatica == "si" else 0)  # la casilla de la copia automática se sigue respetando


# ---------------------------------------------------------------------------------------------------------------------
# PE-26 · mensajes de fecha sin el valor crudo
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("valor, esperado", [
    ("2026-02-30", "La fecha de inicio de uso no es válida: ese día no existe en el calendario."),
    ("07/12/2026", "La fecha de inicio de uso no es válida. Use el formato del calendario."),
    ("2026-03-10T25:00", "La fecha de inicio de uso no es válida. Use el formato del calendario."),
    ("1899-12-31", "La fecha de inicio de uso no es válida: revise el año (debe estar entre 2000 y 2099)."),
])
def test_normalizar_fecha_sin_mostrar_el_valor(valor, esperado):
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha(valor, "fecha de inicio de uso", mostrar_valor=False)
    assert str(info.value) == esperado
    with pytest.raises(ErrorValidacion) as info:
        claves_config.normalizar("fecha_inicio_uso", valor)
    assert str(info.value) == esperado


def test_normalizar_fecha_por_defecto_muestra_el_valor():
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha("2026-02-30")
    assert str(info.value) == 'La fecha "2026-02-30" no es válida: ese día no existe en el calendario.'
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha("", "fecha de inicio de uso", mostrar_valor=False)
    assert str(info.value) == "Escriba la fecha de inicio de uso."
    assert normalizar_fecha(" 2026-03-10 ", mostrar_valor=False) == "2026-03-10"


def test_configuracion_responde_la_frase_sin_la_fecha_cruda(admin):
    r = admin.put("/api/config", json={"fecha_inicio_uso": "2026-02-30"})
    assert r.status_code == 400
    assert r.json()["detail"] == "La fecha de inicio de uso no es válida: ese día no existe en el calendario."
    r = admin.put("/api/config", json={"fecha_inicio_uso": "2026-02-28"})
    assert r.status_code == 200
    assert admin.get("/api/config").json()["fecha_inicio_uso"] == "2026-02-28"
