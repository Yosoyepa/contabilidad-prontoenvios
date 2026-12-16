"""Correcciones del importador (hallazgos IMP-01 a IMP-12 y SER-12 de la revisión del 6 dic 2026).

Cada prueba reproduce el caso de la revisión con un libro pequeño escrito en tmp_path (las ayudas son las de
test_importers.py) y dice lo que debe pasar.
"""
from __future__ import annotations

import time
import zipfile
from datetime import datetime

import pytest

from app.importers import ErrorFormato, commit, deshacer, detectar_plantilla, preview
from app.importers.runner import detalle
from app.importers import plataforma
from app.services import cartera
from app.services import movimientos as mv
from test_importers import F, _contar, _movs, celdas_caja_completa, dia_simple, escribir_xlsx, libro_mensual, tabla


def _dias(pv) -> dict:
    return {d["hoja"]: d for d in pv["dias"]}


def _avisos(r) -> str:
    return " | ".join(r["advertencias"])


def _con_combinadas(ruta, hoja_n: int, rangos: list[str]):
    """Agrega <mergeCells> a la hoja n (1, 2...) de un libro escrito con escribir_xlsx."""
    with zipfile.ZipFile(ruta) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    nombre = f"xl/worksheets/sheet{hoja_n}.xml"
    xml = partes[nombre].decode("utf-8")
    combinadas = "".join(f'<mergeCell ref="{r}"/>' for r in rangos)
    xml = xml.replace("</sheetData>", f'</sheetData><mergeCells count="{len(rangos)}">{combinadas}</mergeCells>')
    partes[nombre] = xml.encode("utf-8")
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        for n, datos in partes.items():
            z.writestr(n, datos)
    return ruta


# ---------------------------------------------------------------------------------------------------------------------
# IMP-01: la fila de sumas sin la palabra TOTAL no es una venta
# ---------------------------------------------------------------------------------------------------------------------
def test_imp01_fila_de_sumas_sin_rotulo_no_se_importa(conn, tmp_path):
    celdas = tabla([
        ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
        [1, 6110841500001, None, 10000, None, None],
        [2, 6110841500002, "ANA DEBE", None, None, 8000],
        [3, 6110841500003, None, None, 4000, None],
        # la fila de sumas de una hoja antigua: sin rótulo y con el SUM de cada columna
        [None, None, None, F("SUM(D2:D4)", 10000), F("SUM(E2:E4)", 9000), F("SUM(F3:F4)", 8000)],
    ])
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"29-10-2024": celdas})
    pv = preview(conn, ruta)
    (d,) = pv["dias"]
    assert (d["n_movimientos"], d["ingresos"], d["creditos"]) == (3, 14000, 8000)
    avisos = " | ".join(d["advertencias"])
    assert "NEQUI" in avisos and "$ 9.000" in avisos and "$ 4.000" in avisos      # el total de Excel no cuadra
    r = commit(conn, ruta)
    assert r["movimientos"] == 3
    assert not [m for m in _movs(conn) if m["ref_origen"].endswith("5")]          # nada de la fila 5


def test_imp01_formula_dentro_del_bloque_no_se_importa(conn, tmp_path):
    celdas = tabla([
        ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
        [1, 6110841600001, None, 10000, None, None],
        [2, 6110841600002, None, F("D2", 10000), None, None],                     # copia de otra celda
        ["TOTAL", None, None, F("SUM(D2:D3)", 20000), F("SUM(E2:E3)", 0), F("SUM(F2:F3)", 0)],
    ])
    dia = preview(conn, escribir_xlsx(tmp_path / "caja.xlsx", {"30-10-2024": celdas}))["dias"][0]
    assert dia["n_movimientos"] == 1
    assert any("D3" in a and "fórmula" in a for a in dia["advertencias"])


# ---------------------------------------------------------------------------------------------------------------------
# IMP-02: el pago de un crédito escrito como venta otro día queda como pago de ese crédito
# ---------------------------------------------------------------------------------------------------------------------
def test_imp02_pago_de_credito_sin_texto_se_une_con_el_credito(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "04-10-2024": dia_simple([(6110842500001, "dr Mario Ruiz", None, None, 10000),
                                  (6110842500002, "dr Mario Ruiz", None, None, 60000)]),
        "05-10-2024": dia_simple([(6110842500001, "dia viernes", 10000, None, None),       # pago sin decir «crédito»
                                  (6110842500002, None, None, 60000, None),                 # pago por Nequi
                                  (6110842500003, None, 7000, None, None)]),                # una venta de verdad
    })
    pv = preview(conn, ruta)
    assert pv["totales"]["pagos_de_credito"] == 2
    assert any("2 ventas" in a and "pago de un crédito" in a for a in pv["advertencias"])
    assert pv["totales"]["ingresos"] == 77000           # los pagos son dinero que entra, pero no ventas nuevas
    r = commit(conn, ruta)
    assert (r["creditos_enlazados"], r["pagos_de_credito"]) == (2, 2)
    movs = {(m["fecha"], m["valor"]): m for m in _movs(conn)}
    credito = movs[("2024-10-04", 10000)]
    pago = movs[("2024-10-05", 10000)]
    assert (pago["cat"], pago["tercero"]) == ("recaudo", credito["tercero"])
    assert (credito["pagado_con_id"], credito["cobrado_en"]) == (pago["id"], "2024-10-05")
    assert movs[("2024-10-05", 60000)]["cat"] == "recaudo"
    assert movs[("2024-10-05", 7000)]["cat"] == "envios"


def test_imp02_el_credito_de_otra_importacion_tambien_se_une(conn, tmp_path):
    a = escribir_xlsx(tmp_path / "a.xlsx", {"01-10-2024": dia_simple([(6110842600001, "FULANA", None, None, 12000)])})
    b = escribir_xlsx(tmp_path / "b.xlsx", {"03-10-2024": dia_simple([(6110842600001, None, 12000, None, None)])})
    commit(conn, a)
    r = commit(conn, b)
    assert (r["creditos_enlazados"], r["pagos_de_credito"]) == (1, 1)
    credito = next(m for m in _movs(conn) if m["es_credito"])
    assert credito["cobrado_en"] == "2024-10-03"


def test_imp02_valor_distinto_no_se_une_y_se_avisa(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "06-11-2024": dia_simple([(6110842700001, "LUIS DEBE", None, None, 10000)]),
        "07-11-2024": dia_simple([(6110842700001, "pago credito LUIS 07 nov", 12000, None, None)]),
    })
    r = commit(conn, ruta)
    assert r["creditos_enlazados"] == 0
    assert any("6110842700001" in a and "$ 12.000" in a and "$ 10.000" in a for a in r["advertencias"])


# ---------------------------------------------------------------------------------------------------------------------
# IMP-03 / IMP-04: reemplazar solo lo que cambió y avisar lo que cambió al omitir
# ---------------------------------------------------------------------------------------------------------------------
def _dos_versiones(tmp_path):
    v1 = escribir_xlsx(tmp_path / "caja_v1.xlsx", {
        "05-10-2024": dia_simple([(6110843500001, None, 10000, None, None)]),
        "06-10-2024": dia_simple([(6110843500002, None, 7000, None, None)], [("tinto", 1000, None)]),
    }, modificado=datetime(2024, 10, 6, 20, 0))
    v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {
        "05-10-2024": dia_simple([(6110843500001, None, 10000, None, None),
                                  (6110843500003, None, 2000, None, None)]),
        "06-10-2024": dia_simple([(6110843500002, None, 7000, None, None)], [("tinto", 1000, None)]),
    }, modificado=datetime(2024, 10, 8, 20, 0))
    return v1, v2


def test_imp03_reemplazar_no_toca_los_dias_iguales(conn, tmp_path):
    v1, v2 = _dos_versiones(tmp_path)
    r1 = commit(conn, v1)
    tinto = next(m for m in _movs(conn) if m["valor"] == 1000)
    with conn:
        mv.actualizar(conn, tinto["id"], {"descripcion": "Tinto para clientes"})
    pv = preview(conn, v2, {"modo_duplicados": "reemplazar"})
    dias = _dias(pv)
    assert (dias["05-10-2024"]["estado"], dias["05-10-2024"]["importar"]) == ("diferente", True)
    assert (dias["06-10-2024"]["estado"], dias["06-10-2024"]["importar"]) == ("duplicado", False)
    antes = dias["05-10-2024"]["antes"]
    assert (antes["n_movimientos"], antes["ingresos"]) == (1, 10000)
    assert (dias["05-10-2024"]["n_movimientos"], dias["05-10-2024"]["ingresos"]) == (2, 12000)
    r = commit(conn, v2, {"modo_duplicados": "reemplazar"})
    assert (r["dias_reemplazados"], r["movimientos_reemplazados"], r["dias_importados"]) == (1, 1, 1)
    # el día igual se quedó como estaba, con lo que se corrigió en el programa
    assert conn.execute("SELECT descripcion, importacion_id FROM movimientos WHERE id = ?",
                        (tinto["id"],)).fetchone()[:] == ("Tinto para clientes", r1["importacion_id"])


def test_imp03_dia_con_trabajo_hecho_no_se_reemplaza_sin_pedirlo_y_lo_hecho_se_conserva(conn, tmp_path):
    v1, v2 = _dos_versiones(tmp_path)
    commit(conn, v1)
    venta = next(m for m in _movs(conn) if m["valor"] == 10000)
    with conn:
        mv.anular(conn, venta["id"], "Guía enviada mal")
    pv = preview(conn, v2, {"modo_duplicados": "reemplazar"})
    d = _dias(pv)["05-10-2024"]
    assert (d["estado"], d["importar"], d["protegido"]) == ("diferente", False, True)
    assert any("anulado" in t for t in d["trabajo"])
    r = commit(conn, v2, {"modo_duplicados": "reemplazar"})
    assert r["dias_reemplazados"] == 0
    # incluido a mano: se reemplaza y la anulación pasa al movimiento igual del archivo nuevo
    r = commit(conn, v2, {"modo_duplicados": "reemplazar", "incluir": ["caja_diaria|05-10-2024"]})
    assert r["dias_reemplazados"] == 1
    nueva = next(m for m in _movs(conn, r["importacion_id"]) if m["valor"] == 10000)
    assert (nueva["anulado"], nueva["motivo_anulacion"]) == (1, "Guía enviada mal")
    assert r["trabajo_traspasado"]["anulados"] == 1


def test_imp03_un_archivo_mas_viejo_no_reemplaza_sin_pedirlo(conn, tmp_path):
    v1, v2 = _dos_versiones(tmp_path)
    commit(conn, v2)
    pv = preview(conn, v1, {"modo_duplicados": "reemplazar"})
    d = _dias(pv)["05-10-2024"]
    assert (d["estado"], d["importar"], d["protegido"]) == ("diferente", False, True)
    assert "antes" in d["motivo"] and "06-10-2024" in d["motivo"]
    assert commit(conn, v1, {"modo_duplicados": "reemplazar"})["dias_reemplazados"] == 0
    assert sorted(m["valor"] for m in _movs(conn)) == [1000, 2000, 7000, 10000]


@pytest.mark.parametrize("modo", ["omitir", "reemplazar"])
def test_version_anterior_del_libro_se_avisa_como_tal(conn, tmp_path, modo):
    """Carga real: al importar una copia vieja del libro el aviso decía que «el libro cambió» y mandaba a reemplazar,
    lo que cambiaría lo nuevo por lo viejo. Debe decir que esos días ya vinieron de una versión más nueva."""
    v1, v2 = _dos_versiones(tmp_path)
    commit(conn, v2)
    pv = preview(conn, v1, {"modo_duplicados": modo})
    assert pv["totales"]["dias_version_vieja"] == 1
    assert not any("Reemplazar" in a or "cambió" in a for a in pv["advertencias"])
    aviso = next(a for a in pv["advertencias"] if "versión más nueva" in a)
    assert "05-10-2024" in aviso and "06-10-2024" in aviso and "08-10-2024" in aviso
    r = commit(conn, v1, {"modo_duplicados": modo})
    assert (r["omitidos"]["version_vieja"], r["omitidos"]["cambiados"], r["omitidos"]["protegidos"]) == (1, 0, 0)
    assert not any("Reemplazar" in a or "cambió" in a for a in r["advertencias"])
    assert any("versión más nueva" in a and "05-10-2024" in a for a in r["advertencias"])
    assert sorted(m["valor"] for m in _movs(conn)) == [1000, 2000, 7000, 10000]


def test_imp04_omitir_avisa_aparte_los_dias_que_cambiaron(conn, tmp_path):
    v1, v2 = _dos_versiones(tmp_path)
    commit(conn, v1)
    pv = preview(conn, v2)
    assert (pv["totales"]["dias_cambiados"], pv["totales"]["dias_duplicados"]) == (1, 1)
    assert any("cambió" in a and "05-10-2024" in a for a in pv["advertencias"])
    r = commit(conn, v2)
    assert (r["omitidos"]["cambiados"], r["omitidos"]["duplicados"]) == (1, 1)
    aviso = next(a for a in r["advertencias"] if "cambió" in a)
    assert "05-10-2024" in aviso and "1" in aviso and "2" in aviso and "Reemplazar" in aviso
    assert not any("ya estaban importados y se omitieron" in a and "2 días" in a for a in r["advertencias"])


# ---------------------------------------------------------------------------------------------------------------------
# IMP-05: las entregas de turno no son el conteo del cierre
# ---------------------------------------------------------------------------------------------------------------------
def _caja_con_cuadre(*renglones):
    celdas = tabla([
        ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
        [1, 6110845500001, None, 584900, None, None],
        ["TOTAL", None, None, F("SUM(D2:D2)", 584900), F("SUM(E2:E2)", 0), F("SUM(F2:F2)", 0)],
    ])
    celdas.update(tabla([["GASTOS"], ["DETALLE", "EFECTIVO", "NEQUI"], ["TOTAL GASTOS", 0, 0], [None],
                         ["EFECTIVO", F("D3", 584900)], ["TOTAL", F("I7", 584900)], *renglones], "H3"))
    return celdas


def test_imp05_entrega_de_turno_no_inventa_faltante(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx",
                         {"20-11-2024": _caja_con_cuadre(["entrega efectivo mañana Camila", 254000])})
    commit(conn, ruta)
    c = conn.execute("SELECT * FROM cierres WHERE fecha = '2024-11-20'").fetchone()
    assert (c["efectivo_esperado"], c["efectivo_contado"], c["diferencia"]) == (584900, None, None)
    assert "254.000" in c["observaciones"]


def test_entregas_a_la_propietaria_se_cuentan_aparte_de_los_gastos(conn, tmp_path):
    """Glosario: la entrega no es un gasto. La vista previa y el resumen la dicen aparte (sigue dentro de «egresos»)."""
    celdas = tabla([
        ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
        [1, 6110845600001, None, 584900, None, None],
        ["TOTAL", None, None, F("SUM(D2:D2)", 584900), F("SUM(E2:E2)", 0), F("SUM(F2:F2)", 0)],
    ])
    celdas.update(tabla([["GASTOS"], ["DETALLE", "EFECTIVO", "NEQUI"], ["tinto", 2000, None],
                         ["TOTAL GASTOS", F("SUM(I5:I5)", 2000), 0], [None],
                         ["EFECTIVO", F("D3", 584900)], ["GASTOS", F("I6", 2000)], ["ENTREGAS", 300000],
                         ["TOTAL", F("I8-I9-I10", 282900)]], "H3"))
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"21-11-2024": celdas})
    pv = preview(conn, ruta)
    (d,) = pv["dias"]
    assert (d["egresos"], d["entregas"]) == (302000, 300000)
    assert (pv["totales"]["egresos"], pv["totales"]["entregas"]) == (302000, 300000)
    r = commit(conn, ruta)
    assert (r["egresos"], r["entregas"]) == (302000, 300000)


def test_dias_distintos_cuenta_cada_fecha_una_vez(conn, tmp_path):
    """El libro del mes trae el mismo día en varias partes (la hoja del día, control bancos, el resumen): la pantalla
    dice cuántas fechas distintas se importan («Importar 5 días»), no cuántas partes (8)."""
    ruta = libro_mensual(tmp_path / "INGRESOS Y EGRESOS  JULIO - 2026 .xlsm")
    pv = preview(conn, ruta)
    assert (pv["totales"]["dias"], pv["totales"]["dias_distintos"]) == (8, 5)
    r = commit(conn, ruta)
    assert (r["dias_importados"], r["dias_distintos"]) == (8, 5)
    d = detalle(conn, r["importacion_id"])        # «Deshacer» dice los mismos días que se importaron
    assert (d["dias"], d["dias_distintos"]) == (8, 5)
    otra = commit(conn, ruta)                     # todo ya estaba: nada nuevo
    assert (otra["dias_importados"], otra["dias_distintos"]) == (0, 0)
    reporte = tmp_path / "reporte.csv"
    reporte.write_text("Guía;Destino;Total;sender_name;reseiver_name\n6110841234567;PASTO; 3.000 ;A;B\n",
                       encoding="utf-8")
    assert commit(conn, reporte)["dias_distintos"] == 0


@pytest.mark.parametrize("renglon, diferencia",[(["FALTANTE", 1500], -1500), (["SOBRA", 2000], 2000),
                                                 (["sobrante", 300], 300)])
def test_imp05_faltante_o_sobrante_escrito_en_la_hoja(conn, tmp_path, renglon, diferencia):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"13-11-2024": _caja_con_cuadre(renglon)})
    commit(conn, ruta)
    c = conn.execute("SELECT * FROM cierres WHERE fecha = '2024-11-13'").fetchone()
    assert (c["diferencia"], c["efectivo_contado"]) == (diferencia, 584900 + diferencia)


# ---------------------------------------------------------------------------------------------------------------------
# IMP-06: días posteriores a la última vez que se guardó el libro
# ---------------------------------------------------------------------------------------------------------------------
def test_imp06_dia_posterior_al_guardado_queda_para_revisar(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "16-07-2026": dia_simple([(6110846500001, None, 10000, None, None)]),
        "21-07-2026": dia_simple([], [("comprobante 2928", 12500, None)]),
    }, modificado=datetime(2026, 7, 17, 15, 40))
    pv = preview(conn, ruta)
    d = _dias(pv)["21-07-2026"]
    assert (d["fecha"], d["revisar"], d["importar"]) == ("2026-07-21", True, False)
    assert "posterior" in d["motivo"] and "17-07-2026" in d["motivo"]
    assert pv["totales"]["dias_revisar"] == 1
    r = commit(conn, ruta)
    assert (r["dias_importados"], r["omitidos"]["revisar"]) == (1, 1)
    # el aviso dice el motivo de esta hoja, no una lista de motivos posibles
    aviso = next(a for a in r["advertencias"] if "«21-07-2026»" in a)
    assert "posterior" in aviso and "17-07-2026" in aviso
    assert "ya se llev" not in aviso and "copia" not in aviso
    assert not conn.execute("SELECT 1 FROM movimientos WHERE fecha = '2026-07-21'").fetchone()
    r = commit(conn, ruta, {"incluir": ["caja_diaria|21-07-2026"]})
    assert r["dias_importados"] == 1


# ---------------------------------------------------------------------------------------------------------------------
# IMP-07: la guía ya registrada cuenta con su valor, dentro del archivo y entre archivos
# ---------------------------------------------------------------------------------------------------------------------
def _libro_repetidas(ruta, hojas=None):
    todas = {
        "05-10-2024": dia_simple([(6110847500001, None, 10000, None, None), (6110847500002, None, 13000, None, None)]),
        "07-10-2024": dia_simple([(6110847500001, None, 10000, None, None),                 # la misma venta otra vez
                                  (6110847500002, "PAGO EXCEDENTE", 3000, None, None)]),   # otro valor: sí entra
        "08-10-2024": dia_simple([(6110847500009, None, 5000, None, None), (6110847500009, None, 5000, None, None)]),
    }
    return escribir_xlsx(ruta, {k: v for k, v in todas.items() if hojas is None or k in hojas})


def test_imp07_repetida_dentro_del_archivo(conn, tmp_path):
    ruta = _libro_repetidas(tmp_path / "caja.xlsx")
    pv = preview(conn, ruta)
    assert pv["duplicados_guia"] == 1
    (x,) = pv["descartadas"]
    assert (x["guia"], x["valor"], x["ref"]) == ("6110847500001", 10000, "07-10-2024!D2")
    assert "05-10-2024" in x["donde"]
    r = commit(conn, ruta)
    assert (r["movimientos"], r["duplicados_guia"]) == (5, 1)       # el mismo día dos veces sí entra (no se sabe)


def test_imp07_dos_pasadas_dan_lo_mismo_que_una(conn, tmp_path):
    a = _libro_repetidas(tmp_path / "a.xlsx", {"05-10-2024", "08-10-2024"})
    b = _libro_repetidas(tmp_path / "b.xlsx", {"07-10-2024"})
    r1, r2 = commit(conn, a), commit(conn, b)
    assert (r1["movimientos"] + r2["movimientos"], r2["duplicados_guia"]) == (5, 1)
    assert sorted(m["valor"] for m in _movs(conn)) == [3000, 5000, 5000, 10000, 13000]


def test_imp07_la_fila_descartada_se_puede_traer_a_mano(conn, tmp_path):
    ruta = _libro_repetidas(tmp_path / "caja.xlsx")
    r = commit(conn, ruta, {"incluir_filas": ["07-10-2024!D2"]})
    assert (r["movimientos"], r["duplicados_guia"]) == (6, 0)


# ---------------------------------------------------------------------------------------------------------------------
# IMP-08: un día que ya se llevó en el programa
# ---------------------------------------------------------------------------------------------------------------------
def test_imp08_dia_ya_llevado_y_cerrado_en_el_programa(conn, tmp_path):
    cuentas = mv.cuentas_por_clave(conn)
    with conn:
        mv.crear(conn, fecha="2025-08-27", tipo="ingreso", valor=5000, cuenta_id=cuentas["efectivo"])
        conn.execute("INSERT INTO cierres(fecha, efectivo_contado, efectivo_esperado, diferencia, cerrado) "
                     "VALUES ('2025-08-27', 100000, 100000, 0, 1)")
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "27-08-2025": dia_simple([(6110848500001, None, 20000, None, None)]),
        "28-08-2025": dia_simple([(6110848500002, None, 30000, None, None)]),
    })
    pv = preview(conn, ruta)
    d = _dias(pv)["27-08-2025"]
    assert (d["revisar"], d["importar"]) == (True, False)
    assert "1 movimiento" in d["motivo"] and "cerrada" in d["motivo"]
    assert _dias(pv)["28-08-2025"]["importar"] is True
    r = commit(conn, ruta)
    assert (r["dias_importados"], r["omitidos"]["revisar"]) == (1, 1)
    aviso = next(a for a in r["advertencias"] if "27-08-2025" in a)
    assert "ya se llevó en el programa" in aviso and "posterior" not in aviso and "copia" not in aviso
    r = commit(conn, ruta, {"incluir": ["caja_diaria|27-08-2025"]})
    assert r["dias_importados"] == 1
    c = conn.execute("SELECT efectivo_contado, importacion_id FROM cierres WHERE fecha = '2025-08-27'").fetchone()
    assert c[:] == (100000, None)                                      # el cierre de la persona no se toca


# ---------------------------------------------------------------------------------------------------------------------
# IMP-09: hojas copiadas en Excel
# ---------------------------------------------------------------------------------------------------------------------
def test_imp09_hoja_copiada_no_arrastra_las_fechas(conn, tmp_path):
    nombres = ["11-08-2025", "12-08-2025", "12-08-2025 (2)", "13-08-2025", "Copia de 14-08-2025", "15-08-2025"]
    hojas = {n: dia_simple([(6110849500000 + i, None, 1000 * (i + 1), None, None)]) for i, n in enumerate(nombres)}
    pv = preview(conn, escribir_xlsx(tmp_path / "caja.xlsx", hojas))
    dias = _dias(pv)
    assert [(dias[n]["fecha"], dias[n]["confianza"]) for n in ("11-08-2025", "12-08-2025", "13-08-2025", "15-08-2025")] \
        == [("2025-08-11", "exacta"), ("2025-08-12", "exacta"), ("2025-08-13", "exacta"), ("2025-08-15", "exacta")]
    copia = dias["12-08-2025 (2)"]
    assert (copia["fecha"], copia["revisar"], copia["importar"]) == ("2025-08-12", True, False)
    assert "copia" in copia["motivo"] and "«12-08-2025»" in copia["motivo"]
    # sin la hoja original, la copia es la hoja de ese día: se importa con un aviso
    sola = dias["Copia de 14-08-2025"]
    assert (sola["fecha"], sola["importar"]) == ("2025-08-14", True)
    assert any("copia" in a for a in sola["advertencias"])
    r = commit(conn, escribir_xlsx(tmp_path / "caja.xlsx", hojas))
    aviso = next(a for a in r["advertencias"] if "«12-08-2025 (2)»" in a)
    assert "copia" in aviso and "posterior" not in aviso and "ya se llev" not in aviso


# ---------------------------------------------------------------------------------------------------------------------
# IMP-10: mensajes claros con archivos raros
# ---------------------------------------------------------------------------------------------------------------------
def test_imp10_libro_con_contrasena_y_archivo_vacio(conn, tmp_path):
    protegido = tmp_path / "caja.xlsx"
    protegido.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
    with pytest.raises(ErrorFormato, match="contraseña"):
        preview(conn, protegido)
    vacio = tmp_path / "vacio.xlsx"
    vacio.write_bytes(b"")
    with pytest.raises(ErrorFormato, match="vacío"):
        preview(conn, vacio)
    cortado = tmp_path / "cortado.xlsx"
    cortado.write_bytes(escribir_xlsx(tmp_path / "bien.xlsx", {"05-10-2024": celdas_caja_completa()}).read_bytes()[:300])
    with pytest.raises(ErrorFormato, match="incompleto|dañado"):
        preview(conn, cortado)


def test_imp10_csv_unicode_y_csv_roto(conn, tmp_path):
    texto = "Guía\tDestino\tTotal\tsender_name\treseiver_name\r\n6110841234567\tPASTO\t10000\tJUAN\tANA\r\n"
    unicode_ = tmp_path / "report_unicode.csv"
    unicode_.write_bytes(b"\xff\xfe" + texto.encode("utf-16-le"))
    assert detectar_plantilla(unicode_) == "reporte_plataforma"
    pv = preview(conn, unicode_)
    assert (pv["guias_plataforma"], pv["valor_guias"]) == (1, 10000)
    roto = tmp_path / "report_roto.csv"            # una comilla sin cerrar se traga el resto del archivo
    roto.write_bytes(b"Gu\xc3\xada;Destino;Total;sender_name;reseiver_name\n6110841234567;\"PASTO"
                     + b"x" * 140000 + b";10.000;A;B\n")
    with pytest.raises(ErrorFormato):
        preview(conn, roto)


def test_imp10_fila_con_numero_raro_en_el_xml(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    with zipfile.ZipFile(ruta) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    partes["xl/worksheets/sheet1.xml"] = partes["xl/worksheets/sheet1.xml"].replace(b'<row r="2">', b'<row r="dos">')
    with zipfile.ZipFile(ruta, "w") as z:
        for n, datos in partes.items():
            z.writestr(n, datos)
    with pytest.raises(ErrorFormato):
        commit(conn, ruta)
    assert _contar(conn, "importaciones") == 0


# ---------------------------------------------------------------------------------------------------------------------
# IMP-11: un valor en una celda lejana
# ---------------------------------------------------------------------------------------------------------------------
def test_imp11_celda_lejana_no_bloquea(conn, tmp_path):
    reporte = escribir_xlsx(tmp_path / "copia_reporte.xlsx", {"report": {
        **tabla([["Guía", "Destino", "Total", "sender_name", "reseiver_name"], [6110841234567, "PASTO", 10000, "A", "B"]]),
        "XFD30000": "x"}})
    caja = escribir_xlsx(tmp_path / "caja.xlsx", {f"{d:02d}-10-2024": {**dia_simple([(6110841100000 + d, None, 1000, None, None)]),
                                                                        "A1048576": 1} for d in range(1, 31)})
    t = time.perf_counter()
    assert preview(conn, reporte)["guias_plataforma"] == 1
    assert preview(conn, caja)["totales"]["movimientos"] == 30
    assert time.perf_counter() - t < 15


def test_imp11_reporte_con_titulo_largo(tmp_path):
    lineas = [f"REPORTE DE GUIAS linea {i}" for i in range(8)]
    ruta = tmp_path / "report_titulos.csv"
    ruta.write_text("\n".join(lineas) + "\nGuía;Destino;Total\n6110841234567;PASTO;10.000\n", encoding="utf-8")
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    assert len(plataforma.parsear_csv(ruta).guias) == 1


# ---------------------------------------------------------------------------------------------------------------------
# Carga real: copias de reportes que no se reconocían
# ---------------------------------------------------------------------------------------------------------------------
def test_copia_de_reporte_con_nombre_destinatario(conn, tmp_path):
    """La base de guías de un cliente (Guía, Destino, Observacion, Total, Nombre destinatario...) es un reporte."""
    ruta = escribir_xlsx(tmp_path / "GUIAS - BASE CLINICA.xlsx", {"GUIAS CLINICA (1)": tabla([
        ["GuÃ\xada", "Destino", "Observacion", " Total ", "Nombre destinatario", "DirecciÃ³n destinatario"],
        [3031177401165, "PUERTO ASIS PUTUMAYO", "NOT DE INICIO", 30000, "LUCIA EJEMPLO", "PUERTO ASIS"],
        [3031177501165, "PASTO NARINO", "NOT DE INICIO", 20000, "MARIO MUESTRA", "CATAMBUCO"],
    ])})
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    pv = preview(conn, ruta)
    assert pv["guias_plataforma"] == 2
    commit(conn, ruta)
    g = conn.execute("SELECT destino, valor, destinatario, direccion FROM guias_plataforma WHERE guia = '3031177401165'"
                     ).fetchone()
    assert tuple(g) == ("PUERTO ASIS PUTUMAYO", 30000, "LUCIA EJEMPLO", "PUERTO ASIS")


def test_reporte_csv_pegado_en_una_columna_de_excel(conn, tmp_path):
    """Un reporte CSV pegado en Excel: cada línea quedó como texto en la columna A, partida por las comas."""
    ruta = escribir_xlsx(tmp_path / "BASE PARA FACTURAR MAYO.xlsx", {"in": {
        "A1": "GuÃ\xada;Estado;Origen;Destino;Fecha creaciÃ³n;Total;sender_name;reseiver_name",
        "A2": "6110850000001;Entregado;PASTO NARINO;CALI VALLE;02/05/2025;3000;JUAN PEREZ;ANA",
        "A3": "6110850000002;Entregado;PASTO NARINO;BOGOTA;03/05/2025;12000;ACME", "B3": " SAS;LUIS",
    }})
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    commit(conn, ruta)
    filas = {r["guia"]: dict(r) for r in conn.execute("SELECT * FROM guias_plataforma")}
    assert set(filas) == {"6110850000001", "6110850000002"}
    assert (filas["6110850000002"]["remitente"], filas["6110850000002"]["destinatario"]) == ("ACME, SAS", "LUIS")
    assert (filas["6110850000002"]["fecha"], filas["6110850000002"]["valor"]) == ("2025-05-03", 12000)


# ---------------------------------------------------------------------------------------------------------------------
# IMP-12: celdas combinadas
# ---------------------------------------------------------------------------------------------------------------------
def test_imp12_nota_combinada_llega_a_todas_las_filas(conn, tmp_path):
    ventas = [(6110841200000 + i, "pagaron por nequi el 28 de noviembre" if i == 1 else None, None, None, 61100)
              for i in range(1, 6)]
    ruta = _con_combinadas(escribir_xlsx(tmp_path / "caja.xlsx", {"30-11-2024": dia_simple(ventas)}), 1, ["C2:C6"])
    commit(conn, ruta)
    creditos = [m for m in _movs(conn) if m["es_credito"]]
    assert len(creditos) == 5
    assert {m["descripcion"] for m in creditos} == {"pagaron por nequi el 28 de noviembre"}


# ---------------------------------------------------------------------------------------------------------------------
# Avisos: los rangos de la plantilla se agrupan
# ---------------------------------------------------------------------------------------------------------------------
def test_avisos_de_rangos_de_plantilla_se_agrupan(conn, tmp_path):
    def hoja_rango(guia):
        return tabla([
            ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
            [1, guia, None, None, None, 5000],
            [2, guia + 1, None, None, None, 3000],
            ["TOTAL", None, None, F("SUM(D2:D3)", 0), F("SUM(E2:E3)", 0), F("SUM(F3:F3)", 3000)],   # empieza tarde
        ])
    hojas = {f"{d:02d}-10-2024": hoja_rango(6110841300000 + d * 10) for d in (1, 2, 3)}
    hojas["04-10-2024"] = tabla([
        ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
        [1, 6110841399999, None, 7000, None, None],
        ["TOTAL", None, None, F("SUM(D2:D2)", 9000), F("SUM(E2:E2)", 0), F("SUM(F2:F2)", 0)],      # no cuadra
    ])
    r = commit(conn, escribir_xlsx(tmp_path / "caja.xlsx", hojas))
    grupo = [a for a in r["advertencias"] if "3 hojas" in a and "CRÉDITOS" in a]
    assert len(grupo) == 1 and "SUM(F3:F3)" in grupo[0]
    assert "(«01-10-2024», «02-10-2024» y «03-10-2024»)" in grupo[0]      # las hojas, con comillas latinas
    assert not any(a.startswith("01-10-2024:") and "CRÉDITOS" in a for a in r["advertencias"])
    assert any(a.startswith("04-10-2024:") and "$ 9.000" in a for a in r["advertencias"])


# ---------------------------------------------------------------------------------------------------------------------
# SER-12: deshacer o reemplazar no deja pagos de Cartera sin sus créditos
# ---------------------------------------------------------------------------------------------------------------------
def _creditos_cobrados(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"01-10-2024": dia_simple([
        (6110841400001, "ROSA DEBE", None, None, 12000), (6110841400002, "ROSA DEBE", None, None, 12000),
        (6110841400003, "ROSA DEBE", None, None, 12000)])})
    r = commit(conn, ruta)
    ids = [m["id"] for m in _movs(conn) if m["es_credito"]]
    with conn:
        pago = cartera.cobrar(conn, ids, "2024-10-15", mv.cuentas_por_clave(conn)["efectivo"])
    return ruta, r, pago


def test_ser12_deshacer_anula_el_pago_que_se_queda_sin_creditos(conn, tmp_path):
    _, r, pago = _creditos_cobrados(conn, tmp_path)
    d = deshacer(conn, r["importacion_id"])
    assert d["pagos_anulados"] == 1
    p = conn.execute("SELECT anulado, motivo_anulacion FROM movimientos WHERE id = ?", (pago,)).fetchone()
    assert p["anulado"] == 1 and "importación" in p["motivo_anulacion"]


def test_ser12_reemplazar_vuelve_a_unir_los_creditos_con_su_pago(conn, tmp_path):
    ruta, r, pago = _creditos_cobrados(conn, tmp_path)
    v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {"01-10-2024": dia_simple([
        (6110841400001, "ROSA DEBE", None, None, 12000), (6110841400002, "ROSA DEBE", None, None, 12000),
        (6110841400003, "ROSA DEBE", None, None, 12000), (6110841400004, None, 9000, None, None)])})
    pv = preview(conn, v2, {"modo_duplicados": "reemplazar"})
    d = pv["dias"][0]
    assert d["protegido"] and any("cobrado" in t for t in d["trabajo"])
    r2 = commit(conn, v2, {"modo_duplicados": "reemplazar", "incluir": ["caja_diaria|01-10-2024"]})
    assert (r2["dias_reemplazados"], r2["pagos_anulados"]) == (1, 0)
    nuevos = [m for m in _movs(conn, r2["importacion_id"]) if m["es_credito"]]
    assert len(nuevos) == 3 and {m["pagado_con_id"] for m in nuevos} == {pago}
    assert conn.execute("SELECT anulado FROM movimientos WHERE id = ?", (pago,)).fetchone()[0] == 0


# ---------------------------------------------------------------------------------------------------------------------
# Mes cerrado: la vista previa trae ese aviso aparte, para que la pantalla lo muestre a la vista y no en la lista
# ---------------------------------------------------------------------------------------------------------------------
def test_la_vista_previa_trae_aparte_el_aviso_del_mes_cerrado(conn, tmp_path):
    from app.services import periodos
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "20-02-2026": dia_simple([(6110846100001, None, 10000, None, None)]),
        "06-03-2026": dia_simple([(6110846100002, None, 7000, None, None)]),
    })
    assert preview(conn, ruta)["aviso_mes_cerrado"] is None
    with conn:
        periodos.cerrar_mes(conn, 2026, 2, None)
    pv = preview(conn, ruta)
    assert pv["aviso_mes_cerrado"] == ("1 día de febrero de 2026 no se importará porque el mes está cerrado. Para "
                                       "importarlo, la administradora debe reabrir el mes en Informes.")
    assert pv["advertencias"][0] == pv["aviso_mes_cerrado"]
    assert [d["mes_cerrado"] for d in pv["dias"]] == [True, False]


# ---------------------------------------------------------------------------------------------------------------------
# Días que cambiaron en el libro: el aviso dice qué cambió, sin «antes 45, ahora 45»
# ---------------------------------------------------------------------------------------------------------------------
def test_el_aviso_de_dias_cambiados_dice_que_cambio(conn, tmp_path):
    commit(conn, escribir_xlsx(tmp_path / "caja.xlsx", {
        "01-10-2024": dia_simple([(6110846200001, None, 10000, None, None)]),
        "02-10-2024": dia_simple([(6110846200002, None, 7000, None, None), (6110846200003, None, 5000, None, None)]),
    }))
    v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {
        "01-10-2024": dia_simple([(6110846200001, None, 10000, None, None), (6110846200004, None, 3000, None, None)]),
        "02-10-2024": dia_simple([(6110846200002, None, 7000, None, None), (6110846200003, None, 6000, None, None)]),
    })
    aviso = next(a for a in preview(conn, v2)["advertencias"] if "cambiaron en el libro" in a)
    assert "(01-10-2024 pasó de 1 a 2 movimientos y 02-10-2024 con cambios en sus 2 movimientos)" in aviso
    assert "antes" not in aviso.split(";")[0]
