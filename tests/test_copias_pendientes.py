"""Pendientes de las copias de seguridad (app/services/pendientes_copias.py; F02, F03)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app import db
from app.config import Settings
from app.services import pendientes, respaldo

ADMIN = {"id": 1, "usuario": "ana", "nombre": "Ana", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "caja", "nombre": "Caja", "rol": "cajero"}


@pytest.fixture
def ajustes(tmp_path):
    s = Settings(data_dir=tmp_path / "datos", abrir_navegador=False)
    s.ensure_dirs()
    db.inicializar(s.db_path, s.respaldos_dir)
    conn = db.conectar(s.db_path)
    try:
        with db.transaccion(conn):
            conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('ana', 'Ana', 'x', 'admin')")
    finally:
        conn.close()
    yield s
    respaldo.esperar_segunda_copia(s, 10)


def _sql(s, texto, parametros=()):
    conn = db.conectar(s.db_path)
    try:
        with db.transaccion(conn):
            return db.filas(conn, texto, parametros)
    finally:
        conn.close()


def _lineas(s, usuario=ADMIN):
    conn = db.conectar(s.db_path)
    try:
        return {i["clave"]: i for i in pendientes.calcular(conn, usuario)["items"] if i["clave"].startswith("copia_")}
    finally:
        conn.close()


def _movimiento(s):
    conn = db.conectar(s.db_path)
    try:
        with db.transaccion(conn):
            cuenta = db.escalar(conn, "SELECT id FROM cuentas ORDER BY id LIMIT 1")
            mid = conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) "
                               "VALUES ('2026-12-05', 'ingreso', ?, 1000)", (cuenta,)).lastrowid
            db.bitacora(conn, 1, "crear", "movimiento", mid, "ingreso 1000 2026-12-05")
    finally:
        conn.close()


def _envejecer(ruta, dias):
    """La copia, como si se hubiera hecho hace `dias` días (la fecha va en el nombre)."""
    m = respaldo.NOMBRE.fullmatch(ruta.name)
    nueva = ruta.with_name(f"contabilidad_{datetime.now() - timedelta(days=dias):%Y%m%d_%H%M%S}_{m.group(3)}.db")
    ruta.rename(nueva)
    return nueva


def _hace(dias):
    return (datetime.now() - timedelta(days=dias)).strftime("%Y-%m-%d %H:%M:%S")


def test_sin_movimientos_no_se_pide_nada(ajustes):
    assert _lineas(ajustes) == {}


def test_sin_ninguna_copia(ajustes):
    _movimiento(ajustes)
    assert _lineas(ajustes) == {}                             # lo de hoy entra en la próxima copia automática
    _sql(ajustes, "UPDATE bitacora SET fecha_hora = ?", (_hace(3),))
    vieja = _lineas(ajustes)["copia_vieja"]
    assert (vieja["nivel"], vieja["titulo"]) == ("media", "Hacer una copia de seguridad")
    assert vieja["detalle"] == "Todavía no hay ninguna copia de la contabilidad."
    assert (vieja["enlace"], vieja["texto_enlace"]) == ("/configuracion/copias?copiar=1", "Copiar ahora")
    assert _lineas(ajustes, CAJERO) == {}                     # el cajero no ve nada de esto
    _sql(ajustes, "UPDATE config SET valor = 'no' WHERE clave = 'respaldo_automatico'")
    assert _lineas(ajustes)["copia_vieja"]["detalle"] == ("Todavía no hay ninguna copia de la contabilidad. La copia "
                                                          "automática está apagada.")


def test_copia_de_hace_dias_solo_si_hubo_cambios(ajustes):
    _movimiento(ajustes)
    copia = respaldo.crear(ajustes, "manual", externa=False)
    assert "copia_vieja" not in _lineas(ajustes)
    _envejecer(copia, 3)
    _sql(ajustes, "UPDATE bitacora SET fecha_hora = ?", (_hace(4),))
    assert "copia_vieja" not in _lineas(ajustes)              # nada cambió desde la copia
    _movimiento(ajustes)
    assert "copia_vieja" not in _lineas(ajustes)              # el cambio es de ahora: entra en la próxima copia
    _sql(ajustes, "UPDATE bitacora SET fecha_hora = ? WHERE id = (SELECT MAX(id) FROM bitacora)", (_hace(2.5),))
    vieja = _lineas(ajustes)["copia_vieja"]
    assert vieja["detalle"] == "La última es de hace 3 días y desde entonces hubo 1 cambio."
    assert vieja["cantidad"] == 1


def test_invita_a_elegir_la_segunda_copia(ajustes):
    _movimiento(ajustes)
    copia = respaldo.crear(ajustes, "manual", externa=False)
    assert "copia_externa" not in _lineas(ajustes)            # recién empieza
    _envejecer(copia, 8)
    externa = _lineas(ajustes)["copia_externa"]
    assert (externa["nivel"], externa["titulo"]) == ("media", "Elegir dónde guardar la segunda copia")
    assert externa["detalle"].startswith("Hace 8 días que todas las copias están solo en este computador.")
    assert (externa["enlace"], externa["texto_enlace"]) == ("/configuracion/copias", "Elegir")
    _sql(ajustes, "INSERT OR REPLACE INTO config(clave, valor) VALUES ('aviso_respaldo_dias', '0')")
    assert "copia_externa" not in _lineas(ajustes)            # 0 = no avisar


def test_copia_fallida(ajustes):
    _movimiento(ajustes)
    copia = respaldo.crear(ajustes, "manual", externa=False)
    _envejecer(copia, 3)
    _sql(ajustes, "INSERT INTO bitacora(usuario_id, accion, entidad, detalle) VALUES (NULL, 'copia_fallida', 'copia', ?)",
         ("copia automática: no hay espacio suficiente en el disco",))
    lineas = _lineas(ajustes)
    fallida = lineas["copia_fallida"]
    assert fallida["nivel"] == "alta"
    assert fallida["titulo"] == "Revisar la copia de seguridad: la última no se pudo hacer"
    assert fallida["detalle"].startswith("Copia automática (hoy, ")
    assert fallida["detalle"].endswith("): no hay espacio suficiente en el disco.")
    assert "copia_vieja" not in lineas                        # lo dice la de arriba
    # una copia buena después: ya no hay nada que revisar
    respaldo.crear(ajustes, "manual", externa=False)
    assert "copia_fallida" not in _lineas(ajustes)
    # la falla de la segunda copia no es esta línea
    _sql(ajustes, "INSERT INTO bitacora(usuario_id, accion, entidad, detalle) VALUES (NULL, 'copia_fallida', 'copia', ?)",
         ("segunda copia: la memoria o el disco no responde",))
    assert "copia_fallida" not in _lineas(ajustes)


def test_segunda_copia_atrasada(ajustes, tmp_path):
    _movimiento(ajustes)
    respaldo.crear(ajustes, "manual", externa=False)
    memoria = tmp_path / "memoria"
    memoria.mkdir()
    _sql(ajustes, "INSERT OR REPLACE INTO config(clave, valor) VALUES ('carpeta_respaldo_externo', ?)", (str(memoria),))
    _sql(ajustes, "INSERT OR REPLACE INTO config(clave, valor) VALUES ('respaldo_externo_ultimo', ?)", (_hace(2),))
    assert "copia_externa" not in _lineas(ajustes)            # avisa a los 7 días (aviso_respaldo_dias)
    _sql(ajustes, "UPDATE config SET valor = ? WHERE clave = 'respaldo_externo_ultimo'", (_hace(9),))
    externa = _lineas(ajustes)["copia_externa"]
    assert externa["nivel"] == "media"
    assert externa["titulo"] == "Hace 9 días no se guarda una copia fuera de este computador"     # decisión 14
    assert externa["detalle"] == f"La segunda copia va a {memoria}."
    assert (externa["enlace"], externa["texto_enlace"]) == ("/configuracion/copias?copiar=externa", "Copiar ahora")
    assert externa["cantidad"] == 9
    # la memoria no está conectada, y la última vez falló
    memoria.rmdir()
    _sql(ajustes, "INSERT INTO bitacora(usuario_id, accion, entidad, detalle) VALUES (NULL, 'copia_fallida', 'copia', ?)",
         ("segunda copia: Windows no deja escribir ahí",))
    detalle = _lineas(ajustes)["copia_externa"]["detalle"]
    assert detalle == (f"La segunda copia va a {memoria}: conecte la memoria o el disco y haga clic en "
                       "«Copiar ahora». La última vez no se pudo: Windows no deja escribir ahí.")
    # nunca se ha guardado
    _sql(ajustes, "UPDATE config SET valor = '' WHERE clave = 'respaldo_externo_ultimo'")
    assert _lineas(ajustes)["copia_externa"]["titulo"] == "Todavía no se guarda ninguna copia fuera de este computador"
