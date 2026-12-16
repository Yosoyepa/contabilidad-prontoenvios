"""Pruebas de seguridad de la capa web (hallazgos API-01 ... API-19 de la revision).

Cada prueba dice en su nombre o en un comentario que hallazgo cubre. Todas usan una carpeta de datos temporal.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import Settings
from app.main import create_app
from app.services import auth, escaner
from app.services.pendientes import texto_dia
from app.util import ErrorValidacion, hoy_local
from app.web import deps, seguridad, subidas
from app.web.seguridad import MENSAJE_OTRO_SITIO, FrenoDeIngreso, mismo_origen

CLAVE_ADMIN = "prueba-admin-123"
CLAVE_CAJERO = "prueba-cajero-123"
DIA = "2026-03-10"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n%prueba\n"


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path / "datos", abrir_navegador=False))


def entrar(app, usuario: str, clave: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/login", data={"usuario": usuario, "clave": clave}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


def bitacora(app, accion: str) -> list[dict]:
    """Filas de la bitacora con esa accion, de la mas reciente a la mas vieja."""
    conn = db.conectar(app.state.settings.db_path)
    try:
        return db.filas(conn, "SELECT * FROM bitacora WHERE accion = ? ORDER BY id DESC", (accion,))
    finally:
        conn.close()


def clonar(app, cliente: TestClient) -> TestClient:
    """Otro cliente con la misma sesion (como una segunda pestana), sin volver a ingresar."""
    return TestClient(app, cookies=dict(cliente.cookies))


@pytest.fixture
def admin(app):
    c = TestClient(app)
    r = c.post("/primer-uso", data={"negocio": "Prueba", "nombre": "Administradora", "usuario": "admin",
                                    "clave": CLAVE_ADMIN, "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


@pytest.fixture
def cajero(app, admin):
    r = admin.post("/api/usuarios", json={"usuario": "cajero", "nombre": "Cajero", "clave": CLAVE_CAJERO,
                                          "rol": "cajero"})
    assert r.status_code == 200, r.text
    return entrar(app, "cajero", CLAVE_CAJERO)


@pytest.fixture
def cuentas(admin):
    return {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["cuentas"] if c.get("clave")}


def venta(cliente, cuentas, guia=None, valor=12000, fecha=DIA, **extra):
    datos = {"fecha": fecha, "tipo": "ingreso", "valor": valor, "cuenta_id": cuentas["efectivo"], "guia": guia, **extra}
    return cliente.post("/api/movimientos", json=datos)


def subir(cliente, nombre, contenido, tipo="image/jpeg", **campos):
    return cliente.post("/api/adjuntos", files=[("archivos", (nombre, contenido, tipo))],
                        data={k: str(v) for k, v in campos.items()})


def consultar(app, sql, params=()):
    conn = db.conectar(app.state.settings.db_path)
    try:
        return db.filas(conn, sql, params)
    finally:
        conn.close()


def a_la_vez(funciones):
    """Ejecuta las funciones al mismo tiempo (hilos que arrancan juntos) y devuelve sus resultados en orden."""
    barrera = threading.Barrier(len(funciones))
    resultados: list = [None] * len(funciones)
    errores: list = []

    def correr(i, f):
        try:
            barrera.wait(timeout=30)
            resultados[i] = f()
        except Exception as e:  # pragma: no cover - solo para ver el error si algo falla
            errores.append(e)

    hilos = [threading.Thread(target=correr, args=(i, f)) for i, f in enumerate(funciones)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(120)
    assert not errores, errores
    return resultados


# ---------------------------------------------------------------- API-01: fechas normalizadas antes de revisar
def test_un_dia_cerrado_no_se_esquiva_escribiendo_la_hora(admin, cajero, cuentas):
    otro_dia = "2026-03-09"
    gasto = cajero.post("/api/movimientos", json={"fecha": otro_dia, "tipo": "egreso", "valor": 2000,
                                                  "cuenta_id": cuentas["efectivo"], "descripcion": "tintos"}).json()
    credito = cajero.post("/api/movimientos", json={"fecha": otro_dia, "tipo": "ingreso", "valor": 5000,
                                                    "es_credito": True, "tercero_nombre": "Cliente Uno"}).json()
    assert venta(cajero, cuentas, guia="H1").status_code == 200
    assert cajero.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 200

    for fecha in (f"{DIA} 10:00", f"{DIA}T10:00:00", f" {DIA} ", f"{DIA} 23:59:59.5"):
        r = venta(cajero, cuentas, fecha=fecha)
        assert r.status_code == 423, (fecha, r.text)
        assert f"La caja del {texto_dia(DIA, hoy_local())} ya está cerrada" in r.json()["detail"]
        assert r.json()["fecha"] == DIA
    # mover un movimiento de un dia abierto al dia cerrado
    r = cajero.put(f"/api/movimientos/{gasto['id']}", json={**gasto, "fecha": f"{DIA}T07:00"})
    assert r.status_code == 423
    # cobrar con fecha de pago en el dia cerrado
    r = cajero.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": f"{DIA} 09:00",
                                                 "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 423
    # guias de la comparacion con el reporte, con la hora en la direccion
    r = cajero.post(f"/api/conciliacion/{DIA} 10:00/agregar", json={"guias": [{"guia": "777", "valor": 1000}]})
    assert r.status_code == 423
    # la administradora si puede, y se guarda la fecha sin la hora
    r = venta(admin, cuentas, guia="H2", fecha=f"{DIA}T08:30")
    assert r.status_code == 200 and r.json()["fecha"] == DIA
    # fechas que no existen o con otra forma: 400 con un mensaje claro
    for mala in ("2026-02-30", "10/03/2026", "2026-3-10", "0026-03-10", f"{DIA}T25:00"):
        r = venta(admin, cuentas, fecha=mala)
        assert r.status_code == 400, mala
        assert "fecha" in r.json()["detail"].lower()


# ---------------------------------------------------------------- API-02: tipos de soporte
def test_soportes_solo_fotos_y_pdf_con_su_tipo_fijo(admin, cuentas):
    mid = venta(admin, cuentas, guia="S1").json()["id"]
    r = subir(admin, "pagina.html", b"<html><script>alert(1)</script></html>", "text/html", movimiento_id=mid)
    assert r.status_code == 400 and "fotos" in r.json()["detail"]
    r = subir(admin, "foto.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg", movimiento_id=mid)
    assert r.status_code == 400 and "no parece" in r.json()["detail"]
    r = subir(admin, "vacio.png", b"", "image/png", movimiento_id=mid)
    assert r.status_code == 400

    r = subir(admin, "foto.jpg", JPEG, "text/html", movimiento_id=mid)     # el tipo que dice el navegador no cuenta
    assert r.status_code == 200, r.text
    foto = r.json()[0]
    assert foto["tipo_mime"] == "image/jpeg" and foto["es_imagen"] is True
    v = admin.get(foto["url"])
    assert v.status_code == 200 and v.content == JPEG
    assert v.headers["content-type"] == "image/jpeg"
    assert v.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in v.headers["content-security-policy"]
    assert v.headers["content-disposition"].startswith("inline")
    assert "no-store" in v.headers["cache-control"]

    r = subir(admin, "factura.PDF", PDF, "application/octet-stream", movimiento_id=mid)
    pdf = r.json()[0]
    assert pdf["tipo_mime"] == "application/pdf" and pdf["es_imagen"] is False
    v = admin.get(pdf["url"])
    assert v.headers["content-type"] == "application/pdf" and v.headers["x-content-type-options"] == "nosniff"
    assert v.headers["x-frame-options"] == "SAMEORIGIN"


def test_un_soporte_viejo_que_no_es_foto_ni_pdf_no_se_entrega(app, admin, cuentas):
    mid = venta(admin, cuentas, guia="S2").json()["id"]
    s = app.state.settings
    (s.adjuntos_dir / "viejo.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    conn = db.conectar(s.db_path)
    with db.transaccion(conn):
        aid = conn.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta, tipo_mime, tamano) "
                           "VALUES (?, 'viejo.html', 'viejo.html', 'text/html', 25)", (mid,)).lastrowid
    conn.close()
    r = admin.get(f"/adjuntos/{aid}/viejo.html")
    assert r.status_code == 404 and "<script>" not in r.text


# ---------------------------------------------------------------- API-03: borrar soportes
def test_borrar_un_soporte(app, admin, cajero, cuentas):
    s = app.state.settings
    mid = venta(cajero, cuentas, guia="B1").json()["id"]
    foto = subir(cajero, "recibo.jpg", JPEG, movimiento_id=mid).json()[0]
    planilla = subir(cajero, "planilla.pdf", PDF, fecha=DIA).json()[0]
    archivo = s.adjuntos_dir / foto["ruta"]
    assert archivo.is_file()
    assert cajero.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 200

    # el cajero no borra soportes de un dia cerrado (ni del movimiento ni del dia)
    for a in (foto, planilla):
        r = cajero.delete(f"/api/adjuntos/{a['id']}")
        assert r.status_code == 423 and r.json()["fecha"] == DIA
        assert f"La caja del {texto_dia(DIA, hoy_local())} ya está cerrada" in r.json()["detail"]
    assert archivo.is_file()

    # la administradora si: borrado logico, el archivo pasa a la papelera y queda en la bitacora
    assert admin.delete(f"/api/adjuntos/{foto['id']}").status_code == 200
    assert not archivo.exists() and (s.papelera_dir / foto["ruta"]).is_file()
    fila = consultar(app, "SELECT borrado_en, borrado_por FROM adjuntos WHERE id = ?", (foto["id"],))[0]
    admin_id = consultar(app, "SELECT id FROM usuarios WHERE usuario = 'admin'")[0]["id"]
    assert fila["borrado_en"] and fila["borrado_por"] == admin_id
    nota = consultar(app, "SELECT detalle FROM bitacora WHERE accion = 'borrar' AND entidad = 'adjunto' "
                          "AND entidad_id = ?", (foto["id"],))[0]["detalle"]
    assert "recibo.jpg" in nota and f"movimiento {mid}" in nota and DIA in nota and foto["sha256"][:16] in nota

    # ya no aparece en ningun lado
    assert admin.get("/api/adjuntos", params={"movimiento_id": mid}).json() == []
    assert admin.get(foto["url"]).status_code == 404
    caja = admin.get(f"/api/caja/{DIA}").json()
    assert next(m for m in caja["movimientos"] if m["id"] == mid)["n_adjuntos"] == 0
    assert [a["id"] for a in caja["adjuntos_dia"]] == [planilla["id"]]
    assert admin.get(f"/api/guias/B1").json()["adjuntos"] == []
    assert admin.delete(f"/api/adjuntos/{foto['id']}").status_code == 404


# ---------------------------------------------------------------- API-04: revisar y escribir en la misma transaccion
def test_dos_cierres_del_mismo_dia_a_la_vez(app, admin, cuentas):
    venta(admin, cuentas, guia="K1", valor=30000)
    clientes = [clonar(app, admin) for _ in range(4)]
    cierre = {"conteo": {"20000": 1, "10000": 1}, "entrega": 20000}
    respuestas = a_la_vez([lambda c=c: c.post(f"/api/caja/{DIA}/cerrar", json=cierre) for c in clientes])
    assert sorted(r.status_code for r in respuestas) == [200, 400, 400, 400]
    entregas = consultar(app, "SELECT id FROM movimientos WHERE origen = 'cierre' AND anulado = 0")
    assert len(entregas) == 1


def test_dos_cobros_del_mismo_credito_a_la_vez(app, admin, cuentas):
    credito = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 18000,
                                                   "es_credito": True, "tercero_nombre": "Notaría"}).json()
    clientes = [clonar(app, admin) for _ in range(4)]
    cobro = {"credito_ids": [credito["id"]], "fecha": "2026-03-15", "cuenta_id": cuentas["efectivo"]}
    respuestas = a_la_vez([lambda c=c: c.post("/api/cartera/cobrar", json=cobro) for c in clientes])
    assert sorted(r.status_code for r in respuestas) == [200, 400, 400, 400]
    assert len(consultar(app, "SELECT id FROM movimientos WHERE origen = 'cobro' AND anulado = 0")) == 1


def test_la_misma_guia_dos_veces_a_la_vez(app, admin, cuentas):
    clientes = [clonar(app, admin) for _ in range(4)]
    respuestas = a_la_vez([lambda c=c: venta(c, cuentas, guia="DUP-1") for c in clientes])
    assert sorted(r.status_code for r in respuestas) == [200, 409, 409, 409]
    assert len(consultar(app, "SELECT id FROM movimientos WHERE guia = 'DUP-1'")) == 1


def test_un_reintento_con_el_mismo_token_no_duplica(app, admin, cuentas):
    token = "prueba-" + uuid.uuid4().hex
    clientes = [clonar(app, admin) for _ in range(4)]
    respuestas = a_la_vez([lambda c=c: venta(c, cuentas, guia="TK-1", token_envio=token) for c in clientes])
    assert [r.status_code for r in respuestas] == [200] * 4
    assert len({r.json()["id"] for r in respuestas}) == 1
    assert len(consultar(app, "SELECT id FROM movimientos WHERE token_envio = ?", (token,))) == 1
    # un reintento despues (doble clic) devuelve el mismo movimiento
    assert venta(admin, cuentas, guia="TK-1", token_envio=token).json()["id"] == respuestas[0].json()["id"]
    # otro token es otro movimiento (la guia repetida se avisa como siempre)
    assert venta(admin, cuentas, guia="TK-1", token_envio="prueba-" + uuid.uuid4().hex).status_code == 409
    r = venta(admin, cuentas, guia="TK-2", token_envio="corto")
    assert r.status_code == 400 and "identificador" in r.json()["detail"]


# ---------------------------------------------------------------- API-07: intentos de ingreso y contrasenas
def test_freno_tras_varias_contrasenas_equivocadas(app, admin):
    reloj = [1000.0]
    app.state.freno = FrenoDeIngreso(reloj=lambda: reloj[0])
    c = TestClient(app)
    for _ in range(5):
        r = c.post("/login", data={"usuario": "Admin", "clave": "equivocada"}, follow_redirects=False)
        assert r.status_code == 401
    # ahora ni siquiera la contrasena correcta sirve hasta que pase la espera
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 429 and r.headers["retry-after"] == "30"
    assert "Espere 30 segundos" in r.context["error"]
    reloj[0] += 31
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303
    # cada intento fallido queda en la bitacora con lo que se escribio y el equipo
    fallidos = bitacora(app, "inicio_fallido")
    assert len(fallidos) == 5
    assert "«Admin»" in fallidos[0]["detalle"] and "testclient" in fallidos[0]["detalle"]
    ingresos = bitacora(app, "iniciar_sesion")
    assert ingresos and "testclient" in ingresos[0]["detalle"]


def test_freno_espera_creciente_tope_y_olvido():
    reloj = [0.0]
    f = FrenoDeIngreso(reloj=lambda: reloj[0])
    for _ in range(4):
        f.fallo("ana", "pc1")
    assert f.espera("ana", "pc1") == 0
    f.fallo("ana", "pc1")
    assert f.espera("ana", "pc1") == 30
    assert f.espera("ana", "pc2") == 30          # ese usuario, desde cualquier equipo
    assert f.espera("beto", "pc1") == 0          # otro usuario en el mismo equipo
    reloj[0] += 30
    assert f.espera("ana", "pc1") == 0
    f.fallo("ana", "pc1")
    assert f.espera("ana", "pc1") == 60          # el doble con cada fallo
    for _ in range(10):
        f.fallo("ana", "pc1")
    assert f.espera("ana", "pc1") == 15 * 60     # nunca mas de 15 minutos
    reloj[0] += 3601                             # una hora sin fallos lo olvida
    assert f.espera("ana", "pc1") == 0
    f.fallo("ana", "pc1")
    assert f.espera("ana", "pc1") == 0
    # un ingreso correcto borra la cuenta
    for _ in range(5):
        f.fallo("carla", "pc3")
    f.exito("carla", "pc3")
    assert f.espera("carla", "pc3") == 0
    # muchos usuarios distintos desde el mismo equipo
    for i in range(20):
        f.fallo(f"usuario{i}", "pc9")
    assert f.espera("otro", "pc9") == 30


def test_largo_minimo_de_las_contrasenas(app, admin, cajero):
    r = admin.post("/api/usuarios", json={"usuario": "c2", "nombre": "C2", "clave": "12345", "rol": "cajero"})
    assert r.status_code == 400 and "6 caracteres" in r.json()["detail"]
    assert admin.post("/api/usuarios", json={"usuario": "c2", "nombre": "C2", "clave": "123456",
                                             "rol": "cajero"}).status_code == 200
    r = admin.post("/api/usuarios", json={"usuario": "a2", "nombre": "A2", "clave": "1234567", "rol": "admin"})
    assert r.status_code == 400 and "8 caracteres" in r.json()["detail"]
    r = cajero.post("/api/mi-clave", json={"actual": CLAVE_CAJERO, "nueva": "12345"})
    assert r.status_code == 400 and "6 caracteres" in r.json()["detail"]
    r = admin.post("/api/mi-clave", json={"actual": CLAVE_ADMIN, "nueva": "1234567"})
    assert r.status_code == 400 and "8 caracteres" in r.json()["detail"]
    # pasar a administrador a alguien con una contrasena corta exige una nueva larga
    uid = next(u["id"] for u in admin.get("/api/usuarios").json() if u["usuario"] == "c2")
    r = admin.put(f"/api/usuarios/{uid}", json={"usuario": "c2", "nombre": "C2", "clave": "1234567", "rol": "admin"})
    assert r.status_code == 400


def test_primer_uso_exige_una_contrasena_larga(app):
    c = TestClient(app)
    r = c.post("/primer-uso", data={"negocio": "X", "nombre": "Admin", "usuario": "admin", "clave": "1234567",
                                    "clave2": "1234567"}, follow_redirects=False)
    assert r.status_code == 400 and "8 caracteres" in r.context["error"]
    assert c.get("/login", follow_redirects=False).headers["location"] == "/primer-uso"


def test_un_usuario_que_no_existe_cuesta_lo_mismo(monkeypatch, conn):
    llamadas = []
    original = auth.verificar_clave
    monkeypatch.setattr(auth, "verificar_clave", lambda clave, guardado: llamadas.append(guardado) or
                        original(clave, guardado))
    assert auth.autenticar(conn, "nadie", "lo-que-sea") is None
    assert len(llamadas) == 1 and llamadas[0].startswith("pbkdf2_sha256$")


# ---------------------------------------------------------------- API-08: sesiones
def test_la_cookie_de_sesion(app, admin):
    c = TestClient(app)
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    cookie = r.headers["set-cookie"].lower()
    assert "contabilidad_sesion=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert f"max-age={14 * 3600}" in cookie


def test_salir_cierra_las_sesiones_de_ese_usuario(app, admin):
    otra = entrar(app, "admin", CLAVE_ADMIN)
    assert otra.get("/api/catalogos").status_code == 200
    r = admin.post("/salir", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert admin.get("/api/catalogos").status_code == 401
    assert otra.get("/api/catalogos").status_code == 401
    # se puede volver a entrar enseguida (en el mismo segundo)
    assert entrar(app, "admin", CLAVE_ADMIN).get("/api/catalogos").status_code == 200
    assert bitacora(app, "cerrar_sesion")


def test_cambiar_la_contrasena_cierra_las_otras_sesiones(app, admin, cajero):
    otra = entrar(app, "cajero", CLAVE_CAJERO)
    r = cajero.post("/api/mi-clave", json={"actual": CLAVE_CAJERO, "nueva": "otra-clave-456"})
    assert r.status_code == 200
    assert cajero.get("/api/catalogos").status_code == 200       # quien la cambio sigue trabajando
    assert otra.get("/api/catalogos").status_code == 401

    uid = next(u["id"] for u in admin.get("/api/usuarios").json() if u["usuario"] == "cajero")
    datos = {"usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}
    # la administradora le pone otra contrasena: la sesion del cajero se cierra
    assert admin.put(f"/api/usuarios/{uid}", json={**datos, "clave": "nueva-clave-789"}).status_code == 200
    assert cajero.get("/api/catalogos").status_code == 401
    # desactivarlo tambien cierra su sesion, y reactivarlo no la revive
    tercera = entrar(app, "cajero", "nueva-clave-789")
    assert admin.put(f"/api/usuarios/{uid}", json={**datos, "activo": False}).status_code == 200
    assert tercera.get("/api/catalogos").status_code == 401
    assert admin.put(f"/api/usuarios/{uid}", json={**datos, "activo": True}).status_code == 200
    assert tercera.get("/api/catalogos").status_code == 401
    # la administradora que cambia su propia contrasena desde Usuarios sigue con su sesion
    yo = next(u["id"] for u in admin.get("/api/usuarios").json() if u["usuario"] == "admin")
    r = admin.put(f"/api/usuarios/{yo}", json={"usuario": "admin", "nombre": "Administradora", "rol": "admin",
                                              "clave": "clave-nueva-admin"})
    assert r.status_code == 200 and admin.get("/api/catalogos").status_code == 200


def test_la_sesion_vence_tras_14_horas_sin_uso(admin, monkeypatch):
    momento = [time.time()]
    monkeypatch.setattr(deps, "time", SimpleNamespace(time=lambda: momento[0]))
    r = admin.get("/api/catalogos")
    assert r.status_code == 200 and "set-cookie" not in r.headers    # menos de un minuto: no se vuelve a firmar
    momento[0] += 13 * 3600
    r = admin.get("/api/catalogos")
    assert r.status_code == 200 and "set-cookie" in r.headers         # con uso, las 14 horas vuelven a empezar
    momento[0] += 13 * 3600
    assert admin.get("/api/catalogos").status_code == 200             # 26 horas desde el ingreso, pero en uso
    momento[0] += 14 * 3600 + 1
    r = admin.get("/api/catalogos")
    assert r.status_code == 401 and r.json()["detail"] == "Su sesión terminó. Vuelva a entrar."
    assert admin.get("/caja", follow_redirects=False).headers["location"] == "/login"


def test_volver_a_la_pagina_despues_de_ingresar(app, admin):
    c = TestClient(app)
    r = c.get("/movimientos?q=abc", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    assert r.headers["location"] == "/movimientos?q=abc"
    # solo a paginas de este programa
    for malo in ("//sitio-malo.example/x", "https://sitio-malo.example", "/\\sitio-malo.example", "/api/catalogos",
                 "/login", "/salir", "caja", None, 5):
        assert deps.destino_seguro(malo) is None, malo
    assert deps.destino_seguro("/caja/2026-03-10") == "/caja/2026-03-10"


# ---------------------------------------------------------------- API-13: escaner
def test_escaner_solo_toma_fotos_y_pdf_de_su_carpeta(app, admin, cuentas, tmp_path):
    carpeta = tmp_path / "escaneos"
    (carpeta / "sub").mkdir(parents=True)
    (carpeta / "recibo.jpg").write_bytes(JPEG)
    (carpeta / "pagina.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    (carpeta / "sub" / "otro.jpg").write_bytes(JPEG)
    (tmp_path / "fuera.jpg").write_bytes(JPEG)
    assert admin.put("/api/config", json={"carpeta_escaneos": str(carpeta)}).status_code == 200

    assert [a["nombre"] for a in admin.get("/api/escaner/carpeta").json()["archivos"]] == ["recibo.jpg"]
    r = admin.get("/escaner/carpeta/recibo.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.headers["x-content-type-options"] == "nosniff"
    for nombre in ("pagina.html", "..%5Cfuera.jpg", "sub%5Cotro.jpg", "no-existe.jpg"):
        assert admin.get(f"/escaner/carpeta/{nombre}").status_code == 404, nombre

    mid = venta(admin, cuentas, guia="E1").json()["id"]
    for nombre in ("pagina.html", "../fuera.jpg", "..\\fuera.jpg", "sub/otro.jpg", "sub\\otro.jpg",
                   str(tmp_path / "fuera.jpg"), "no-existe.jpg", ""):
        r = admin.post("/api/escaner/carpeta/adjuntar", json={"nombre": nombre, "movimiento_id": mid})
        assert r.status_code == 400, nombre
    r = admin.post("/api/escaner/carpeta/adjuntar", json={"nombre": "recibo.jpg", "movimiento_id": mid})
    assert r.status_code == 200 and r.json()["nombre"] == "recibo.jpg"
    assert admin.post("/api/escaner/carpeta/adjuntar", json={"nombre": "recibo.jpg"}).status_code == 400


def test_escanear_revisa_el_destino_antes_de_abrir_el_escaner(admin, monkeypatch):
    def no_debe_llamarse(*a, **k):
        raise AssertionError("no debia abrir el escaner")

    monkeypatch.setattr(escaner, "escanear", no_debe_llamarse)
    assert admin.post("/api/escaner/escanear", json={}).status_code == 400
    assert admin.post("/api/escaner/escanear", json={"fecha": "10/03/2026"}).status_code == 400


def test_un_escaneo_a_la_vez(monkeypatch):
    monkeypatch.setattr(escaner, "disponible", lambda: True)
    assert escaner._escaneando.acquire(blocking=False)
    try:
        with pytest.raises(ErrorValidacion, match="escaneo en curso"):
            escaner.escanear()
    finally:
        escaner._escaneando.release()


def test_carpetas_sugeridas_del_escaner(monkeypatch, tmp_path):
    for p in ("Pictures", "Downloads", "Documents/Scanned Documents"):
        (tmp_path / p).mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert escaner.carpetas_sugeridas() == [str(tmp_path / "Documents" / "Scanned Documents")]


def test_archivo_de_la_carpeta_de_escaneos(tmp_path):
    (tmp_path / "a.pdf").write_bytes(PDF)
    (tmp_path / "b.exe").write_bytes(b"MZ")
    assert escaner.archivo_de_carpeta(str(tmp_path), "a.pdf") == (tmp_path / "a.pdf").resolve()
    for nombre in ("b.exe", "../a.pdf", "x/../a.pdf", str(tmp_path / "a.pdf"), "", "C:a.pdf"):
        assert escaner.archivo_de_carpeta(str(tmp_path), nombre) is None, nombre
    assert escaner.archivo_de_carpeta("", "a.pdf") is None


# ---------------------------------------------------------------- API-16: cabeceras y peticiones de otros sitios
def test_cabeceras_de_seguridad(app, admin):
    for ruta in ("/login", "/", "/api/catalogos", "/static/css/sistema.css", "/no-existe"):
        r = admin.get(ruta)
        assert r.headers["x-content-type-options"] == "nosniff", ruta
        assert r.headers["x-frame-options"] == "SAMEORIGIN", ruta
        assert r.headers["referrer-policy"] == "same-origin", ruta
        csp = r.headers["content-security-policy"]
        assert "default-src 'self'" in csp and "frame-ancestors 'self'" in csp and "object-src 'none'" in csp
        assert "http:" not in csp and "https:" not in csp          # nada de fuera del programa
    assert admin.get("/api/catalogos").headers["cache-control"] == "no-store"
    for ruta in ("/docs", "/redoc", "/openapi.json", "/api/docs", "/api/openapi.json"):
        assert admin.get(ruta).status_code == 404, ruta


def test_direccion_con_un_dominio_de_internet(app, admin):
    for host in ("sitio-malo.example", "sitio-malo.example:8765", "127.0.0.1.sitio-malo.example", "."):
        r = admin.get("/api/catalogos", headers={"Host": host})
        assert r.status_code == 400, host
        assert "dirección" in r.json()["detail"]
    r = TestClient(app).post("/primer-uso", headers={"Host": "sitio-malo.example:8765"},
                             data={"nombre": "x", "usuario": "x", "clave": "12345678", "clave2": "12345678"})
    assert r.status_code == 400
    for host in ("127.0.0.1:8765", "localhost:8765", "192.168.1.20:8765", "[::1]:8765", "PC-OFICINA:8765",
                 "pc-oficina.local:8765", "pc-oficina.lan", "testserver"):
        assert seguridad.host_permitido(host), host
        assert admin.get("/api/catalogos", headers={"Host": host}).status_code == 200, host
    assert seguridad.host_permitido(None)
    assert not seguridad.host_permitido("[")


def test_peticiones_enviadas_desde_otro_sitio(admin, cuentas):
    datos = {"fecha": DIA, "tipo": "egreso", "valor": 1000, "cuenta_id": cuentas["efectivo"]}
    for cabeceras in ({"Origin": "http://sitio-malo.example"}, {"Origin": "null"},
                      {"Origin": "http://testserver.sitio-malo.example"}, {"Sec-Fetch-Site": "cross-site"},
                      {"Sec-Fetch-Site": "same-site"}):
        r = admin.post("/api/movimientos", json=datos, headers=cabeceras)
        assert r.status_code == 403, cabeceras
        assert r.json()["detail"] == MENSAJE_OTRO_SITIO
    assert admin.post("/salir", headers={"Origin": "http://sitio-malo.example"}, follow_redirects=False).status_code == 403
    assert admin.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN},
                      headers={"Origin": "http://sitio-malo.example"}, follow_redirects=False).status_code == 403
    assert admin.get("/api/movimientos").json()["totales"]["n"] == 0      # no se guardo nada
    # desde las pantallas del programa si
    r = admin.post("/api/movimientos", json=datos, headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200
    # leer no cambia nada (y el navegador no deja que la otra pagina lea la respuesta)
    assert admin.get("/api/catalogos", headers={"Origin": "http://sitio-malo.example"}).status_code == 200


def test_mismo_origen():
    def scope(**cabeceras):
        return {"type": "http", "headers": [(k.lower().encode(), v.encode()) for k, v in cabeceras.items()]}

    assert mismo_origen(scope(Host="127.0.0.1:8765"))
    assert mismo_origen(scope(Host="127.0.0.1:8765", Origin="http://127.0.0.1:8765"))
    assert mismo_origen(scope(Host="192.168.1.20:8765", Origin="http://192.168.1.20:8765"))   # otro PC de la oficina
    assert mismo_origen(scope(Host="127.0.0.1:8765", **{"Sec-Fetch-Site": "none"}))
    assert not mismo_origen(scope(Host="127.0.0.1:8765", Origin="http://127.0.0.1:9999"))
    assert not mismo_origen(scope(Host="127.0.0.1:8765", Origin="http://localhost:8765"))
    assert not mismo_origen(scope(Host="127.0.0.1:8765", Origin="null"))
    assert not mismo_origen(scope(Host="127.0.0.1:8765", **{"Sec-Fetch-Site": "cross-site"}))


# ---------------------------------------------------------------- API-17: tamano de lo enviado
def test_envio_demasiado_grande(admin, monkeypatch):
    monkeypatch.setitem(seguridad.LIMITES, "general", 2000)
    r = admin.post("/api/terceros", json={"nombre": "x" * 5000})
    assert r.status_code == 413 and "demasiado grande" in r.json()["detail"]

    def por_partes():
        for _ in range(5):
            yield b"x" * 1000

    r = admin.post("/api/terceros", content=por_partes(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and "demasiado grande" in r.json()["detail"]
    assert admin.post("/api/terceros", json={"nombre": "Pequeño"}).status_code == 200
    assert seguridad.tipo_de_envio("/api/adjuntos") == "soportes"
    assert seguridad.tipo_de_envio("/api/importar/subir") == "importar"
    assert seguridad.tipo_de_envio(f"/api/conciliacion/{DIA}/reporte") == "reporte"
    # el reporte de Certipostal que pasa del limite general (5 MB) llega a su ruta: lo frena su propio limite (20 MB)
    grande = b"Guia;Total\n" + b"700100;1\n" * (6 * 1024 * 1024 // 9)
    r = admin.post(f"/api/conciliacion/{DIA}/reporte", files={"archivo": ("reporte.csv", grande, "text/csv")})
    assert r.status_code != 413, r.text


def test_limite_por_archivo_y_por_envio(app, admin, cuentas, monkeypatch):
    mid = venta(admin, cuentas, guia="L1").json()["id"]
    monkeypatch.setitem(subidas.POR_ARCHIVO, "soportes", 1000)
    r = subir(admin, "grande.jpg", JPEG + b"\x00" * 2000, movimiento_id=mid)
    assert r.status_code == 400
    assert "grande.jpg" in r.json()["detail"] and "máximo por archivo" in r.json()["detail"]
    r = admin.post("/api/adjuntos", files=[("archivos", (f"f{i}.jpg", JPEG, "image/jpeg")) for i in range(21)],
                   data={"movimiento_id": str(mid)})
    assert r.status_code == 400 and "20 archivos" in r.json()["detail"]
    # en un envio con un archivo malo no queda ninguno guardado
    r = admin.post("/api/adjuntos", files=[("archivos", ("bien.jpg", JPEG, "image/jpeg")),
                                           ("archivos", ("mal.txt", b"hola", "text/plain"))],
                   data={"movimiento_id": str(mid)})
    assert r.status_code == 400
    assert admin.get("/api/adjuntos", params={"movimiento_id": mid}).json() == []
    assert not [p for p in app.state.settings.adjuntos_dir.rglob("*") if p.is_file()]
    monkeypatch.setitem(subidas.POR_ARCHIVO, "importar", 100)
    r = admin.post("/api/importar/subir", files={"archivo": ("libro.csv", b"a;b\n" * 100, "text/csv")})
    assert r.status_code == 400 and "libro.csv" in r.json()["detail"]


# ---------------------------------------------------------------- API-19: lo que ve el cajero
def test_el_cajero_no_ve_rutas_del_computador(admin, cajero, tmp_path):
    carpeta = tmp_path / "escaneos"
    carpeta.mkdir()
    assert admin.put("/api/config", json={"carpeta_escaneos": str(carpeta)}).status_code == 200
    assert admin.get("/api/config").json()["carpeta_escaneos"] == str(carpeta)
    datos = cajero.get("/api/config").json()
    assert datos["carpeta_escaneos"] == "" and datos["carpetas_sugeridas"] == []
    # el cajero puede usar la carpeta de escaneos, pero solo ve su nombre, no la ruta del perfil de Windows
    assert admin.get("/api/catalogos").json()["carpeta_escaneos"] == str(carpeta)
    assert cajero.get("/api/catalogos").json()["carpeta_escaneos"] == "escaneos"
    assert cajero.get("/api/escaner/carpeta").json() == {"carpeta": "escaneos", "archivos": []}
    assert deps.carpeta_para({"rol": "cajero"}, "C:\\Users\\Ana\\Documents\\Scanned Documents") == "Scanned Documents"
    assert deps.carpeta_para({"rol": "cajero"}, "D:\\") == "Carpeta de escaneos"
    assert deps.carpeta_para({"rol": "cajero"}, None) == ""
    assert cajero.get("/api/importaciones").status_code == 403
    assert cajero.get("/api/importar/carpetas-sugeridas").status_code == 403
    assert cajero.get("/api/copias").status_code == 403


def test_claves_nuevas_de_la_configuracion(admin, cajero):
    r = admin.put("/api/config", json={"cartera_plazo_dias": "45", "correo": "negocio@correo.com",
                                       "permisos_cajero": {"informes": False}, "clave_inventada": "x"})
    assert r.status_code == 200, r.text
    datos = admin.get("/api/config").json()
    assert datos["cartera_plazo_dias"] == "45" and datos["correo"] == "negocio@correo.com"
    assert json.loads(datos["permisos_cajero"]) == {"informes": False, "bancos": True, "movimientos": True,
                                                    "cartera": True}
    assert "clave_inventada" not in datos
    assert admin.put("/api/config", json={"cartera_plazo_dias": "0"}).status_code == 400
    assert admin.put("/api/config", json={"correo": "sin arroba"}).status_code == 400
    # las que escribe el propio programa no se cambian desde aqui
    admin.put("/api/config", json={"respaldo_externo_ultimo": "2026-03-10 10:00:00"})
    assert "respaldo_externo_ultimo" not in admin.get("/api/config").json()
    assert cajero.put("/api/config", json={"cartera_plazo_dias": "10"}).status_code == 403


# ---------------------------------------------------------------- API-10 (parte web): "Descargar todo"
def test_descargar_todo_no_deja_el_zip_en_la_carpeta_temporal(app, admin, cuentas):
    assert subir(admin, "recibo.jpg", JPEG, fecha=DIA).status_code == 200
    r = admin.get("/api/copias/paquete")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert r.content[:2] == b"PK"
    temp = app.state.settings.temp_dir
    assert temp.is_dir()                                       # alli se arma el ZIP...
    assert not list(temp.glob("respaldo_completo_*.zip"))      # ...y se borra al terminar de enviarlo
