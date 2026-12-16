"""Migraciones de punta a punta (Integración).

Las de app/migraciones se aplican en orden de nombre sobre:
  (a) una base nueva y vacía;
  (b) una base de la versión anterior (v1) con su historia: la de la variable de entorno CONTABILIDAD_BASE_V1 (una
      carpeta de datos o el archivo .db), copiada a una carpeta temporal (la original no se toca); sin la variable, la
      base v1 de test_migraciones.py, que tiene datos en cada tabla;
  (c) una base que ya estaba en v2 con parte de las migraciones (la abrió una versión anterior de este programa).
Las tres quedan con la misma estructura (sqlite_master), con todo registrado en `migraciones` en orden de nombre, sin
perder datos, y abrirlas otra vez (con db.inicializar o con el programa entero) no cambia nada.

Una base real de la versión anterior puede traer, dentro del CREATE TABLE que guardó SQLite, los comentarios del
schema.sql con que se creó (la de datos_prueba dice «-- manual | escaner | reporte | importacion» en movimientos.origen;
el schema.sql de hoy agrega «| cobro | cierre»). Los comentarios no son estructura y cambiarlos obligaría a reconstruir
la tabla: con (b) la comparación es sin comentarios (_estructura), con (c) es exacta.
"""
from __future__ import annotations

import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from test_migraciones import _esquema, _volcado, crear_base_v1

from app import db, migraciones
from app.config import Settings
from app.main import create_app

NOMBRES_DE_FABRICA = {"recaudo": "Recaudo de cartera (pago de créditos)",
                      "propietaria": "Retiros y envíos a la propietaria"}
NOMBRES_DEL_GLOSARIO = {"recaudo": "Pagos de créditos", "propietaria": "Entregas a la propietaria"}


def _todas() -> list[str]:
    return [db.BASE] + sorted(m.nombre for m in migraciones.descubrir())


def _estructura(ruta: Path) -> list[tuple]:
    """sqlite_master sin los comentarios SQL (-- ...) ni los espacios de más (como test_schema_sql_sigue_siendo_la_linea_base)."""
    return sorted((tipo, nombre, tabla, " ".join(re.sub(r"--[^\n]*", " ", sql or "").split()))
                  for tipo, nombre, tabla, sql in _esquema(ruta))


def _en_orden_de_aplicacion(ruta: Path) -> list[str]:
    with closing(sqlite3.connect(str(ruta))) as c:
        return [r[0] for r in c.execute("SELECT nombre FROM migraciones ORDER BY rowid")]


def _cifras(ruta: Path) -> dict:
    """Lo que no puede cambiar al actualizar: cuantos movimientos, cuanto suman, cierres, clientes, adjuntos."""
    with closing(sqlite3.connect(str(ruta))) as c:
        return {
            "movimientos": c.execute("SELECT COUNT(*), COALESCE(SUM(valor), 0), COALESCE(SUM(anulado), 0) "
                                     "FROM movimientos").fetchone(),
            "por_tipo": c.execute("SELECT tipo, COUNT(*), SUM(valor) FROM movimientos GROUP BY tipo ORDER BY tipo")
                         .fetchall(),
            "cierres": c.execute("SELECT COUNT(*), COALESCE(SUM(base_inicial), 0) FROM cierres").fetchone(),
            "terceros": c.execute("SELECT COUNT(*) FROM terceros").fetchone(),
            "adjuntos": c.execute("SELECT COUNT(*) FROM adjuntos").fetchone(),
            "usuarios": c.execute("SELECT COUNT(*) FROM usuarios").fetchone(),
        }


def _sana(ruta: Path) -> None:
    with closing(db.conectar(ruta)) as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.revisar_migraciones(c)["pendientes"] == []
        assert db.get_config(c, "schema_version") == str(db.version_esquema())


def _abrir_otra_vez_no_cambia_nada(ruta: Path, respaldos: Path) -> None:
    """db.inicializar y el programa entero (create_app) sobre una base al día: nadie escribe en ella ni hace copias."""
    copias = sorted(p.name for p in respaldos.glob("*")) if respaldos.exists() else []
    antes = _volcado(ruta)
    with closing(sqlite3.connect(str(ruta))) as observador:
        version = observador.execute("PRAGMA data_version").fetchone()[0]
        db.inicializar(ruta, carpeta_respaldos=respaldos)
        assert observador.execute("PRAGMA data_version").fetchone()[0] == version
    assert _volcado(ruta) == antes
    assert (sorted(p.name for p in respaldos.glob("*")) if respaldos.exists() else []) == copias


# ---------------------------------------------------------------------------------------------------------------------
# Las tres bases
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def base_nueva(tmp_path) -> Path:
    ruta = tmp_path / "a" / "contabilidad.db"
    ruta.parent.mkdir()
    db.inicializar(ruta)
    return ruta


def _base_v1_de_origen() -> Path | None:
    valor = os.environ.get("CONTABILIDAD_BASE_V1", "").strip()
    if not valor:
        return None
    origen = Path(valor)
    origen = origen / "contabilidad.db" if origen.is_dir() else origen
    if not origen.is_file():
        pytest.fail(f"CONTABILIDAD_BASE_V1 no lleva a una base: {origen}")
    return origen


_VECINOS_ANTES: dict[Path, list[str]] = {}     # lo que había junto a la base original antes de copiarla


@pytest.fixture
def base_v1(tmp_path) -> Path:
    """La copia (nunca la original) de una base v1 con historia, todavía sin actualizar."""
    ruta = tmp_path / "b" / "contabilidad.db"
    ruta.parent.mkdir()
    origen = _base_v1_de_origen()
    if origen is None:
        return crear_base_v1(ruta)
    # Sin -wal al lado (nadie la tiene abierta), immutable: SQLite no crea -shm ni -wal junto a la original. Con -wal,
    # solo lectura: la copia trae también lo que está en el -wal
    modo = "mode=ro" if Path(f"{origen}-wal").exists() else "mode=ro&immutable=1"
    _VECINOS_ANTES[origen.resolve()] = sorted(p.name for p in origen.parent.iterdir())
    with closing(sqlite3.connect(f"{origen.resolve().as_uri()}?{modo}", uri=True)) as leer, \
            closing(sqlite3.connect(str(ruta))) as c:
        leer.backup(c)                       # copia coherente aunque la original tenga su -wal
    return ruta


def test_a_base_nueva(base_nueva):
    assert _en_orden_de_aplicacion(base_nueva) == _todas()
    _sana(base_nueva)
    _abrir_otra_vez_no_cambia_nada(base_nueva, base_nueva.parent / "copias")


def test_b_base_v1_con_historia(base_v1, base_nueva):
    with closing(sqlite3.connect(str(base_v1))) as c:
        assert "migraciones" not in {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        nombres_antes = dict(c.execute("SELECT clave, nombre FROM categorias WHERE clave IN ('recaudo', 'propietaria')"))
    cifras = _cifras(base_v1)
    respaldos = base_v1.parent / "copias"

    db.inicializar(base_v1, carpeta_respaldos=respaldos)

    assert _en_orden_de_aplicacion(base_v1) == _todas()
    _sana(base_v1)
    assert _cifras(base_v1) == cifras                                   # no se perdió ni cambió nada
    assert len(list(respaldos.glob("*antes-de-actualizar*"))) == 1     # y quedó la copia de antes
    assert _estructura(base_v1) == _estructura(base_nueva)              # (a) y (b): la misma estructura
    with closing(sqlite3.connect(str(base_v1))) as c:
        despues = dict(c.execute("SELECT clave, nombre FROM categorias WHERE clave IN ('recaudo', 'propietaria')"))
    for clave, antes in nombres_antes.items():                           # m0015: solo los nombres de fábrica
        esperado = NOMBRES_DEL_GLOSARIO[clave] if antes == NOMBRES_DE_FABRICA[clave] else antes
        assert despues[clave] == esperado, clave
    _abrir_otra_vez_no_cambia_nada(base_v1, respaldos)


def test_c_base_ya_v2_con_parte_de_las_migraciones(tmp_path, base_nueva, monkeypatch):
    reales = sorted(migraciones.descubrir(), key=lambda m: m.nombre)
    assert len(reales) >= 2 and reales[0].nombre == "m0002_base_v2"
    (tmp_path / "c").mkdir()
    ruta = crear_base_v1(tmp_path / "c" / "contabilidad.db")
    respaldos = ruta.parent / "copias"
    monkeypatch.setattr(migraciones, "descubrir", lambda: list(reales[:1]))     # la versión que solo traía m0002
    db.inicializar(ruta, carpeta_respaldos=respaldos)
    assert _en_orden_de_aplicacion(ruta) == [db.BASE, "m0002_base_v2"]
    cifras = _cifras(ruta)
    monkeypatch.setattr(migraciones, "descubrir", lambda: list(reales))          # esta versión

    db.inicializar(ruta, carpeta_respaldos=respaldos)

    assert _en_orden_de_aplicacion(ruta) == _todas()
    _sana(ruta)
    assert _cifras(ruta) == cifras
    assert len(list(respaldos.glob("*antes-de-actualizar*"))) == 2     # una copia antes de cada actualización
    assert _esquema(ruta) == _esquema(base_nueva)                       # (a) y (c): la misma estructura
    _abrir_otra_vez_no_cambia_nada(ruta, respaldos)


def test_el_programa_entero_abre_dos_veces_sin_cambiar_nada(base_v1):
    """create_app (lo que hace run.py al arrancar) sobre la carpeta de datos con la base v1: la actualiza la primera
    vez; la segunda no escribe nada en la base."""
    datos = base_v1.parent
    create_app(Settings(data_dir=datos, abrir_navegador=False))
    assert _en_orden_de_aplicacion(base_v1) == _todas()
    _sana(base_v1)
    antes = _volcado(base_v1)
    with closing(sqlite3.connect(str(base_v1))) as observador:
        version = observador.execute("PRAGMA data_version").fetchone()[0]
        create_app(Settings(data_dir=datos, abrir_navegador=False))
        assert observador.execute("PRAGMA data_version").fetchone()[0] == version
    assert _volcado(base_v1) == antes


def test_la_base_original_no_se_toca(base_v1):
    """La base de CONTABILIDAD_BASE_V1 se lee en modo de solo lectura y se copia: su archivo queda igual, y junto a
    ella no aparece ningún archivo nuevo (-shm ni -wal)."""
    origen = _base_v1_de_origen()
    if origen is None:
        pytest.skip("sin CONTABILIDAD_BASE_V1: la base v1 se arma en la carpeta temporal")
    assert base_v1.resolve() != origen.resolve()
    estado = origen.stat()
    db.inicializar(base_v1, carpeta_respaldos=base_v1.parent / "copias")
    assert (origen.stat().st_size, origen.stat().st_mtime_ns) == (estado.st_size, estado.st_mtime_ns)
    antes = _VECINOS_ANTES[origen.resolve()]
    if f"{origen.name}-wal" not in antes:      # copiada sin abrirla para escribir: no deja -shm ni -wal al lado
        assert sorted(p.name for p in origen.parent.iterdir()) == antes
