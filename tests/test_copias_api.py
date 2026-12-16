"""Copias de seguridad por la API (F02; API-10, API-11, CF9): estado, «Copiar ahora», segunda copia, descargas, revisar
y recuperar con la contraseña, deshacer y recuperar desde un archivo (solo desde este computador)."""
from __future__ import annotations

import io
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.services import respaldo

CLAVE_ADMIN = "prueba-admin-123"
DIA = "2026-03-10"


@pytest.fixture(autouse=True)
def _sin_trabajos_pendientes(app):
    yield
    respaldo.esperar_segunda_copia(app.state.settings, 30)


def _ajustes(app):
    return app.state.settings


def _acciones(sql, accion):
    return sql("SELECT * FROM bitacora WHERE accion = ? ORDER BY id", (accion,))


def _cuantos(sql):
    return sql("SELECT COUNT(*) AS n FROM movimientos")[0]["n"]


def _local(app, cliente):
    """El mismo navegador, pero como si la petición viniera de este computador (127.0.0.1)."""
    return TestClient(app, client=("127.0.0.1", 50124), cookies=cliente.cookies)


def _base_ajena(ruta: Path, usuario: str = "otra") -> Path:
    """Copia de otros datos: otra base con su propia administradora (id 1) y un movimiento."""
    db.inicializar(ruta)
    conn = db.conectar(ruta)
    try:
        with db.transaccion(conn):
            conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES (?, 'Otra', 'x', 'admin')",
                         (usuario,))
            # otra instalación empezó otro día: su bitácora arranca con otra fecha y hora
            conn.execute("""INSERT INTO bitacora(fecha_hora, usuario_id, accion, entidad, entidad_id)
                            VALUES ('2025-01-02 08:00:00', 1, 'primer_uso', 'usuario', 1)""")
            cuenta = db.escalar(conn, "SELECT id FROM cuentas ORDER BY id LIMIT 1")
            conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES ('2025-01-02', 'ingreso', ?, 5000)",
                         (cuenta,))
    finally:
        conn.close()
    return ruta


# ---------------------------------------------------------------------------------------------------------------------
def test_solo_la_administradora(cajero):
    for metodo, url in (("get", "/api/copias"), ("post", "/api/copias"), ("post", "/api/copias/externa"),
                        ("put", "/api/copias/carpeta-externa"), ("delete", "/api/copias/carpeta-externa"),
                        ("get", "/api/copias/paquete"), ("post", "/api/copias/deshacer"),
                        ("get", "/api/copias/contabilidad_20260101_080000_manual.db/resumen")):
        if metodo in ("post", "put"):
            r = getattr(cajero, metodo)(url, json={})
        else:
            r = getattr(cajero, metodo)(url)
        assert r.status_code == 403, (url, r.status_code, r.text)


def test_copiar_ahora_y_estado(admin, sql, app):
    e = admin.get("/api/copias").json()
    assert e["externa"] is None and e["automatica"] is True and e["desde_este_computador"] is False
    assert e["fallo"] is None and e["deshacer"] is None
    r = admin.post("/api/copias")
    assert r.status_code == 200, r.text
    nombre = r.json()["nombre"]
    assert respaldo.NOMBRE.fullmatch(nombre) and "_manual" in nombre
    e = r.json()["estado"]
    assert e["ultima"]["nombre"] == nombre and e["ultima"]["cuando"].startswith("hoy, ")
    assert e["ultima"]["motivo_texto"] == "Hecha a mano"
    assert e["copias"][0]["nombre"] == nombre and e["copias"][0]["valida"]
    assert e["paquete"]["tamano"] > 0
    assert [f["detalle"] for f in _acciones(sql, "copia_manual")] == [nombre]
    # el historial lo cuenta con la persona
    item = admin.get("/api/historial", params={"tema": "copias"}).json()["items"][0]
    assert item["frase"] == "Hizo una copia de seguridad." and item["usuario"] == "Administradora"
    # desde este computador, la pantalla puede ofrecer «Recuperar desde un archivo»
    assert _local(app, admin).get("/api/copias").json()["desde_este_computador"] is True
    # lo que dice cuando la copia no está: «copia de seguridad» (decisión 9)
    r = admin.get("/api/copias/contabilidad_no_existe.db/descargar")
    assert r.status_code == 404 and r.json()["detail"] == "No se encontró esa copia de seguridad. Actualice la página."


def test_segunda_copia_en_otra_carpeta(admin, sql, app, tmp_path):
    s = _ajustes(app)
    r = admin.post("/api/copias/externa")
    assert r.status_code == 400 and r.json()["detail"] == "Primero elija dónde guardar la segunda copia."
    for mala, frase in (("copias", "ruta completa"), (str(s.respaldos_dir), "dentro de los datos"),
                        (str(tmp_path / "no-existe"), "No se encuentra")):
        r = admin.put("/api/copias/carpeta-externa", json={"ruta": mala})
        assert r.status_code == 400, (mala, r.text)
        assert frase in r.json()["detail"], (mala, r.json()["detail"])
    memoria = tmp_path / "memoria"
    memoria.mkdir()
    memoria = memoria.resolve()
    r = admin.put("/api/copias/carpeta-externa", json={"ruta": str(memoria)})
    assert r.status_code == 200, r.text
    assert r.json()["estado"]["externa"]["carpeta"] == str(memoria)
    trabajo = respaldo.esperar_segunda_copia(s, 30)
    assert trabajo and trabajo["estado"] == "listo", trabajo
    copias = list((memoria / respaldo.CARPETA_EXTERNA).glob("contabilidad_*.db"))
    assert len(copias) == 1
    assert not list(memoria.glob(".prueba-contabilidad-*"))           # el archivo de prueba no queda
    e = admin.get("/api/copias").json()["externa"]
    assert e["conectada"] and e["dias"] == 0 and e["cuando"].startswith("hoy, ") and e["fallo"] is None
    # «Copiar ahora» también deja la segunda copia
    admin.post("/api/copias")
    respaldo.esperar_segunda_copia(s, 30)
    assert len(list((memoria / respaldo.CARPETA_EXTERNA).glob("contabilidad_*.db"))) == 2
    r = admin.post("/api/copias/externa")
    assert r.status_code == 200
    respaldo.esperar_segunda_copia(s, 30)
    # dejar de guardarla
    r = admin.delete("/api/copias/carpeta-externa")
    assert r.status_code == 200 and r.json()["estado"]["externa"] is None
    detalles = [f["detalle"] for f in _acciones(sql, "carpeta_copias")]
    assert detalles == [f"«{memoria}»", f"sin segunda copia (antes «{memoria}»)"]
    frases = [i["frase"] for i in admin.get("/api/historial", params={"tema": "copias"}).json()["items"]]
    assert f"Eligió dónde guardar la segunda copia: {memoria}." in frases
    assert f"Dejó de guardar la segunda copia (estaba en {memoria})." in frases


def test_descargas(admin, sql, app):
    s = _ajustes(app)
    nombre = admin.post("/api/copias").json()["nombre"]
    (s.adjuntos_dir / "2026").mkdir(parents=True, exist_ok=True)
    (s.adjuntos_dir / "2026" / "factura.pdf").write_bytes(b"%PDF-1.4 prueba")
    r = admin.get(f"/api/copias/{nombre}/descargar")
    assert r.status_code == 200 and r.content.startswith(respaldo.CABECERA_SQLITE)
    assert nombre in r.headers["content-disposition"]
    assert [f["detalle"] for f in _acciones(sql, "descargar_copia")] == [nombre]
    r = admin.get("/api/copias/contabilidad_20200101_080000_manual.db/descargar")
    assert r.status_code == 404 and r.json()["detail"] == "No se encontró esa copia de seguridad. Actualice la página."
    assert admin.get("/api/copias/..%5Ccontabilidad.db/descargar").status_code == 404
    # «Descargar todo»: datos y soportes; en datos/temp no queda nada (API-11)
    r = admin.get("/api/copias/paquete")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "contabilidad-completa-" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        nombres = set(z.namelist())
        assert {"contabilidad.db", "LEAME.txt", "adjuntos/2026/factura.pdf"} <= nombres
        assert z.read("contabilidad.db").startswith(respaldo.CABECERA_SQLITE)
    assert [p.name for p in s.temp_dir.iterdir()] == []
    assert len(_acciones(sql, "descargar_paquete")) == 1


def test_recuperar_con_la_contrasena_y_deshacer(admin, cajero, sql, app, venta):
    s = _ajustes(app)
    assert venta(admin, guia="700000000001").status_code == 200
    nombre = admin.post("/api/copias").json()["nombre"]
    venta(admin, guia="700000000002")
    venta(admin, guia="700000000003")
    assert _cuantos(sql) == 3
    r = admin.get(f"/api/copias/{nombre}/resumen")
    assert r.status_code == 200, r.text
    resumen = r.json()
    assert "huella" not in resumen["copia"] and resumen["copia"]["movimientos"] == 1
    c = resumen["comparacion"]
    assert c["mismo_origen"] and c["perdidos"] == 2
    assert c["texto"] == ("La copia llega hasta el 10 de marzo con 1 movimiento; hoy hay 3 hasta el 10: "
                          "se perderían 2.")
    assert c["perdida"].startswith("Se perderían 2 movimientos registrados después de la copia")
    assert any("700000000003" in e["frase"] for e in c["ejemplos"])
    # contraseña equivocada: no cambia nada y queda en la bitácora
    r = admin.post(f"/api/copias/{nombre}/recuperar", json={"clave": "otra-cosa"})
    assert r.status_code == 400 and r.json()["detail"] == "La contraseña no es correcta."
    assert _cuantos(sql) == 3
    assert [f["detalle"] for f in _acciones(sql, "clave_equivocada")] == ["al recuperar una copia de seguridad"]
    # sin contraseña: se pide, sin contarlo como intento fallido ni anotarlo (revisión RCO-04)
    r = admin.post(f"/api/copias/{nombre}/recuperar", json={"clave": ""})
    assert r.status_code == 400 and r.json()["detail"] == "Escriba su contraseña para confirmar."
    assert len(_acciones(sql, "clave_equivocada")) == 1
    # con la contraseña: vuelve a como estaba en la copia; la administradora sigue adentro, el cajero no
    r = admin.post(f"/api/copias/{nombre}/recuperar", json={"clave": CLAVE_ADMIN})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["ok"] and datos["sesion"] is True and datos["copia"]["movimientos"] == 1
    assert datos["seguridad"] and "antes-de-restaurar" in datos["seguridad"]
    assert datos["deshacer"]["nombre"] == datos["seguridad"]
    assert _cuantos(sql) == 1
    assert admin.get("/api/copias").status_code == 200
    assert cajero.get("/api/catalogos").status_code == 401
    rec = _acciones(sql, "recuperar_copia")
    assert len(rec) == 1 and rec[0]["detalle"].startswith(f"{nombre}: 1 movimientos hasta el {DIA}")
    seguridad = [c for c in admin.get("/api/copias").json()["copias"] if c["nombre"] == datos["seguridad"]][0]
    assert seguridad["protegida"] and seguridad["motivo_texto"] == "Antes de recuperar otra copia"
    # deshacer (sin contraseña, la misma persona): vuelven los 3 movimientos
    r = admin.post("/api/copias/deshacer", json={"nombre": datos["seguridad"]})
    assert r.status_code == 200, r.text
    assert r.json()["sesion"] is True and _cuantos(sql) == 3
    # ya no se puede deshacer otra vez
    r = admin.post("/api/copias/deshacer", json={"nombre": datos["seguridad"]})
    assert r.status_code == 400 and "Ya no se puede deshacer" in r.json()["detail"]


def test_la_contrasena_se_frena(admin):
    nombre = admin.post("/api/copias").json()["nombre"]
    codigos = [admin.post(f"/api/copias/{nombre}/recuperar", json={"clave": f"mala-{i}"}).status_code
               for i in range(6)]
    assert codigos[:5] == [400] * 5 and codigos[5] == 429
    r = admin.post(f"/api/copias/{nombre}/recuperar", json={"clave": CLAVE_ADMIN})
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_copia_de_otros_datos_pide_volver_a_entrar(admin, sql, app, venta):
    s = _ajustes(app)
    venta(admin)
    ajena = _base_ajena(s.respaldos_dir / "contabilidad_20250102_080000_manual.db")
    r = admin.get(f"/api/copias/{ajena.name}/resumen")
    assert r.status_code == 200, r.text
    c = r.json()["comparacion"]
    assert not c["mismo_origen"] and c["perdida"].startswith("Esta copia es de otros datos")
    assert c["copia"]["usuarios"] == ["otra"]
    r = admin.post(f"/api/copias/{ajena.name}/recuperar", json={"clave": CLAVE_ADMIN})
    assert r.status_code == 200, r.text
    assert r.json()["sesion"] is False and r.json()["deshacer"] is None
    assert admin.get("/api/copias").status_code == 401
    assert sql("SELECT usuario FROM usuarios") == [{"usuario": "otra"}]
    # la bitácora dice quién lo hizo aunque ya no exista en estos datos
    rec = _acciones(sql, "recuperar_copia")[-1]
    assert rec["usuario_id"] is None and "por Administradora" in rec["detalle"]


def test_recuperar_desde_un_archivo(admin, sql, app, tmp_path, venta):
    s = _ajustes(app)
    venta(admin, guia="700000000001")
    nombre = admin.post("/api/copias").json()["nombre"]
    memoria = tmp_path / "memoria"
    memoria.mkdir()
    archivo = memoria / nombre
    shutil.copyfile(s.respaldos_dir / nombre, archivo)
    venta(admin, guia="700000000002")
    # desde otro equipo de la red no se puede (el cuadro de Windows sale en este computador)
    r = admin.post("/api/copias/desde-archivo/resumen", json={"ruta": str(archivo)})
    assert r.status_code == 403
    local = _local(app, admin)
    for mala, frase in (("", "Elija el archivo"), ("copia.db", "Recuperar desde un archivo"),
                        (str(memoria / "nota.txt"), "Elija un archivo .db"),
                        (str(memoria / "no-esta.db"), "No se encuentra ese archivo")):
        r = local.post("/api/copias/desde-archivo/resumen", json={"ruta": mala})
        assert r.status_code == 400 and frase in r.json()["detail"], (mala, r.text)
    texto = memoria / "texto.db"
    texto.write_text("esto no es una base", encoding="utf-8")
    r = local.post("/api/copias/desde-archivo/resumen", json={"ruta": str(texto)})
    assert r.status_code == 400 and "no es una copia de seguridad" in r.json()["detail"]
    r = local.post("/api/copias/desde-archivo/resumen", json={"ruta": f'"{archivo}"'})
    assert r.status_code == 200, r.text
    assert r.json()["comparacion"]["perdidos"] == 1
    r = local.post("/api/copias/desde-archivo/recuperar", json={"ruta": str(archivo), "clave": "mala"})
    assert r.status_code == 400 and _cuantos(sql) == 2
    r = local.post("/api/copias/desde-archivo/recuperar", json={"ruta": str(archivo), "clave": CLAVE_ADMIN})
    assert r.status_code == 200, r.text
    assert r.json()["sesion"] is True and _cuantos(sql) == 1
    assert str(archivo) in _acciones(sql, "recuperar_copia")[-1]["detalle"]
    # el ZIP de «Descargar todo» también sirve y trae los soportes que falten
    (s.adjuntos_dir / "2026").mkdir(parents=True, exist_ok=True)
    (s.adjuntos_dir / "2026" / "recibo.pdf").write_bytes(b"%PDF-1.4 recibo")
    zip_ = memoria / "todo.zip"
    zip_.write_bytes(local.get("/api/copias/paquete").content)
    (s.adjuntos_dir / "2026" / "recibo.pdf").unlink()
    r = local.post("/api/copias/desde-archivo/recuperar", json={"ruta": str(zip_), "clave": CLAVE_ADMIN})
    assert r.status_code == 200, r.text
    assert r.json()["soportes"] == 1 and (s.adjuntos_dir / "2026" / "recibo.pdf").is_file()
    assert [p.name for p in s.temp_dir.iterdir()] == []


def test_copia_que_no_sirve_no_toca_nada(admin, sql, app, venta):
    s = _ajustes(app)
    venta(admin)
    mala = s.respaldos_dir / "contabilidad_20260101_080000_manual.db"
    mala.write_bytes(respaldo.CABECERA_SQLITE + b"\x00" * 200)
    r = admin.get(f"/api/copias/{mala.name}/resumen")
    assert r.status_code == 400
    # 409 y no 400: la pantalla muestra el 400 debajo de la contraseña (como si la contraseña fuera el problema) y la
    # borra; lo que falla después de aceptar la contraseña va aparte (revisión RCO-05)
    r = admin.post(f"/api/copias/{mala.name}/recuperar", json={"clave": CLAVE_ADMIN})
    assert r.status_code == 409 and "no es una copia de seguridad" in r.json()["detail"] and _cuantos(sql) == 1
    assert not _acciones(sql, "recuperar_copia")
    assert admin.get("/api/copias").status_code == 200


def test_recuperar_mientras_otra_recuperacion_sigue(admin, sql, venta):
    venta(admin)
    nombre = admin.post("/api/copias").json()["nombre"]
    assert respaldo._candado_recuperar.acquire(blocking=False)        # otra pestaña está recuperando
    try:
        r = admin.post(f"/api/copias/{nombre}/recuperar", json={"clave": CLAVE_ADMIN})
    finally:
        respaldo._candado_recuperar.release()
    assert r.status_code == 409 and r.json()["detail"] == "Ya se está recuperando una copia. Espere a que termine."
    assert not _acciones(sql, "recuperar_copia") and not _acciones(sql, "clave_equivocada")


def test_no_se_recupera_la_base_que_se_esta_usando(admin, app, sql, tmp_path, venta):
    s = _ajustes(app)
    venta(admin)
    local = _local(app, admin)
    r = local.post("/api/copias/desde-archivo/resumen", json={"ruta": str(s.db_path)})
    assert r.status_code == 400 and "datos que el programa está usando" in r.json()["detail"]
    r = local.post("/api/copias/desde-archivo/recuperar", json={"ruta": str(s.db_path), "clave": CLAVE_ADMIN})
    assert r.status_code == 409 and "datos que el programa está usando" in r.json()["detail"]
    # el archivo se fue (memoria desconectada) entre revisar y recuperar: tampoco es la contraseña
    r = local.post("/api/copias/desde-archivo/recuperar", json={"ruta": str(tmp_path / "no-esta.db"),
                                                                "clave": CLAVE_ADMIN})
    assert r.status_code == 409 and "No se encuentra ese archivo" in r.json()["detail"]
    assert not _acciones(sql, "recuperar_copia")
