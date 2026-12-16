"""Informes, las rutas: pantalla, API nueva (comparativo, pagos por persona, comprobantes, revision antes de cerrar),
documentos para imprimir (informe del mes y relacion de entregas), carpeta del mes en ZIP y lo que ve el cajero.

Los datos son los de test_informes_servicio.armar_marzo (marzo de 2026), puestos en la base de la aplicacion.
"""
from __future__ import annotations

import io
import zipfile

import pytest
from openpyxl import load_workbook

from test_informes_servicio import armar_marzo

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n%prueba\n"
SIN_PERMISO = ("No tiene permiso para ver los informes ni la utilidad. Si lo necesita, pídale a la administradora "
               "que se lo habilite en Configuración.")
SOLO_ADMIN = "Esta acción solo la puede hacer un administrador."

RUTAS_CON_PERMISO = ["/api/informes/comparativo?anio=2026&mes=3", "/api/informes/beneficiarios?anio=2026&mes=3",
                     "/api/informes/beneficiarios?anio=2026", "/api/informes/comprobantes?anio=2026&mes=3",
                     "/api/informes/anual.xlsx?anio=2026"]
RUTAS_DE_LA_ADMINISTRADORA = ["/api/informes/mensual/revision?anio=2026&mes=3", "/api/meses/2026/3/paquete"]


@pytest.fixture
def marzo(admin, sql):
    return armar_marzo(sql)


def subir(cliente, nombre, contenido, tipo="image/jpeg", **campos):
    r = cliente.post("/api/adjuntos", files=[("archivos", (nombre, contenido, tipo))],
                     data={k: str(v) for k, v in campos.items()})
    assert r.status_code == 200, r.text
    return r.json()[0]["id"]


# ---------------------------------------------------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------------------------------------------------
def test_api_nueva_del_informe(admin, marzo):
    m = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()
    assert m["totales"]["ventas"] == 333000 and m["vendido"] == 356000
    assert m["cartera_al_cierre"]["valor"] == 8000 and m["mes_cerrado"] is None
    # la cartera al cierre, por cliente (la pantalla la muestra junto a los gastos fijos)
    assert [(x["cliente"], x["creditos"], x["valor"], x["desde"]) for x in m["cartera"]] == [
        ("Acme Service", 1, 8000, "2026-03-03")]
    # lo mismo para la lista corta de la pantalla: los primeros clientes, «otros» y lo que no tiene cliente aparte
    r = m["cartera_resumen"]
    assert ([c["cliente"] for c in r["clientes"]], r["otros"], r["sin_cliente"], r["n_clientes"]) == (
        ["Acme Service"], None, None, 1)
    c = admin.get("/api/informes/comparativo", params={"anio": 2026, "mes": 3}).json()
    assert c["filas"][0]["valores"]["este"] == 356000
    b = admin.get("/api/informes/beneficiarios", params={"anio": 2026, "mes": 3}).json()
    assert b["personas"][0]["nombre"] == "Jorge Albán"
    k = admin.get("/api/informes/comprobantes", params={"anio": 2026, "mes": 3}).json()
    assert k["saltos"] == [{"desde": 104, "hasta": 105, "cantidad": 2, "grande": False}]
    assert [o["numero"] for o in k["recibos"]["otros"]] == ["A-7"] and k["otros"] == []
    r = admin.get("/api/informes/mensual/revision", params={"anio": 2026, "mes": 3}).json()
    assert r["puede_cerrar"] is True and r["avisos"] == 4


def test_mes_cerrado_con_la_frase_de_la_banda(admin, marzo, sql):
    r = admin.post("/api/meses/2026/3/cerrar", json={"observaciones": "Entregado al contador"})
    assert r.status_code == 200, r.text
    sql("UPDATE meses_cerrados SET cerrado_en = '2026-04-03 10:00:00' WHERE anio = 2026 AND mes = 3")
    m = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()["mes_cerrado"]
    assert m["banda"] == "Marzo de 2026 está cerrado desde el 3 de abril"
    assert m["cerrado_por_nombre"] == "Administradora"
    assert m["observaciones"] == "Entregado al contador" and "totales" not in m   # la banda las muestra
    # la lista de meses cerrados trae la misma frase (la pantalla la usa en cualquier vista)
    (c,) = admin.get("/api/meses-cerrados").json()
    assert c["banda"] == m["banda"]
    r = admin.get("/api/informes/mensual/revision", params={"anio": 2026, "mes": 3}).json()
    assert r["puede_cerrar"] is False and r["cerrado"]["banda"] == m["banda"]


def test_fechas_y_meses_fuera_de_rango(admin):
    for url in ("/api/informes/comparativo?anio=2026&mes=13", "/api/informes/beneficiarios?anio=1999",
                "/api/informes/comprobantes?anio=2026&mes=0", "/api/informes/mensual/revision?anio=2100&mes=1",
                "/api/informes/anual.xlsx?anio=1", "/api/meses/2026/13/paquete", "/imprimir/informe/2026/13"):
        assert admin.get(url).status_code == 422, url
    r = admin.get("/imprimir/entregas", params={"desde": "2026-03-31", "hasta": "2026-03-01"},
                  headers={"Accept": "text/html"})
    assert r.status_code == 400 and "posterior" in r.text
    assert admin.get("/imprimir/entregas", params={"desde": "31/03/2026", "hasta": "2026-03-31"},
                     headers={"Accept": "text/html"}).status_code == 400


# ---------------------------------------------------------------------------------------------------------------------
# Lo que ve el cajero (F15) y lo que es solo de la administradora (F14)
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ruta", RUTAS_CON_PERMISO)
def test_cajero_sin_permiso_de_informes(admin, cajero, permisos, ruta):
    assert cajero.get(ruta).status_code == 200, ruta
    permisos(informes=False)
    r = cajero.get(ruta)
    assert r.status_code == 403 and r.json() == {"detail": SIN_PERMISO, "mensaje": SIN_PERMISO, "permiso": "informes"}
    assert admin.get(ruta).status_code == 200


@pytest.mark.parametrize("ruta", RUTAS_DE_LA_ADMINISTRADORA)
def test_revision_y_carpeta_solo_de_la_administradora(admin, cajero, ruta):
    r = cajero.get(ruta)
    assert r.status_code == 403 and r.json()["detail"] == SOLO_ADMIN
    assert admin.get(ruta).status_code == 200


def test_cajero_con_informes_y_sin_la_cartera_completa(admin, cajero, permisos, marzo):
    """«Cartera completa» apagada (F15): el cajero ve los informes con el total de la cartera, pero no la lista por
    cliente (ni en la pantalla, ni en el documento, ni en el Excel). Con la casilla, como la administradora."""
    con = cajero.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()
    assert [c["cliente"] for c in con["cartera"]] == ["Acme Service"] and con["cartera_resumen"]["n_clientes"] == 1
    permisos(cartera=False)
    m = cajero.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()
    assert m["cartera"] == [] and m["cartera_resumen"] is None
    assert m["cartera_al_cierre"] == {"fecha": "2026-03-31", "creditos": 1, "valor": 8000}     # el total sí
    doc = cajero.get("/imprimir/informe/2026/3").text
    assert "Acme Service" not in doc and "Créditos sin pagar" in doc
    libro = load_workbook(io.BytesIO(cajero.get("/api/informes/mensual.xlsx", params={"anio": 2026, "mes": 3}).content))
    assert "Cartera al cierre" not in libro.sheetnames
    assert not any(c.value == "Acme Service" for f in libro["Ingresos y egresos"].iter_rows() for c in f)
    # la administradora lo ve todo
    assert admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()["cartera"]
    assert "Acme Service" in admin.get("/imprimir/informe/2026/3").text


def test_documentos_sin_permiso_llevan_a_la_caja(cajero, permisos):
    assert cajero.get("/imprimir/informe/2026/3").status_code == 200
    permisos(informes=False)
    for ruta in ("/imprimir/informe/2026/3", "/imprimir/entregas?desde=2026-03-01&hasta=2026-03-31", "/informes"):
        r = cajero.get(ruta, follow_redirects=False)
        # la pantalla y los documentos llegan a la caja con el aviso de por qué (comun.ir_sin_permiso, QA1-cajero-17)
        assert r.status_code == 303 and r.headers["location"] == "/caja?sin-permiso=informes", ruta


# ---------------------------------------------------------------------------------------------------------------------
# Documentos (F12)
# ---------------------------------------------------------------------------------------------------------------------
def test_documento_del_informe_del_mes(admin, marzo):
    r = admin.get("/imprimir/informe/2026/3")
    assert r.status_code == 200 and r.template.name == "imprimir_informe.html"
    h = r.text
    assert "<h1>Ingresos y egresos de marzo de 2026</h1>" in h
    assert "Del 1 al 31 de marzo de 2026" in h
    for pieza in ("Ventas de contado", "Pagos de créditos", "Total ingresos", "Gastos del negocio", "Utilidad",
                  "Entregas a la propietaria", "Queda en el negocio", "Vendido a crédito", "Día por día",
                  "Acumulado del mes", "Gastos por categoría", "Ventas por categoría", "Por cuenta",
                  "Cartera al 31 de marzo de 2026", "Acme Service", "doc-firmas"):
        assert pieza in h, pieza
    assert "<i>$</i>333.000" in h and "<i>$</i>168.000" in h    # ventas de contado y queda (macro dinero)
    assert "por cobrar" not in h
    assert r.context["titulo"] == "Ingresos y egresos de marzo de 2026"


def test_documento_del_mes_en_curso_dice_la_cartera_de_hoy(admin):
    # El mes va en curso: la cartera es la de hoy, no la del último día del mes (que todavía no llega)
    from datetime import date

    from app.services.informes import dia_largo
    from app.util import hoy_local
    hoy = date.fromisoformat(hoy_local())
    h = admin.get(f"/imprimir/informe/{hoy.year}/{hoy.month}").text
    assert f"Cartera al {dia_largo(hoy)}" in h
    assert f"sin pagar al {dia_largo(hoy, False)}" in h
    if hoy.day < 28:
        assert "Cartera al 3" not in h and "Cartera al 28" not in h


def test_relacion_de_entregas_a_la_propietaria(admin, marzo):
    r = admin.get("/imprimir/entregas", params={"desde": "2026-03-01", "hasta": "2026-03-31"})
    assert r.status_code == 200 and r.template.name == "imprimir_entregas.html"
    h = r.text
    assert "<h1>Relación de entregas a la propietaria</h1>" in h
    assert "Del 1 al 31 de marzo de 2026" in h
    assert "Envío a la propietaria" in h and "Entrega de cierre" in h and "Pago a Jorge" not in h
    assert "$ 12.000" in h and "DOCE MIL PESOS M/CTE" in h and "Recibí" in h
    vacio = admin.get("/imprimir/entregas", params={"desde": "2026-05-01", "hasta": "2026-05-31"})
    assert vacio.status_code == 200 and "No hubo entregas" in vacio.text


# ---------------------------------------------------------------------------------------------------------------------
# Carpeta del mes (F14)
# ---------------------------------------------------------------------------------------------------------------------
def test_carpeta_del_mes_en_zip(app, admin, marzo, sql):
    subir(admin, "recibo.jpg", JPEG, movimiento_id=marzo["papeleria"])
    subir(admin, "planilla.pdf", PDF, "application/pdf", fecha="2026-03-20")
    borrado = subir(admin, "repetido.jpg", JPEG, movimiento_id=marzo["nomina"])
    sql("UPDATE adjuntos SET borrado_en = '2026-04-01 08:00:00' WHERE id = ?", (borrado,))
    temp = app.state.settings.temp_dir
    antes = sorted(p.name for p in temp.rglob("*")) if temp.exists() else []

    r = admin.get("/api/meses/2026/3/paquete")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    assert 'filename="carpeta_marzo_2026.zip"' in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    nombres = z.namelist()
    for esperado in ("Marzo de 2026/Informe de marzo de 2026.xlsx", "Marzo de 2026/Movimientos de marzo de 2026.xlsx",
                     "Marzo de 2026/Cartera al 31 de marzo de 2026.xlsx", "Marzo de 2026/Léame.txt"):
        assert esperado in nombres, nombres
    soportes = [n for n in nombres if n.startswith("Marzo de 2026/Soportes/")]
    assert len(soportes) == 2, soportes
    recibo = next(n for n in soportes if n.endswith("recibo.jpg"))
    assert recibo.startswith("Marzo de 2026/Soportes/2026-03-02 ") and "101" in recibo
    assert z.read(recibo) == JPEG
    assert any(n.endswith("planilla.pdf") for n in soportes)
    informe = load_workbook(io.BytesIO(z.read("Marzo de 2026/Informe de marzo de 2026.xlsx")))
    assert {"Ingresos y egresos", "Comparativo", "Movimientos"} <= set(informe.sheetnames)
    cartera = load_workbook(io.BytesIO(z.read("Marzo de 2026/Cartera al 31 de marzo de 2026.xlsx"))).active
    textos = [c.value for f in cartera.iter_rows() for c in f if isinstance(c.value, str)]
    assert "Acme Service" in textos and "Notaría Segunda" not in textos
    leame = z.read("Marzo de 2026/Léame.txt").decode("utf-8")
    assert "no está cerrado" in leame
    # nada queda en la carpeta temporal de los datos
    despues = sorted(p.name for p in temp.rglob("*")) if temp.exists() else []
    assert despues == antes


# ---------------------------------------------------------------------------------------------------------------------
# Pantalla
# ---------------------------------------------------------------------------------------------------------------------
def test_pantalla_de_informes(admin, cajero):
    r = admin.get("/informes")
    assert r.status_code == 200 and r.template.name == "informes.html"
    h = r.text
    assert "js/informes.js" in h and "css/paginas/informes.css" in h
    assert 'x-data="informes"' in h
    for vista in ("Mes", "Año", "Comparar", "Pagos por persona", "Comprobantes"):
        assert f">{vista}<" in h, vista
    assert "Cerrar el mes" in h                      # la administradora
    assert "Cerrar el mes" not in cajero.get("/informes").text
    # la vista de la dirección llega marcada desde el servidor (sin saltos al cargar); una vista desconocida es «Mes»
    assert r.context["vista"] == "mes"
    assert admin.get("/informes", params={"vista": "comparar"}).context["vista"] == "comparar"
    assert admin.get("/informes", params={"vista": "otra"}).context["vista"] == "mes"
