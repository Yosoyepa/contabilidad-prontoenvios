"""Busqueda global (F08): GET /api/buscar y la misma normalizacion en el filtro de Movimientos (SER-07)."""
from __future__ import annotations

import re
import statistics
import time
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db
from app.services import buscar
from app.util import texto_comparable

DIA = "2026-03-10"
HOY = date.today()


def _iso(d: date) -> str:
    return d.isoformat()


@pytest.fixture
def datos(admin, cuentas, sql):
    """Movimientos y guias del reporte para buscar."""
    def mov(**campos):
        base = {"fecha": DIA, "tipo": "ingreso", "valor": 12000, "cuenta_id": cuentas["efectivo"]}
        r = admin.post("/api/movimientos", json={**base, **campos})
        assert r.status_code == 200, r.text
        return r.json()

    d = {
        "venta": mov(guia="6110841000001", valor=15000, descripcion="Envío a Ipiales", tercero_nombre="Notaría Primera"),
        "gasto": mov(tipo="egreso", valor=32000, descripcion="PAPELERÍA LA PEQUEÑA"),
        "credito": mov(guia="6110841000002", valor=8000, es_credito=True, cuenta_id=None,
                       tercero_nombre="José Muñoz"),
        "comprobante": mov(tipo="egreso", valor=41000, comprobante="C-0099", orden="1307", descripcion="Arriendo"),
        "anulado": mov(guia="6110841000003", valor=9000),
        "otro_dia": mov(guia="6110841000004", valor=9000, fecha="2026-03-11", destino="PASTO NARIÑO"),
    }
    assert admin.post(f"/api/movimientos/{d['anulado']['id']}/anular", json={"motivo": "prueba"}).status_code == 200
    sql("""INSERT INTO guias_plataforma(guia, fecha, destino, destinatario, valor, codigo_impresion) VALUES
           ('6110841000001', '2026-03-10', 'IPIALES NARIÑO', 'Luis Díaz', 15000, NULL),
           ('7000000000009', '2026-03-09', 'PASTO NARIÑO', 'Ana Pérez', 22000, 'ABC123')""")
    return d


def buscar_en(cliente, q, **params):
    r = cliente.get("/api/buscar", params={"q": q, **params})
    assert r.status_code == 200, r.text
    return r.json()


def ids(r) -> list[int]:
    return [m["id"] for m in r["movimientos"]]


# ---------------------------------------------------------------------------------------------------------------------
def test_forma_de_la_respuesta(admin, datos):
    r = buscar_en(admin, "6110841000001")
    assert set(r) == {"q", "movimientos", "clientes", "guias", "dias", "ver_todos"} and r["q"] == "6110841000001"
    m = r["movimientos"][0]
    assert m == {"id": datos["venta"]["id"], "fecha": DIA, "tipo": "ingreso", "etiqueta": "Venta",
                 "guia": "6110841000001", "descripcion": "Envío a Ipiales", "cliente": "Notaría Primera",
                 "valor": 15000, "anulado": False, "credito_pendiente": False,
                 "url": f"/caja/{DIA}?movimiento={datos['venta']['id']}"}
    assert r["guias"] == [{"guia": "6110841000001", "fecha": "2026-03-10", "destino": "IPIALES NARIÑO",
                           "destinatario": "Luis Díaz", "valor": 15000, "registrada": True,
                           "url": "/guias?g=6110841000001"}]
    assert r["ver_todos"] == {"url": "/movimientos?q=6110841000001&todas=1&estado=todos", "total": 1}
    assert r["dias"] == [] and r["clientes"] == []


def test_texto_corto_no_busca(admin, datos):
    for q in ("", " ", "a"):
        assert buscar_en(admin, q) == {"q": q.strip(), "movimientos": [], "clientes": [], "guias": [], "dias": [],
                                       "ver_todos": None}


def test_guia_exacta_y_parecida(admin, datos):
    r = buscar_en(admin, "611084100000")                    # parte del numero: todas las que lo tienen
    assert set(ids(r)) == {datos[k]["id"] for k in ("venta", "credito", "anulado", "otro_dia")}
    r = buscar_en(admin, " 6110841000002 ")
    assert ids(r)[0] == datos["credito"]["id"]
    c = r["movimientos"][0]
    assert c["etiqueta"] == "Crédito" and c["credito_pendiente"] is True and c["cliente"] == "José Muñoz"
    a = buscar_en(admin, "6110841000003")["movimientos"][0]
    assert a["anulado"] is True and a["credito_pendiente"] is False
    # el codigo de barras del reporte (codigo_impresion) da la guia
    r = buscar_en(admin, "abc123")
    assert [g["guia"] for g in r["guias"]] == ["7000000000009"] and r["guias"][0]["registrada"] is False


def test_sin_tildes_ni_mayusculas(admin, datos):
    for q in ("papeleria la pequena", "PAPELERÍA", "Pequeña"):
        assert ids(buscar_en(admin, q)) == [datos["gasto"]["id"]], q
    for q in ("munoz", "MUÑOZ", "jose muñoz"):
        r = buscar_en(admin, q)
        assert ids(r) == [datos["credito"]["id"]], q
        assert r["clientes"] == [{"id": datos["credito"]["tercero_id"], "nombre": "José Muñoz", "pendiente": 8000,
                                  "n_pendientes": 1, "url": f"/cartera?cliente={datos['credito']['tercero_id']}"}]
    r = buscar_en(admin, "notaria")
    assert ids(r) == [datos["venta"]["id"]] and r["clientes"][0]["nombre"] == "Notaría Primera"
    assert r["clientes"][0]["pendiente"] == 0 and r["clientes"][0]["n_pendientes"] == 0
    assert ids(buscar_en(admin, "pasto narino")) == [datos["otro_dia"]["id"]]        # destino


def test_comprobante_orden_y_valor(admin, datos):
    assert ids(buscar_en(admin, "c-0099")) == [datos["comprobante"]["id"]]
    assert ids(buscar_en(admin, "1307")) == [datos["comprobante"]["id"]]
    for q in ("15000", "15.000", "$ 15.000", "$15.000"):
        assert ids(buscar_en(admin, q)) == [datos["venta"]["id"]], q
    assert ids(buscar_en(admin, "41.000")) == [datos["comprobante"]["id"]]


def test_fechas_escritas_dan_el_dia(admin, datos):
    r = buscar_en(admin, "10/03/2026")
    assert r["dias"] == [{"fecha": DIA, "texto": "Martes 10 de marzo de 2026", "url": f"/caja/{DIA}"}]
    assert r["movimientos"] == []
    assert r["ver_todos"] == {"url": f"/movimientos?desde={DIA}&hasta={DIA}&estado=todos", "total": 5}
    assert buscar_en(admin, "ayer")["dias"][0]["fecha"] == _iso(HOY - timedelta(days=1))
    assert buscar_en(admin, "Hoy")["dias"][0]["fecha"] == _iso(HOY)
    assert buscar_en(admin, "antier")["dias"][0]["fecha"] == _iso(HOY - timedelta(days=2))
    for q in ("11-03-2026", "2026-03-11", "11 de marzo de 2026", "11 mar 2026", "11/03/26"):
        assert buscar_en(admin, q)["dias"][0]["fecha"] == "2026-03-11", q


@pytest.mark.parametrize("q, esperado", [
    ("14/07/2025", "2025-07-14"), ("14 jul", None), ("14 de julio", None), ("31/02/2025", "nada"),
    ("1/1/1999", "nada"), ("hoyos", "nada"), ("14 julito", "nada"),
])
def test_interpretar_fecha(q, esperado):
    hoy = date(2026, 3, 20)
    if esperado is None:                                   # sin año: el ultimo 14 de julio que ya paso
        esperado = "2025-07-14"
    assert buscar.interpretar_fecha(q, hoy) == (None if esperado == "nada" else esperado)
    assert buscar.interpretar_fecha("20 mar", hoy) == "2026-03-20"
    assert buscar.interpretar_fecha("21 mar", hoy) == "2025-03-21"


def test_limite_y_ver_todos(admin, cuentas, sql):
    for i in range(12):
        r = admin.post("/api/movimientos", json={"fecha": f"2026-03-{i + 1:02d}", "tipo": "egreso", "valor": 1000 + i,
                                                 "cuenta_id": cuentas["efectivo"], "descripcion": f"Taxi {i}"})
        assert r.status_code == 200
    r = buscar_en(admin, "taxi")
    assert len(r["movimientos"]) == 8 and r["ver_todos"] == {"url": "/movimientos?q=taxi&todas=1&estado=todos",
                                                              "total": 12}
    assert [m["fecha"] for m in r["movimientos"]][:2] == ["2026-03-12", "2026-03-11"]       # lo mas reciente primero
    assert len(buscar_en(admin, "taxi", limite=3)["movimientos"]) == 3
    assert admin.get("/api/buscar", params={"q": "taxi", "limite": 0}).status_code == 422
    assert admin.get("/api/buscar", params={"q": "taxi", "limite": 51}).status_code == 422


def test_comodines_se_buscan_como_texto(admin, cuentas):
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 5000,
                                             "cuenta_id": cuentas["efectivo"], "descripcion": "Descuento 5% proveedor"})
    assert r.status_code == 200
    assert ids(buscar_en(admin, "5%")) == [r.json()["id"]]
    assert buscar_en(admin, "%%")["movimientos"] == []
    assert buscar_en(admin, "__")["movimientos"] == []


def test_cajero_sin_movimientos_busca_solo_hoy_y_lo_suyo(admin, cajero, permisos, venta):
    hoy = _iso(HOY)
    assert venta(admin, guia="9990001", fecha=hoy).status_code == 200
    assert venta(admin, guia="9990002", fecha=DIA).status_code == 200
    assert venta(cajero, guia="9990003", fecha="2026-03-11").status_code == 200
    assert len(buscar_en(cajero, "999000")["movimientos"]) == 3
    permisos(movimientos=False)
    r = buscar_en(cajero, "999000")
    assert {m["guia"] for m in r["movimientos"]} == {"9990001", "9990003"}
    # sin enlace a Movimientos: el cajero sin esa casilla no puede abrir la pantalla (lo llevaria a la caja)
    assert r["ver_todos"] is None and buscar_en(cajero, "ayer")["ver_todos"] is None
    assert cajero.get("/movimientos", follow_redirects=False).headers["location"] == "/caja?sin-permiso=movimientos"
    assert len(buscar_en(admin, "999000")["movimientos"]) == 3
    assert buscar_en(admin, "999000")["ver_todos"]["total"] == 3


def test_la_ayuda_del_buscador_no_ofrece_movimientos_a_quien_no_lo_ve(admin, cajero, permisos):
    def ofrece(html: str) -> bool:
        return re.search(r'«Ver los N movimientos».*?se abren en\s+<a href="/movimientos"', html, re.S) is not None

    assert ofrece(admin.get("/ayuda").text) and ofrece(cajero.get("/ayuda").text)
    permisos(movimientos=False)
    assert not ofrece(cajero.get("/ayuda").text)
    assert not ofrece(cajero.get("/ayuda/buscar", params={"panel": 1}).text)
    assert "Presione <span class=\"tecla\">Ctrl+B</span>" in cajero.get("/ayuda").text


def test_pide_sesion(app):
    assert TestClient(app).get("/api/buscar", params={"q": "taxi"}).status_code == 401


def test_filtro_de_movimientos_usa_la_misma_normalizacion(admin, datos):
    def guias(**params):
        return {f["id"] for f in admin.get("/api/movimientos", params={**params, "estado": "todos"}).json()["filas"]}

    assert guias(q="papeleria") == {datos["gasto"]["id"]}
    assert guias(q="munoz") == {datos["credito"]["id"]}
    assert guias(q="15.000") == {datos["venta"]["id"]}
    assert guias(q="NOTARIA") == {datos["venta"]["id"]}


def test_sin_tildes_en_sql(conn):
    assert conn.execute("SELECT sin_tildes('ÑANDÚ Peña Ü')").fetchone()[0] == "nandu pena u"
    assert conn.execute("SELECT sin_tildes(NULL)").fetchone()[0] is None
    assert texto_comparable("Ça Ñ") == "ca n"


def test_rapida_con_doce_mil_movimientos(tmp_path):
    """< 50 ms con 12.000 movimientos (medido con los datos de prueba en el informe); aqui con holgura para no
    fallar por un computador ocupado."""
    ruta = tmp_path / "grande.db"
    db.inicializar(ruta)
    c = db.conectar(ruta)
    try:
        efectivo = c.execute("SELECT id FROM cuentas WHERE clave = 'efectivo'").fetchone()[0]
        with db.transaccion(c):
            c.executemany("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, guia, descripcion) "
                          "VALUES (?, 'ingreso', ?, ?, ?, ?)",
                          [(f"2025-{1 + i % 12:02d}-{1 + i % 28:02d}", efectivo, 1000 + i, f"61108{i:07d}",
                            "ENVÍO A NARIÑO" if i % 5 else None) for i in range(12000)])
        usuario = {"id": None, "rol": "admin"}
        tiempos = []
        for q in ("narino", "6110800011", "15.000", "zzzz", "14/07/2025") * 4:
            t = time.perf_counter()
            buscar.buscar(c, q, usuario, limite=8)
            tiempos.append((time.perf_counter() - t) * 1000)
        assert statistics.median(tiempos) < 150, tiempos
    finally:
        c.close()
