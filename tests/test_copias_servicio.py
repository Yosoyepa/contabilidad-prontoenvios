"""Copias de seguridad (F02; SER-08, API-10, API-11, CF9): app/services/respaldo.py sin servidor web."""
from __future__ import annotations

import sqlite3
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import db
from app.config import Settings
from app.services import respaldo


# ---------------------------------------------------------------- preparación
@pytest.fixture
def ajustes(tmp_path):
    s = Settings(data_dir=tmp_path / "datos", abrir_navegador=False)
    s.ensure_dirs()
    db.inicializar(s.db_path, s.respaldos_dir)
    conn = db.conectar(s.db_path)
    try:
        with db.transaccion(conn):
            conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('ana', 'Ana', 'x', 'admin')")
            db.bitacora(conn, 1, "primer_uso", "usuario", 1, None)
    finally:
        conn.close()
    yield s
    respaldo.esperar_segunda_copia(s, 10)


def _movimientos(s: Settings, n: int, fecha: str = "2026-12-05", valor: int = 1000) -> None:
    conn = db.conectar(s.db_path)
    try:
        with db.transaccion(conn):
            cuenta = db.escalar(conn, "SELECT id FROM cuentas ORDER BY id LIMIT 1")
            for i in range(n):
                mid = conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES (?, 'ingreso', ?, ?)",
                                   (fecha, cuenta, valor + i)).lastrowid
                db.bitacora(conn, 1, "crear", "movimiento", mid, f"ingreso {valor + i} {fecha}")
    finally:
        conn.close()


def _contar(ruta: Path, tabla: str = "movimientos") -> int:
    c = sqlite3.connect(str(ruta))
    try:
        return c.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
    finally:
        c.close()


def _falsa(carpeta: Path, momento: datetime, motivo: str = "automatico", valida: bool = True) -> Path:
    """Archivo con nombre de copia (cabecera de SQLite si es válida; sin abrirla)."""
    p = carpeta / f"contabilidad_{momento:%Y%m%d_%H%M%S}_{motivo}.db"
    p.write_bytes((respaldo.CABECERA_SQLITE if valida else b"basura") + b"\0" * 600)
    return p


# ---------------------------------------------------------------- hacer una copia
def test_copia_completa_revisada_y_en_un_solo_archivo(ajustes):
    _movimientos(ajustes, 3)
    p = respaldo.crear(ajustes, "manual", externa=False)
    assert respaldo.NOMBRE.fullmatch(p.name) and p.name.endswith("_manual.db")
    assert _contar(p) == 3
    c = sqlite3.connect(str(p))
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    c.close()
    assert not list(ajustes.respaldos_dir.glob("*.tmp")) and not Path(f"{p}-wal").exists()
    info = respaldo.listar(ajustes)[0]
    assert info["nombre"] == p.name and info["valida"] and info["motivo"] == "manual"
    assert info["motivo_texto"] == "Hecha a mano" and {"tamano", "fecha", "fecha_hora"} <= set(info)


def test_copia_fallida_no_cuenta_y_queda_en_la_bitacora(ajustes, monkeypatch):
    """SER-08: antes la copia se escribía directo con su nombre; si fallaba a medias quedaba una «copia» que contaba."""
    def falla(origen, destino):
        Path(destino).write_bytes(b"a medias")
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(respaldo, "_volcar", falla)
    with pytest.raises(respaldo.ErrorCopia) as e:
        respaldo.crear(ajustes, "automatico")
    assert "No se pudo guardar la copia" in str(e.value)
    assert list(ajustes.respaldos_dir.iterdir()) == []            # ni la copia a medias ni el .tmp
    conn = db.conectar(ajustes.db_path)
    fila = db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'copia_fallida'")
    conn.close()
    assert fila and fila["detalle"].startswith("copia automática:") and fila["usuario_id"] is None


def test_ultima_cuenta_cualquier_copia_y_la_valida_ignora_las_vacias(ajustes):
    vacia = ajustes.respaldos_dir / "contabilidad_20991231_235959_manual.db"
    vacia.write_bytes(b"")
    assert respaldo.ultima(ajustes) is not None                  # el pie de la pantalla la sigue viendo
    assert respaldo.mas_reciente(ajustes) is None                # pero no es una copia que sirva
    assert respaldo.listar(ajustes)[0]["valida"] is False


def test_automatico_no_se_salta_por_una_copia_vacia(ajustes):
    (ajustes.respaldos_dir / f"contabilidad_{datetime.now():%Y%m%d_%H%M%S}_automatico.db").write_bytes(b"")
    p = respaldo.automatico_si_corresponde(ajustes)
    assert p is not None and _contar(p, "usuarios") == 1
    assert respaldo.automatico_si_corresponde(ajustes) is None    # ya hay una válida reciente


def test_automatico_no_copia_la_base_del_primer_uso(tmp_path):
    """Al abrir con la carpeta vacía (primer uso), la base no tiene personas: no se copia (antes quedaba una copia
    vacía «de hoy» y la primera copia de verdad esperaba 20 horas)."""
    s = Settings(data_dir=tmp_path / "nueva", abrir_navegador=False)
    s.ensure_dirs()
    db.inicializar(s.db_path, s.respaldos_dir)
    assert respaldo.automatico_si_corresponde(s) is None
    assert list(s.respaldos_dir.iterdir()) == []
    conn = db.conectar(s.db_path)
    with db.transaccion(conn):
        conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('ana', 'Ana', 'x', 'admin')")
    conn.close()
    p = respaldo.automatico_si_corresponde(s)                     # terminado el primer uso, sí
    assert p is not None and _contar(p, "usuarios") == 1
    respaldo.esperar_segunda_copia(s, 10)


def test_copia_tras_cierre_nunca_lanza_y_respeta_la_casilla(ajustes, tmp_path):
    p = respaldo.copia_tras_cierre(ajustes)
    assert p is not None and p.name.endswith("_cierre.db")
    conn = db.conectar(ajustes.db_path)
    with db.transaccion(conn):
        db.set_config(conn, "respaldo_automatico", "no")
    conn.close()
    assert respaldo.copia_tras_cierre(ajustes) is None
    sin_datos = Settings(data_dir=tmp_path / "otra", abrir_navegador=False)
    assert respaldo.copia_tras_cierre(sin_datos) is None          # sin base: no lanza


# ---------------------------------------------------------------- rotación
def test_rotacion_guarda_referencias_y_nunca_las_de_antes(ajustes, monkeypatch):
    ahora = datetime(2026, 12, 7, 9, 0, 0)
    monkeypatch.setattr(respaldo, "_reloj", lambda: ahora)
    carpeta = ajustes.respaldos_dir
    for d in range(0, 400):
        _falsa(carpeta, ahora - timedelta(days=d, hours=1))
        _falsa(carpeta, ahora - timedelta(days=d, hours=5), "cierre")
    viejas_actualizar = [_falsa(carpeta, ahora - timedelta(days=d), "antes-de-actualizar") for d in (90, 300, 500)]
    vieja_restaurar = _falsa(carpeta, ahora - timedelta(days=200, minutes=3), "antes-de-restaurar")
    referencia = _falsa(carpeta, ahora - timedelta(days=700), "manual")
    ajena = carpeta / "contabilidad_copia_de_juan.db"
    ajena.write_bytes(b"x")
    danada = _falsa(carpeta, ahora - timedelta(days=5, minutes=7), "manual", valida=False)

    respaldo._podar(carpeta)
    quedan = {p.name for p in carpeta.iterdir()}
    for p in viejas_actualizar + [vieja_restaurar, referencia, ajena]:
        assert p.name in quedan, p.name
    assert danada.name not in quedan
    infos = [i for i in respaldo._infos(carpeta) if i["_conocido"]]
    recientes = [i for i in infos if ahora - i["_momento"] < timedelta(days=2)]
    assert len(recientes) == 4                                    # las dos de cada uno de los dos últimos días
    dias = [i for i in infos if timedelta(days=2) <= ahora - i["_momento"] < timedelta(days=14)
            and not i["protegida"]]
    assert len({i["_momento"].date() for i in dias}) == len(dias)  # una por día
    meses = [i for i in infos if ahora - i["_momento"] >= timedelta(days=183) and not i["protegida"]
             and i["nombre"] != referencia.name]
    assert len({(i["_momento"].year, i["_momento"].month) for i in meses}) == len(meses)  # una por mes
    assert len(quedan) < 80


# ---------------------------------------------------------------- descargar todo y datos/temp
def test_paquete_completo_no_deja_copias_ni_en_respaldos_ni_en_temp(ajustes):
    """API-11: antes «Descargar todo» dejaba una copia «paquete» en respaldos."""
    _movimientos(ajustes, 2)
    (ajustes.adjuntos_dir / "2026" / "12").mkdir(parents=True)
    (ajustes.adjuntos_dir / "2026" / "12" / "factura.jpg").write_bytes(b"\xff\xd8foto")
    z = respaldo.paquete_completo(ajustes)
    assert z.parent == ajustes.temp_dir and z.name.startswith("respaldo_completo_")
    with zipfile.ZipFile(z) as archivo:
        nombres = archivo.namelist()
        assert "contabilidad.db" in nombres and "LEAME.txt" in nombres
        assert "adjuntos/2026/12/factura.jpg" in nombres
        assert archivo.read("contabilidad.db").startswith(respaldo.CABECERA_SQLITE)
    assert list(ajustes.respaldos_dir.iterdir()) == []
    assert [p.name for p in ajustes.temp_dir.iterdir()] == [z.name]


def test_limpiar_temp(ajustes):
    t = ajustes.temp_dir
    propio = t / "paquete_20261207_010101_abc.db"
    propio.write_bytes(b"x")
    zip_viejo = t / "respaldo_completo_20261201_010101.zip"
    zip_viejo.write_bytes(b"x")
    ajeno_nuevo = t / "algo_de_otro.txt"
    ajeno_nuevo.write_bytes(b"x")
    ajeno_viejo = t / "viejo.txt"
    ajeno_viejo.write_bytes(b"x")
    hace_dos_dias = time.time() - 2 * 86400
    import os
    os.utime(ajeno_viejo, (hace_dos_dias, hace_dos_dias))
    assert respaldo.limpiar_temp(ajustes) == 1                   # solo lo de más de un día (lo propio es reciente)
    assert respaldo.limpiar_temp(ajustes, al_arrancar=True) == 2  # al arrancar, todo lo propio
    assert [p.name for p in t.iterdir()] == [ajeno_nuevo.name]


# ---------------------------------------------------------------- revisar y comparar
def test_revisar_una_copia_buena_y_las_que_no_sirven(ajustes, tmp_path):
    _movimientos(ajustes, 4, "2026-12-04")
    p = respaldo.crear(ajustes, "manual", externa=False)
    info = respaldo.revisar(ajustes, p)
    assert info["movimientos"] == 4 and info["hasta"] == "2026-12-04" and info["usuarios"] == ["ana"]
    assert not list(ajustes.temp_dir.iterdir())                  # la revisión no deja nada en temp

    texto = tmp_path / "nota.db"
    texto.write_text("no soy una base", encoding="utf-8")
    with pytest.raises(respaldo.ErrorCopia, match="no es una copia"):
        respaldo.revisar(ajustes, texto)

    rota = tmp_path / "rota.db"
    datos = bytearray(p.read_bytes())
    datos[4096:8192] = b"\x55" * 4096                            # una página dañada
    rota.write_bytes(bytes(datos))
    with pytest.raises(respaldo.ErrorCopia, match="dañad"):
        respaldo.revisar(ajustes, rota)

    nueva = tmp_path / "de_una_version_nueva.db"
    nueva.write_bytes(p.read_bytes())
    c = sqlite3.connect(str(nueva))
    c.execute("INSERT INTO migraciones(nombre) VALUES ('m9999_futuro')")
    c.commit()
    c.close()
    with pytest.raises(respaldo.ErrorCopia, match="versión más nueva"):
        respaldo.revisar(ajustes, nueva)

    sin_base = tmp_path / "sin_base.zip"
    with zipfile.ZipFile(sin_base, "w") as z:
        z.writestr("otra_cosa.txt", "hola")
    with pytest.raises(respaldo.ErrorCopia, match="contabilidad.db"):
        respaldo.revisar(ajustes, sin_base)
    assert not list(ajustes.temp_dir.iterdir())


def test_comparar_dice_cuanto_se_perderia(ajustes):
    _movimientos(ajustes, 5, "2026-12-05")
    p = respaldo.crear(ajustes, "manual", externa=False)
    _movimientos(ajustes, 3, "2026-12-06")
    comparacion = respaldo.comparar(ajustes, respaldo.revisar(ajustes, p))
    assert comparacion["mismo_origen"] and comparacion["perdidos"] == 3
    assert comparacion["texto"] == ("La copia llega hasta el 5 de diciembre con 5 movimientos; hoy hay 8 hasta el 6: "
                                    "se perderían 3.")
    assert "Se perderían 3 movimientos registrados después de la copia" in comparacion["perdida"]
    assert len(comparacion["ejemplos"]) == 3 and comparacion["ejemplos"][0]["frase"].startswith("Registró")


def test_comparar_en_singular(ajustes):
    _movimientos(ajustes, 5, "2026-12-05")
    p = respaldo.crear(ajustes, "manual", externa=False)
    _movimientos(ajustes, 1, "2026-12-06")
    comparacion = respaldo.comparar(ajustes, respaldo.revisar(ajustes, p))
    assert comparacion["texto"].endswith(": se perdería 1.")
    assert comparacion["perdida"] == "Se perdería 1 movimiento registrado después de la copia."

    p = respaldo.crear(ajustes, "manual", externa=False)
    conn = db.conectar(ajustes.db_path)
    with db.transaccion(conn):
        db.bitacora(conn, 1, "configurar", "config", None, "nit")
    conn.close()
    comparacion = respaldo.comparar(ajustes, respaldo.revisar(ajustes, p))
    assert comparacion["perdidos"] == 0 and comparacion["cambios"] == 1
    assert comparacion["perdida"] == ("Se perdería 1 cambio hecho después de la copia (correcciones, anulaciones, "
                                      "cierres u otros).")


# ---------------------------------------------------------------- recuperar
def test_recuperar_guarda_antes_el_estado_de_hoy_y_se_puede_deshacer(ajustes):
    _movimientos(ajustes, 5)
    copia = respaldo.crear(ajustes, "manual", externa=False)
    _movimientos(ajustes, 2, "2026-12-06")
    conn = db.conectar(ajustes.db_path)
    with db.transaccion(conn):
        db.set_config(conn, "carpeta_respaldo_externo", r"E:\Copias")
    abierta = db.conectar(ajustes.db_path)                        # otra petición con la base abierta
    assert db.escalar(abierta, "SELECT COUNT(*) FROM movimientos") == 7

    r = respaldo.recuperar(ajustes, copia, usuario={"id": 1, "usuario": "ana", "nombre": "Ana"})
    assert db.escalar(abierta, "SELECT COUNT(*) FROM movimientos") == 5      # la otra conexión ve lo recuperado
    seguridad = ajustes.respaldos_dir / r["seguridad"]
    assert r["seguridad"].endswith("_antes-de-restaurar.db") and _contar(seguridad) == 7
    assert db.get_config(abierta, "carpeta_respaldo_externo") == r"E:\Copias"   # lo de este computador se queda
    b = db.fila(abierta, "SELECT * FROM bitacora WHERE accion = 'recuperar_copia'")
    assert b and b["usuario_id"] == 1 and copia.name in b["detalle"] and r["seguridad"] in b["detalle"]
    assert 1 in r["marcas"]                                       # las sesiones abiertas se anulan
    assert db.escalar(abierta, "PRAGMA integrity_check") == "ok"

    pendiente = respaldo.para_deshacer(ajustes, {"usuario": "ana"})
    assert pendiente and pendiente["nombre"] == r["seguridad"]
    assert respaldo.para_deshacer(ajustes, {"usuario": "otra"}) is None
    respaldo.deshacer(ajustes, r["seguridad"], {"id": 1, "usuario": "ana", "nombre": "Ana"})
    assert db.escalar(abierta, "SELECT COUNT(*) FROM movimientos") == 7
    assert respaldo.para_deshacer(ajustes, {"usuario": "ana"}) is None
    # Al deshacer, la anotación de la recuperación se va con los datos: la nueva dice cuál copia se había puesto
    # (revisión RCO-11)
    ultima = db.fila(abierta, "SELECT detalle FROM bitacora WHERE accion = 'recuperar_copia' ORDER BY id DESC LIMIT 1")
    assert "para deshacer la anterior" in ultima["detalle"]
    assert f"que había puesto {copia.name}" in ultima["detalle"]
    abierta.close()
    conn.close()


def test_recuperar_una_copia_con_otro_tamano_de_pagina(ajustes, tmp_path):
    _movimientos(ajustes, 2)
    rara = tmp_path / "contabilidad_20261201_080000_manual.db"
    fuente = sqlite3.connect(str(ajustes.db_path))
    destino = sqlite3.connect(str(rara))
    destino.execute("PRAGMA page_size = 8192")
    fuente.backup(destino)
    destino.execute("PRAGMA journal_mode = DELETE")
    destino.execute("VACUUM")
    destino.close()
    fuente.close()
    _movimientos(ajustes, 4)
    respaldo.recuperar(ajustes, rara)
    assert _contar(ajustes.db_path) == 2


def _guias(ruta: Path, guia: str) -> int:
    c = sqlite3.connect(str(ruta))
    try:
        return c.execute("SELECT COUNT(*) FROM movimientos WHERE guia = ?", (guia,)).fetchone()[0]
    finally:
        c.close()


def test_lo_que_la_caja_registra_mientras_se_recupera_no_se_pierde(ajustes, monkeypatch):
    """Revisión RCO-01: una venta confirmada mientras se recupera una copia queda en la copia «antes de recuperar
    otra» (y «Deshacer» la trae) o en los datos recuperados; nunca en ninguna de las dos."""
    import threading

    _movimientos(ajustes, 3)
    copia = respaldo.crear(ajustes, "manual", externa=False)
    _movimientos(ajustes, 2, "2026-12-06")
    confirmadas: list[str] = []
    hilos: list[threading.Thread] = []
    volcar = respaldo._volcar

    def la_caja_registra():
        conn = db.conectar(ajustes.db_path)
        try:
            with db.transaccion(conn):
                cuenta = db.escalar(conn, "SELECT id FROM cuentas ORDER BY id LIMIT 1")
                conn.execute("""INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, guia)
                                VALUES ('2026-12-07', 'ingreso', ?, 9999, 'DURANTE')""", (cuenta,))
            confirmadas.append("DURANTE")
        finally:
            conn.close()

    def volcar_y_vender(origen, destino):
        volcar(origen, destino)
        if "antes-de-restaurar" in Path(destino).name and not hilos:
            # justo después de guardar lo de hoy, la caja confirma una venta (otra conexión, otro hilo)
            hilos.append(threading.Thread(target=la_caja_registra))
            hilos[0].start()
            hilos[0].join(0.5)

    monkeypatch.setattr(respaldo, "_volcar", volcar_y_vender)
    r = respaldo.recuperar(ajustes, copia)
    for h in hilos:
        h.join(30)
    assert hilos and confirmadas == ["DURANTE"]
    seguridad = ajustes.respaldos_dir / r["seguridad"]
    assert _guias(seguridad, "DURANTE") + _guias(ajustes.db_path, "DURANTE") == 1
    assert _contar(seguridad) in (5, 6) and _contar(ajustes.db_path) in (3, 4)


def test_si_no_se_puede_guardar_lo_de_hoy_no_se_recupera_nada(ajustes, monkeypatch):
    _movimientos(ajustes, 3)
    copia = respaldo.crear(ajustes, "manual", externa=False)
    _movimientos(ajustes, 2, "2026-12-06")

    copiar = respaldo.shutil.copyfile

    def sin_espacio(origen, destino, *a, **k):
        raise OSError(28, "No space left on device")

    def copiar_sin_espacio(origen, destino, *a, **k):
        if "antes-de-restaurar" in Path(destino).name:
            raise OSError(28, "No space left on device")
        return copiar(origen, destino, *a, **k)

    monkeypatch.setattr(respaldo, "_volcar", sin_espacio)
    monkeypatch.setattr(respaldo.shutil, "copyfile", copiar_sin_espacio)
    inicio = time.perf_counter()
    with pytest.raises(respaldo.ErrorCopia, match="no se cambió nada"):
        respaldo.recuperar(ajustes, copia)
    assert time.perf_counter() - inicio < 5               # sin esperar a que la base se libere
    assert _contar(ajustes.db_path) == 5
    assert not list(ajustes.respaldos_dir.glob("*antes-de-restaurar*"))
    conn = db.conectar(ajustes.db_path)
    try:
        fallas = db.filas(conn, "SELECT detalle FROM bitacora WHERE accion = 'copia_fallida'")
    finally:
        conn.close()
    assert [f["detalle"].split(":")[0] for f in fallas] == ["copia antes de recuperar otra"]
    assert not respaldo._candado_recuperar.locked()


def test_recuperar_desde_el_zip_trae_los_soportes_que_faltan(ajustes, tmp_path):
    _movimientos(ajustes, 1)
    (ajustes.adjuntos_dir / "a").mkdir(parents=True)
    (ajustes.adjuntos_dir / "a" / "uno.pdf").write_bytes(b"%PDF uno")
    paquete = respaldo.paquete_completo(ajustes)
    guardado = tmp_path / "copia.zip"
    guardado.write_bytes(paquete.read_bytes())
    with zipfile.ZipFile(guardado, "a") as z:                     # entradas que no deben salir de adjuntos
        z.writestr("adjuntos/../../fuera.txt", "x")
        z.writestr("adjuntos/b/dos.jpg", "foto")
    (ajustes.adjuntos_dir / "a" / "uno.pdf").write_bytes(b"%PDF cambiado")
    _movimientos(ajustes, 3)
    r = respaldo.recuperar(ajustes, guardado)
    assert _contar(ajustes.db_path) == 1 and r["soportes"] == 1
    assert (ajustes.adjuntos_dir / "b" / "dos.jpg").read_bytes() == b"foto"
    assert (ajustes.adjuntos_dir / "a" / "uno.pdf").read_bytes() == b"%PDF cambiado"     # no reemplaza
    assert not (tmp_path / "fuera.txt").exists() and not (ajustes.data_dir / "fuera.txt").exists()


def test_una_copia_mala_no_toca_los_datos(ajustes, tmp_path):
    _movimientos(ajustes, 3)
    mala = tmp_path / "contabilidad_20261201_080000_manual.db"
    mala.write_bytes(respaldo.CABECERA_SQLITE + b"\x00" * 100)
    with pytest.raises(respaldo.ErrorCopia):
        respaldo.recuperar(ajustes, mala)
    assert _contar(ajustes.db_path) == 3
    assert not list(ajustes.respaldos_dir.glob("*antes-de-restaurar*"))
    assert not respaldo._candado_recuperar.locked()


# ---------------------------------------------------------------- segunda copia
def test_carpeta_externa_se_prueba_escribiendo(ajustes, tmp_path):
    with pytest.raises(respaldo.ErrorCopia, match="No se encuentra"):
        respaldo.validar_carpeta_externa(ajustes, str(tmp_path / "no-existe"))
    with pytest.raises(respaldo.ErrorCopia, match="dentro de los datos"):
        respaldo.validar_carpeta_externa(ajustes, str(ajustes.respaldos_dir))
    with pytest.raises(respaldo.ErrorCopia, match="ruta completa"):
        respaldo.validar_carpeta_externa(ajustes, "Copias")
    memoria = tmp_path / "USB"
    memoria.mkdir()
    assert respaldo.validar_carpeta_externa(ajustes, f'"{memoria}"') == memoria.resolve()
    assert list(memoria.iterdir()) == []                          # el archivo de prueba se borra
    (memoria / "Copias de contabilidad").mkdir()
    assert respaldo.validar_carpeta_externa(ajustes, str(memoria / "Copias de contabilidad")) == memoria.resolve()


def test_segunda_copia_con_soportes_y_sin_lanzar_errores(ajustes, tmp_path):
    assert respaldo.copiar_a_externo(ajustes)["resultado"] == "sin_carpeta"
    memoria = tmp_path / "USB"
    memoria.mkdir()
    conn = db.conectar(ajustes.db_path)
    respaldo.guardar_carpeta_externa(ajustes, conn, str(memoria), 1)
    assert db.fila(conn, "SELECT detalle FROM bitacora WHERE accion = 'carpeta_copias'")["detalle"] == f"«{memoria}»"
    (ajustes.adjuntos_dir / "2026").mkdir(parents=True)
    (ajustes.adjuntos_dir / "2026" / "recibo.png").write_bytes(b"png")
    copia = respaldo.crear(ajustes, "manual", externa=False)
    r = respaldo.copiar_a_externo(ajustes, copia)
    assert r["resultado"] == "ok" and r["soportes"] == 1
    destino = memoria / "Copias de contabilidad"
    assert (destino / copia.name).read_bytes() == copia.read_bytes()
    assert (destino / "soportes" / "2026" / "recibo.png").read_bytes() == b"png"
    assert db.get_config(conn, "respaldo_externo_ultimo")
    assert respaldo.copiar_a_externo(ajustes, copia)["soportes"] == 0     # solo lo nuevo

    # memoria desconectada: no es un error que se anote
    respaldo.guardar_carpeta_externa(ajustes, conn, str(memoria), 1)
    otra = tmp_path / "USB2"
    otra.mkdir()
    respaldo.guardar_carpeta_externa(ajustes, conn, str(otra), 1)
    otra.rmdir()
    assert respaldo.copiar_a_externo(ajustes, copia)["resultado"] == "no_conectada"
    # un error de verdad: no lanza, queda en la bitácora
    otra.write_text("soy un archivo, no una carpeta")
    with db.transaccion(conn):
        db.set_config(conn, "carpeta_respaldo_externo", str(tmp_path))
    (tmp_path / "Copias de contabilidad").write_text("estorbo")
    r = respaldo.copiar_a_externo(ajustes, copia)
    assert r["resultado"] == "error" and "segunda copia" in r["mensaje"]
    fila = db.fila(conn, "SELECT detalle FROM bitacora WHERE accion = 'copia_fallida' ORDER BY id DESC")
    assert fila["detalle"].startswith("segunda copia:")
    conn.close()


def test_la_copia_se_guarda_tambien_afuera_en_segundo_plano(ajustes, tmp_path):
    memoria = tmp_path / "USB"
    memoria.mkdir()
    conn = db.conectar(ajustes.db_path)
    respaldo.guardar_carpeta_externa(ajustes, conn, str(memoria), 1)
    conn.close()
    p = respaldo.crear(ajustes, "manual")
    estado = respaldo.esperar_segunda_copia(ajustes, 20)
    assert estado and estado["estado"] == "listo", estado
    assert (memoria / "Copias de contabilidad" / p.name).is_file()


def test_estado_para_la_pantalla(ajustes, tmp_path):
    conn = db.conectar(ajustes.db_path)
    e = respaldo.estado(ajustes, conn)
    assert e["ultima"] is None and e["externa"] is None and e["automatica"] is True and e["aviso_dias"] == 7
    respaldo.crear(ajustes, "manual", externa=False)
    e = respaldo.estado(ajustes, conn)
    assert e["ultima"]["cuando"].startswith("hoy, ") and e["copias"][0]["motivo_texto"] == "Hecha a mano"
    assert e["paquete"]["tamano"] > 0
    conn.close()


def test_textos_de_tiempo():
    ahora = datetime(2026, 12, 7, 10, 0)
    assert respaldo.cuando(datetime(2026, 12, 7, 8, 2), ahora) == "hoy, 8:02\u00a0a.\u00a0m."
    assert respaldo.cuando(datetime(2026, 12, 6, 18, 15), ahora).startswith("ayer, 6:15")
    assert respaldo.cuando(datetime(2026, 12, 4, 9, 0), ahora) == "hace 3 días"
    assert respaldo.cuando(datetime(2026, 9, 4, 9, 0), ahora) == "el 4 de septiembre"
    assert respaldo.cuando(datetime(2025, 9, 4, 9, 0), ahora) == "el 4 de septiembre de 2025"
