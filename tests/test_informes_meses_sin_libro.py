"""Informes: un mes que solo tiene créditos (sin el libro del mes, p. ej. los de la hoja de cartera de otro libro).

Con los datos reales, de enero a junio de 2026 solo están los créditos de la cartera importada con el libro de julio:
no hay ventas de contado, pagos ni gastos. Ese mes:
- en Mes sigue mostrando sus créditos y su cartera, con el aviso de mes incompleto (y el mes siguiente avisa que el
  anterior tiene datos incompletos);
- en Comparar va con «—» y su nota, no entra en el promedio ni en la referencia por día de la semana;
- en Año su dinero va con «—», menos lo vendido a crédito; el acumulado del año dice qué meses no tienen el libro.

Datos: marzo de 2025 completo (contado, un crédito pagado, un gasto, una entrega), abril de 2025 con solo tres créditos
sin pagar y mayo de 2025 completo.
"""
from __future__ import annotations

import io
from datetime import date

import pytest
from openpyxl import load_workbook

from app import db
from app.config import APP_DIR
from app.services import informes

DESPUES = date(2025, 12, 7)             # todos los meses ya terminaron
SIN_LIBRO = "con solo créditos, sin el libro del mes"


def armar(ejecutar) -> dict:
    cat = {r["clave"]: r["id"] for r in ejecutar("SELECT id, clave FROM categorias", ())}
    cta = {r["clave"]: r["id"] for r in ejecutar("SELECT id, clave FROM cuentas", ())}
    cliente = ejecutar("INSERT INTO terceros(nombre, nombre_norm, tipo) VALUES ('Cliente Uno', 'cliente uno', "
                       "'cliente') RETURNING id", ())[0]["id"]

    def mov(fecha, tipo, valor, cuenta="efectivo", categoria="envios", **campos):
        datos = {"fecha": fecha, "tipo": tipo, "valor": valor, "cuenta_id": cta[cuenta] if cuenta else None,
                 "categoria_id": cat[categoria] if categoria else None, **campos}
        marcas = ", ".join("?" * len(datos))
        return ejecutar(f"INSERT INTO movimientos({', '.join(datos)}) VALUES ({marcas}) RETURNING id",
                        tuple(datos.values()))[0]["id"]

    # marzo de 2025, completo: ventas los lunes 3, 10, 17, 24 y 31; un crédito el miércoles 5, pagado el 20
    for dia in (3, 10, 17, 24, 31):
        mov(f"2025-03-{dia:02d}", "ingreso", 100000, guia=f"M{dia}")
    credito = mov("2025-03-05", "ingreso", 20000, None, es_credito=1, tercero_id=cliente, cobrado_en="2025-03-20",
                  guia="MC")
    pago = mov("2025-03-20", "ingreso", 20000, categoria="recaudo", tercero_id=cliente, origen="cobro")
    ejecutar("UPDATE movimientos SET pagado_con_id = ? WHERE id = ?", (pago, credito))
    mov("2025-03-10", "egreso", 30000, categoria="papeleria", comprobante="1")
    mov("2025-03-24", "egreso", 50000, categoria="propietaria", comprobante="2")
    # abril de 2025: solo créditos sin pagar, los viernes 4, 11 y 25
    for dia, valor in ((4, 7000), (11, 9000), (25, 11000)):
        mov(f"2025-04-{dia:02d}", "ingreso", valor, None, es_credito=1, tercero_id=cliente, guia=f"A{dia}")
    # mayo de 2025, completo: ventas los viernes 2 y 30 y el jueves 15, y un gasto
    for dia in (2, 15, 30):
        mov(f"2025-05-{dia:02d}", "ingreso", 60000, guia=f"Y{dia}")
    mov("2025-05-15", "egreso", 10000, categoria="papeleria", comprobante="3")
    return {"cat": cat, "cta": cta}


@pytest.fixture
def datos(conn):
    d = armar(lambda s, p: db.filas(conn, s, p))
    conn.commit()
    return d


def _fila(comp, clave):
    return next(f for f in comp["filas"] if f["clave"] == clave)


# ---------------------------------------------------------------------------------------------------------------------
# Mes: sigue con sus créditos y su cartera, con el aviso
# ---------------------------------------------------------------------------------------------------------------------
def test_el_mes_con_solo_creditos_sale_incompleto_con_sus_creditos_y_su_cartera(conn, datos):
    m = informes.mensual(conn, 2025, 4, DESPUES)
    cob = m["cobertura"]
    assert cob["con_datos"] is True and cob["solo_creditos"] is True
    assert cob["incompleto"] is True and cob["nota"] == SIN_LIBRO
    assert m["vendido"] == 27000 and m["totales"]["creditos"] == 27000 and m["totales"]["ingresos"] == 0
    assert m["cartera_al_cierre"] == {"fecha": "2025-04-30", "creditos": 3, "valor": 27000}
    assert m["creditos_sin_pagar"] == {"creditos": 3, "valor": 27000}
    # el mes siguiente avisa que el anterior tiene datos incompletos
    mayo = informes.mensual(conn, 2025, 5, DESPUES)["comparacion"]
    assert mayo["incompleto"] is True and mayo["nota"] == f"mes incompleto: {SIN_LIBRO}"
    # un mes normal, igual que antes
    marzo = informes.mensual(conn, 2025, 3, DESPUES)["cobertura"]
    assert (marzo["incompleto"], marzo["solo_creditos"], marzo["nota"]) == (False, False, "")


def test_el_mes_en_curso_con_solo_creditos_no_se_marca(conn, datos):
    cob = informes.mensual(conn, 2025, 4, date(2025, 4, 20))["cobertura"]
    assert cob["en_curso"] is True and cob["incompleto"] is False and cob["nota"] == "en curso, hasta el 20"


# ---------------------------------------------------------------------------------------------------------------------
# Comparar
# ---------------------------------------------------------------------------------------------------------------------
def test_comparar_el_mes_sin_libro_va_con_raya_y_fuera_del_promedio(conn, datos):
    c = informes.comparativo(conn, 2025, 5, DESPUES)
    este, anterior, pasado, promedio = c["columnas"]
    assert este["con_datos"] is True and este["nota"] == ""
    assert anterior["titulo"] == "Abril de 2025"
    assert anterior["con_datos"] is False and anterior["incompleto"] is True and anterior["solo_creditos"] is True
    assert anterior["nota"] == f"mes incompleto: {SIN_LIBRO}"
    for f in c["filas"]:
        assert f["valores"]["anterior"] is None, f["clave"]
    assert pasado["nota"] == "sin datos"
    # el promedio usa solo marzo (completo): abril no entra y se dice
    assert promedio["meses_usados"] == ["Marzo de 2025"] and promedio["meses_sin_libro"] == ["Abril de 2025"]
    assert promedio["nota"] == "1 mes completo; sin contar 1 con solo créditos"
    assert _fila(c, "vendido")["valores"]["promedio"] == 520000           # 5 ventas de 100.000 y el crédito
    assert _fila(c, "recibido")["valores"]["promedio"] == 520000           # 500.000 de contado y el pago
    assert _fila(c, "parte_credito")["valores"]["promedio"] == pytest.approx(20000 / 520000)
    # por día de la semana: la referencia es la de marzo; los créditos de abril (viernes) no cuentan
    semana = {d["dia"]: d for d in c["por_dia_semana"]}
    assert semana["viernes"]["este"]["vendido"] == 120000 and semana["viernes"]["referencia"] is None
    assert semana["lunes"]["referencia"] == {"dias": 5, "vendido": 500000, "promedio": 100000}
    # por forma de pago: abril va con «—», como en la tabla
    assert all(p["anterior"] is None and p["parte_anterior"] is None for p in c["por_forma_pago"])
    # el acumulado dice qué meses no tienen el libro
    acu = c["acumulado_anio"]
    assert acu["nota"] == ("del 1 de enero al 31 de mayo, frente al mismo período de 2024 (sin datos); "
                           "2025 no tiene el libro de enero, febrero y abril")
    assert acu["meses_sin_libro"][2025] == [1, 2, 4]


def test_comparar_el_mismo_mes_del_anio_pasado_sin_libro(conn, datos):
    c = informes.comparativo(conn, 2026, 4, date(2026, 12, 7))
    pasado = c["columnas"][2]
    assert pasado["titulo"] == "Abril de 2025" and pasado["con_datos"] is False
    assert pasado["nota"] == f"mes incompleto: {SIN_LIBRO}"
    assert _fila(c, "vendido")["valores"]["anio_pasado"] is None


def test_comparar_el_mes_sin_libro_como_este_mes_sigue_con_sus_cifras(conn, datos):
    este = informes.comparativo(conn, 2025, 4, DESPUES)["columnas"][0]
    assert este["con_datos"] is True and este["nota"] == f"mes incompleto: {SIN_LIBRO}"


def test_comparar_en_curso_tambien_deja_fuera_el_mes_sin_libro(conn, datos):
    c = informes.comparativo(conn, 2025, 5, date(2025, 5, 12))
    anterior, promedio = c["columnas"][1], c["columnas"][3]
    assert (anterior["desde"], anterior["hasta"]) == ("2025-04-01", "2025-04-12")
    assert anterior["con_datos"] is False and anterior["nota"] == f"mes incompleto: {SIN_LIBRO}"
    assert promedio["meses_usados"] == ["Marzo de 2025"]


def test_comparar_meses_normales_igual_que_antes(conn, datos):
    c = informes.comparativo(conn, 2025, 4, DESPUES)
    anterior = c["columnas"][1]
    assert anterior["titulo"] == "Marzo de 2025" and anterior["con_datos"] is True and anterior["nota"] == ""
    assert _fila(c, "vendido")["valores"]["anterior"] == 520000


# ---------------------------------------------------------------------------------------------------------------------
# Año
# ---------------------------------------------------------------------------------------------------------------------
def test_anio_marca_el_mes_sin_libro(conn, datos):
    a = informes.anual(conn, 2025, DESPUES)
    marzo, abril, mayo = a["meses"][2:5]
    assert (abril["con_datos"], abril["con_libro"], abril["nota"]) == (True, False, SIN_LIBRO)
    assert abril["creditos"] == 27000 and abril["ventas"] == 0
    assert (marzo["con_libro"], marzo["nota"], mayo["con_libro"], mayo["nota"]) == (True, "", True, "")
    assert a["meses"][0]["con_libro"] is False and a["meses"][0]["nota"] == ""         # enero: sin datos, sin nota
    assert a["nota_sin_libro"] == "Abril tiene solo créditos, sin el libro del mes: sus demás cifras van con «—»."
    assert a["totales"]["creditos"] == 47000                                           # el de marzo y los de abril
    # el mes en curso todavía se está registrando: no se marca
    a = informes.anual(conn, 2025, date(2025, 4, 20))
    assert a["meses"][3]["con_libro"] is True and a["meses"][3]["nota"] == "" and a["nota_sin_libro"] == ""


def test_varios_meses_sin_libro_en_el_aviso():
    assert informes._meses_texto([1, 2, 3, 4, 5, 6]) == "enero a junio"
    assert informes._meses_texto([1, 2]) == "enero y febrero"
    assert informes._meses_texto([1, 2, 4]) == "enero, febrero y abril"
    assert informes._meses_texto([9]) == "septiembre"
    # meses sueltos: cada tramo seguido de 3 o más se resume (revisión con los datos reales: la lista se hacía larga)
    assert informes._meses_texto([1, 2, 3, 4, 5, 6, 8, 9, 10, 11]) == "enero a junio y agosto a noviembre"
    assert informes._meses_texto([1, 2, 3, 5]) == "enero a marzo y mayo"
    assert informes._meses_texto([2, 4, 5, 6, 7, 11, 12]) == "febrero, abril a julio, noviembre y diciembre"


def test_el_mes_siguiente_no_compara_su_franja_con_un_mes_sin_libro(conn, datos):
    # La franja de Mes decía «+1.374 % frente a junio» aunque junio solo tenía créditos: ahora vuelve a su nota de
    # siempre, como Comparar, que ya no usa ese mes.
    assert informes.mensual(conn, 2025, 5, DESPUES)["comparacion"]["solo_creditos"] is True
    assert informes.mensual(conn, 2025, 4, DESPUES)["comparacion"]["solo_creditos"] is False
    js = (APP_DIR / "static" / "js" / "informes.js").read_text(encoding="utf-8")
    assert "if (!base || m.comparacion.solo_creditos) return '';" in js


def test_la_grafica_del_anio_no_dice_gastos_en_un_mes_sin_libro():
    # La lectura de la gráfica decía «Gastos $ 0» en esos meses mientras la tabla de abajo decía «—».
    js = (APP_DIR / "static" / "js" / "informes.js").read_text(encoding="utf-8")
    assert "libro: x.con_libro !== false || !x.con_datos," in js
    assert "if (x.libro === false) return `${nombre}: vendido a crédito ${pesos(x.vendido)}, sin el libro del mes`;" in js
    html = (APP_DIR / "templates" / "informes.html").read_text(encoding="utf-8")
    assert '<span x-show="!lecturaAnio.sin && lecturaAnio.libro">Gastos <span x-pesos="lecturaAnio.g"></span></span>' in html
    assert '<span x-show="!lecturaAnio.sin && !lecturaAnio.libro">sin el libro del mes</span>' in html


def test_la_pantalla_del_anio_pone_raya_menos_en_lo_vendido_a_credito():
    texto = (APP_DIR / "templates" / "informes.html").read_text(encoding="utf-8")
    assert "x.con_datos && (x.con_libro || clave === 'creditos') ? x[clave] : null" in texto
    assert "a.meses[i].con_datos && a.meses[i].con_libro ? (v ? numero(v) : '0') : '—'" in texto
    assert "x.con_datos && x.con_libro ? numero(x.gastos) : '—'" in texto
    assert 'x-show="a.nota_sin_libro" x-text="a.nota_sin_libro"' in texto
    # el acumulado: la nota del servidor ya dice «(sin datos)» y los meses sin libro
    assert 'x-text="c.acumulado_anio.nota"' in texto


# ---------------------------------------------------------------------------------------------------------------------
# API y Excel (con la fecha de hoy: 2025 ya pasó)
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def datos_api(admin, sql):
    return armar(sql)


def test_api_y_excel_del_anio(admin, datos_api):
    r = admin.get("/api/informes/anual", params={"anio": 2025})
    assert r.status_code == 200
    abril = r.json()["meses"][3]
    assert (abril["con_datos"], abril["con_libro"], abril["nota"]) == (True, False, SIN_LIBRO)
    r = admin.get("/api/informes/anual.xlsx", params={"anio": 2025})
    assert r.status_code == 200
    libro = load_workbook(io.BytesIO(r.content))
    ws = libro["Resumen del año"]
    assert ws["A3"].value == "Abril tiene solo créditos, sin el libro del mes: sus demás cifras quedan en blanco."
    filas = {f[0].value: [c.value for c in f[1:]] for f in ws.iter_rows(min_row=5)}
    assert filas["Abril"] == [None] * 7 + [27000]
    assert filas["Marzo"][0] == 500000 and filas["Mayo"][0] == 180000
    total = next([c.value for c in f] for f in libro["Gastos por categoría"].iter_rows() if f[0].value == "Total gastos")
    assert total[3] == 30000 and total[4] is None and total[5] == 10000


def test_excel_del_mes_comparativo_con_la_nota_y_en_blanco(admin, datos_api):
    r = admin.get("/api/informes/mensual.xlsx", params={"anio": 2025, "mes": 5})
    assert r.status_code == 200
    comp = load_workbook(io.BytesIO(r.content))["Comparativo"]
    textos = [c.value for f in comp.iter_rows() for c in f if isinstance(c.value, str)]
    assert f"mes incompleto: {SIN_LIBRO}" in textos
    assert any(t.startswith("Acumulado del año") and "2025 no tiene el libro de enero, febrero y abril" in t
               for t in textos)
    vendido = next([c.value for c in f] for f in comp.iter_rows() if f[0].value == "Vendido")
    assert vendido[1:5] == [180000, None, None, 520000]
    # la hoja «Ingresos y egresos» compara con abril: lo avisa como la pantalla
    estado = load_workbook(io.BytesIO(r.content))["Ingresos y egresos"]
    assert estado["A3"].value == f"Abril tiene datos incompletos ({SIN_LIBRO}): la variación puede engañar."
    # un mes que se compara con uno completo no lleva el aviso
    r = admin.get("/api/informes/mensual.xlsx", params={"anio": 2025, "mes": 4})
    assert load_workbook(io.BytesIO(r.content))["Ingresos y egresos"]["A3"].value is None
