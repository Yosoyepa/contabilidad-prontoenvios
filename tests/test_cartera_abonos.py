"""Abonos en Cartera: un pago menor que el saldo de las guías elegidas se reparte de la más antigua a la más reciente;
la guía queda pagada cuando su saldo llega a 0; los totales van por saldo; anular el pago devuelve los saldos."""
from __future__ import annotations

import pytest

from app import db
from app.services import abonos, cartera, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import ErrorValidacion

HOY = "2026-03-10"


def _credito(conn, fecha: str, valor: int, tercero_id=None, guia=None) -> int:
    return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, es_credito=True, tercero_id=tercero_id, guia=guia,
                    categoria_id=Categorizador(conn).id_por_clave("envios"))


def _ef(conn) -> int:
    return mv.cuentas_por_clave(conn)["efectivo"]


def _estado(conn, cid):
    return db.fila(conn, "SELECT cobrado_en, pagado_con_id FROM movimientos WHERE id = ?", (cid,))


@pytest.fixture
def ana(conn):
    with db.transaccion(conn):
        t = terceros.obtener_o_crear(conn, "Ana Abonos")
        viejo = _credito(conn, "2026-03-01", 10_000, t, "G-1")
        nuevo = _credito(conn, "2026-03-05", 8_000, t, "G-2")
    return conn, t, viejo, nuevo


def test_dar_por_pagados_cuenta_el_saldo_y_deja_las_guias_con_abonos_posteriores(ana):
    # Revisión con los datos reales: «Dar por pagados» hasta una fecha sumaba el valor entero de las guías (no lo que
    # faltaba) y daba por pagada antes de su abono una guía abonada después de esa fecha (invariante I6).
    conn, t, viejo, nuevo = ana                         # G-1 $ 10.000 del 1 de marzo; G-2 $ 8.000 del 5 de marzo
    with db.transaccion(conn):
        cartera.cobrar(conn, [viejo], "2026-03-02", _ef(conn), valor=4_000)    # abono antes de la fecha límite
        cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=3_000)             # abono después de la fecha límite
    previa = cartera.vista_previa_saldar(conn, "2026-03-06", "cliente", t)
    assert (previa["n"], previa["valor"]) == (1, 6_000)               # G-1 por lo que faltaba; G-2 no
    assert (previa["queda_n"], previa["queda_valor"]) == (1, 5_000)   # G-2 sigue pendiente por su saldo
    with db.transaccion(conn):
        hecho = cartera.dar_por_pagados(conn, "2026-03-06", "cliente", t)
    assert (hecho["n"], hecho["valor"]) == (1, 6_000)
    assert _estado(conn, viejo)["cobrado_en"] == "2026-03-06" and _estado(conn, nuevo)["cobrado_en"] is None
    assert abonos.revisar_invariantes(conn) == []
    assert cartera.detalle(conn, t, hoy=HOY)["total_pendiente"] == 5_000
    # deshacerlo devuelve a pendiente el mismo saldo, con su abono intacto
    with db.transaccion(conn):
        assert cartera.deshacer_lote(conn, hecho["lote"]) == {"tipo": "saldar", "n": 1, "valor": 6_000}
    assert cartera.detalle(conn, t, hoy=HOY)["total_pendiente"] == 11_000
    assert abonos.saldos(conn, [viejo])[viejo]["abonado"] == 4_000 and abonos.revisar_invariantes(conn) == []


def test_un_pago_menor_es_un_abono_repartido_de_la_mas_antigua(ana):
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        pago = cartera.cobrar(conn, [viejo, nuevo], HOY, _ef(conn), valor=12_000)
    assert db.escalar(conn, "SELECT valor FROM movimientos WHERE id = ?", (pago,)) == 12_000
    assert _estado(conn, viejo)["pagado_con_id"] == pago            # la más antigua quedó pagada
    assert _estado(conn, nuevo)["cobrado_en"] is None               # la otra sigue debiendo
    s = abonos.saldos(conn, [nuevo])[nuevo]
    assert (s["abonado"], s["saldo"]) == (2_000, 6_000)
    det = cartera.detalle(conn, t, hoy=HOY)
    assert det["total_pendiente"] == 6_000
    assert [(p["valor"], p["abonado"], p["saldo"]) for p in det["pendientes"]] == [(8_000, 2_000, 6_000)]
    assert det["pagos"][0]["id"] == pago
    res = cartera.resumen(conn, hoy=HOY)
    assert res["total"] == 6_000
    assert abonos.revisar_invariantes(conn) == []


def test_el_recibo_dice_el_abono_el_saldo_anterior_y_lo_que_queda(ana):
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        pago = cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=3_000)
    r = cartera.recibo(conn, pago)
    assert r["abono"] is True
    assert (r["valor"], r["saldo_anterior"], r["queda"]) == (3_000, 8_000, 5_000)
    assert r["saldo"]["valor"] == 15_000                            # Ana debe 10.000 + 5.000
    assert cartera.estado_cuenta(conn, t, hoy=HOY)["total"] == 15_000
    assert "Abono" in db.escalar(conn, "SELECT descripcion FROM movimientos WHERE id = ?", (pago,))


def test_dos_abonos_terminan_de_pagar_la_guia(ana):
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=3_000)
        segundo = cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=5_000)
    assert _estado(conn, nuevo)["pagado_con_id"] == segundo
    assert cartera.recibo(conn, segundo)["abono"] is False


def test_no_se_recibe_mas_que_el_saldo(ana):
    conn, t, viejo, nuevo = ana
    with pytest.raises(ErrorValidacion, match="mayor que lo que deben"):
        with db.transaccion(conn):
            cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=9_000)
    assert db.escalar(conn, "SELECT COUNT(*) FROM movimientos WHERE origen = 'cobro'") == 0


def test_sin_valor_paga_todo_como_antes(ana):
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=3_000)
        pago = cartera.cobrar(conn, [viejo, nuevo], HOY, _ef(conn))
    assert db.escalar(conn, "SELECT valor FROM movimientos WHERE id = ?", (pago,)) == 15_000
    assert _estado(conn, viejo)["pagado_con_id"] == pago and _estado(conn, nuevo)["pagado_con_id"] == pago


def test_anular_el_pago_devuelve_los_saldos(ana):
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        primero = cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=3_000)
        pago = cartera.cobrar(conn, [viejo, nuevo], HOY, _ef(conn), valor=12_000)
    with db.transaccion(conn):
        cartera.anular_pago(conn, pago)
    assert _estado(conn, viejo)["cobrado_en"] is None
    assert abonos.saldos(conn, [viejo, nuevo])[nuevo]["saldo"] == 5_000    # conserva el primer abono
    assert cartera.detalle(conn, t, hoy=HOY)["total_pendiente"] == 15_000
    with db.transaccion(conn):
        cartera.anular_pago(conn, primero)
    assert cartera.detalle(conn, t, hoy=HOY)["total_pendiente"] == 18_000
    with pytest.raises(ErrorValidacion):
        cartera.anular_pago(conn, primero)
    assert abonos.revisar_invariantes(conn) == []


def test_abono_por_la_api_con_recibo_y_anulacion(admin, venta, cuentas):
    def credito(guia, valor, fecha):
        r = venta(admin, guia=guia, valor=valor, fecha=fecha, es_credito=True, tercero_nombre="Ana Gómez", cuenta_id=None)
        assert r.status_code == 200, r.text
        return r.json()
    a1, a2 = credito("800000000001", 12000, "2026-03-01"), credito("800000000002", 8000, "2026-03-05")
    cuerpo = {"credito_ids": [a1["id"], a2["id"]], "fecha": "2026-03-10", "cuenta_id": cuentas["efectivo"],
              "token_envio": "abono-prueba-0001"}
    r = admin.post("/api/cartera/cobrar", json={**cuerpo, "valor": 25000})
    assert r.status_code == 400 and "mayor que lo que deben" in r.json()["detail"]
    r = admin.post("/api/cartera/cobrar", json={**cuerpo, "valor": 15000, "token_envio": "abono-prueba-0002"})
    assert r.status_code == 200, r.text
    pago = r.json()
    assert pago["valor"] == 15000
    det = admin.get(f"/api/cartera/cliente/{a1['tercero_id']}").json()
    assert det["total_pendiente"] == 5000
    assert [(g["valor"], g["abonado"], g["saldo"]) for g in det["pendientes"]] == [(8000, 3000, 5000)]
    html = admin.get(f"/imprimir/recibo/{pago['id']}").text
    assert "Abono a 2 guías" in html and "queda debiendo" in html
    r = admin.post(f"/api/cartera/pago/{pago['id']}/anular")
    assert r.status_code == 200, r.text
    assert admin.get(f"/api/cartera/cliente/{a1['tercero_id']}").json()["total_pendiente"] == 20000


def test_anular_dice_antes_por_que_no_se_puede(admin, cajero, venta, cuentas, sql):
    """«Anular» de Pagos recibidos salía en todos los pagos y el servidor rechazaba con 423 después de la pregunta. Ahora
    cada pago trae motivo_anular (None si se puede), con las reglas y la frase del 423 que respondería: el mes del pago
    cerrado (para todos), la caja de ese día cerrada (para el cajero) y un mes cerrado después (su cartera al cierre
    cambiaría). La pantalla apaga el botón y muestra esa frase."""
    def credito(guia, fecha):
        r = venta(admin, guia=guia, valor=10000, fecha=fecha, es_credito=True, tercero_nombre="Ana Gómez",
                  cuenta_id=None)
        assert r.status_code == 200, r.text
        return r.json()

    def abonar(c, fecha):
        r = admin.post("/api/cartera/cobrar", json={"credito_ids": [c["id"]], "fecha": fecha, "valor": 4000,
                                                    "cuenta_id": cuentas["efectivo"]})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    a, b, c = credito("800000000011", "2026-01-05"), credito("800000000012", "2026-02-05"), credito("800000000013",
                                                                                                    "2026-03-05")
    enero, febrero, marzo = abonar(a, "2026-01-20"), abonar(b, "2026-02-20"), abonar(c, "2026-03-10")

    def motivos(cliente):
        r = cliente.get(f"/api/cartera/cliente/{a['tercero_id']}")
        assert r.status_code == 200, r.text
        return {p["id"]: p["motivo_anular"] for p in r.json()["pagos"]}

    assert motivos(admin) == motivos(cajero) == {enero: None, febrero: None, marzo: None}
    sql("INSERT INTO cierres(fecha, cerrado, cerrado_en) VALUES ('2026-03-10', 1, '2026-03-10 19:00:00')")
    sql("INSERT INTO meses_cerrados(anio, mes, cerrado_en) VALUES (2026, 2, '2026-03-03 10:00:00')")
    de_admin, de_cajero = motivos(admin), motivos(cajero)
    assert de_admin[febrero] == de_cajero[febrero] == (
        "Febrero de 2026 está cerrado desde el 3 de marzo. Para cambiarlo, la administradora debe reabrir el mes en "
        "Informes.")
    assert de_admin[enero] == de_cajero[enero] == (
        "Febrero de 2026 está cerrado y su cartera al cierre cambiaría. Para anular este pago, la administradora debe "
        "reabrir el mes en Informes.")
    assert de_admin[marzo] is None                                   # la caja cerrada no detiene a la administradora
    assert de_cajero[marzo].startswith("La caja del ") and de_cajero[marzo].endswith(
        " ya está cerrada. Pida a la administradora que la reabra.")
    # la frase es la misma del 423 que responde el servidor si se intenta
    for cliente, de_quien in ((cajero, de_cajero), (admin, de_admin)):
        for pago, motivo in de_quien.items():
            if motivo:
                r = cliente.post(f"/api/cartera/pago/{pago}/anular")
                assert (r.status_code, r.json()["detail"]) == (423, motivo)
    assert admin.post(f"/api/cartera/pago/{marzo}/anular").status_code == 200
    # la pantalla apaga «Anular» con esa frase
    h = cajero.get("/cartera").text
    assert ':disabled="enviando || !!p.motivo_anular"' in h and 'p.motivo_anular ||' in h


# ---------------------------------------------------------------------------------------------------------------------
# Defectos del manual (17:00): el estado de cuenta impreso y el recibo
# ---------------------------------------------------------------------------------------------------------------------
def _credito_api(admin, venta, guia, valor, fecha="2026-03-01", cliente="Julián Montenegro"):
    r = venta(admin, guia=guia, valor=valor, fecha=fecha, es_credito=True, tercero_nombre=cliente, cuenta_id=None)
    assert r.status_code == 200, r.text
    return r.json()


def _abonar_api(admin, cuentas, ids, valor, fecha="2026-03-10"):
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": ids, "fecha": fecha, "valor": valor,
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_el_estado_de_cuenta_impreso_admite_abonos_y_no_se_sale_de_la_hoja(admin, venta, cuentas):
    """La nota final decía «Las guías se pagan completas.» (el programa recibe abonos) y «(abonado $ …)» iba en el mismo
    renglón que el saldo, en la columna Valor de 92 px: se salía del margen derecho. Ahora la nota dice que un pago
    parcial se recibe como abono y lo abonado va debajo del saldo, en letra pequeña."""
    from app.config import APP_DIR
    c = _credito_api(admin, venta, "900012426328", 22000)
    _abonar_api(admin, cuentas, [c["id"]], 16200)
    html = admin.get(f"/imprimir/estado-cuenta/{c['tercero_id']}").text
    assert "se pagan completas" not in html
    assert "antes de hacer el pago. Si paga solo una parte, se recibe como abono y el saldo sigue pendiente.</p>" in html
    assert ('<span class="din"><i>$</i>5.800</span><small class="doc-abonado">abonado <span class="din"><i>$</i>16.200'
            '</span></small></td>') in html
    css = (APP_DIR / "static" / "css" / "paginas" / "cartera.css").read_text(encoding="utf-8")
    assert ".doc-estado .doc-abonado { display: block;" in css


def test_el_recibo_del_abono_a_una_guia_habla_en_singular(admin, venta, cuentas):
    """El recibo de un abono a una sola guía decía «Abono. Estas guías debían …»."""
    uno = _credito_api(admin, venta, "900012426328", 22000)
    dos = _credito_api(admin, venta, "900012426329", 8000, fecha="2026-03-02")
    pago = _abonar_api(admin, cuentas, [uno["id"]], 16200)
    html = admin.get(f"/imprimir/recibo/{pago}").text
    assert "Abono. Esta guía debía <b>" in html and "Estas guías debían" not in html
    pago = _abonar_api(admin, cuentas, [uno["id"], dos["id"]], 9000)
    assert "Abono. Estas guías debían <b>" in admin.get(f"/imprimir/recibo/{pago}").text


def test_el_recibo_de_un_pago_anulado_sale_marcado(admin, venta, cuentas):
    """El recibo de un pago anulado daba «No se encontró la página» (anularlo borra lo que le dio a cada guía). Ahora sale
    marcado ANULADO con la fecha, nombra las guías que pagaba sin cifra y no trae firmas. Una venta anulada sigue sin
    recibo."""
    from app.util import fecha_corta, hoy_local
    c = _credito_api(admin, venta, "900012426328", 22000)
    pago = _abonar_api(admin, cuentas, [c["id"]], 16200)
    assert admin.post(f"/api/cartera/pago/{pago}/anular").status_code == 200
    r = admin.get(f"/imprimir/recibo/{pago}")
    assert r.status_code == 200, r.text
    assert (f"<b>ANULADO el {fecha_corta(hoy_local())}.</b> Este recibo ya no es válido: la guía volvió a deber lo que "
            "este pago le dio.") in r.text                                     # una guía: en singular, como el abono
    assert "Guías que pagaba" in r.text and "900012426328" in r.text and "Abono a 1 guía enviada a crédito" in r.text
    assert "Total pagado" not in r.text and "Recibió" not in r.text
    dos = [_credito_api(admin, venta, g, 10000)["id"] for g in ("900012426331", "900012426332")]
    pago_dos = _abonar_api(admin, cuentas, dos, 20000)
    assert admin.post(f"/api/cartera/pago/{pago_dos}/anular").status_code == 200
    assert "las guías volvieron a deber lo que este pago les dio." in admin.get(f"/imprimir/recibo/{pago_dos}").text
    contado = venta(admin, guia="900012426330", valor=5000, fecha="2026-03-10")
    assert contado.status_code == 200, contado.text
    assert admin.post(f"/api/movimientos/{contado.json()['id']}/anular", json={"motivo": None}).status_code == 200
    assert admin.get(f"/imprimir/recibo/{contado.json()['id']}").status_code == 404


# ---------------------------------------------------------------------------------------------------------------------
# Defecto (20:00): el estado de cuenta con «Incluir los pagos recibidos» dejaba por fuera los abonos
# ---------------------------------------------------------------------------------------------------------------------
# La consulta de antes: los pagos por la guía que terminaron de pagar (pagado_con_id)
_PAGOS_COMO_ANTES = """
    SELECT p.id, substr(p.fecha, 1, 10) AS fecha, p.valor, cu.nombre AS cuenta, COUNT(m.id) AS creditos,
           GROUP_CONCAT(m.guia, ', ') AS guias
    FROM movimientos p JOIN movimientos m ON m.pagado_con_id = p.id
    LEFT JOIN cuentas cu ON cu.id = p.cuenta_id
    WHERE m.tercero_id = ? AND m.es_credito = 1 AND p.anulado = 0
      AND substr(p.fecha, 1, 10) BETWEEN ? AND ?
    GROUP BY p.id ORDER BY p.fecha, p.id"""


def _guias(p) -> list[str]:
    """Las guías de un pago del estado de cuenta, en orden (GROUP_CONCAT no promete uno)."""
    return sorted(str(p["guias"] or "").split(", "))


def _pagos(e) -> list[tuple]:
    return [(p["id"], p["fecha"], p["valor"], p["cuenta"], p["creditos"], _guias(p)) for p in e["pagos"]]


def test_el_estado_de_cuenta_con_pagos_trae_los_abonos(ana):
    """Con «Incluir los pagos recibidos» los pagos se buscaban por la guía que terminaron de pagar: un abono que no
    terminaba ninguna guía no salía («Sin pagos en ese período») y un pago que terminaba una guía y abonaba otra salía
    solo con la primera. El «Total pagado» quedaba menor que lo pagado. Ahora salen por sus partes, como en detalle()."""
    conn, t, viejo, nuevo = ana
    ef = _ef(conn)
    cuenta = db.escalar(conn, "SELECT nombre FROM cuentas WHERE id = ?", (ef,))
    with db.transaccion(conn):
        abono = cartera.cobrar(conn, [nuevo], "2026-03-06", ef, valor=3_000)           # no termina ninguna guía
        pago = cartera.cobrar(conn, [viejo, nuevo], "2026-03-08", ef, valor=12_000)    # termina G-1 y abona G-2
    assert _estado(conn, viejo)["pagado_con_id"] == pago and _estado(conn, nuevo)["cobrado_en"] is None
    e = cartera.estado_cuenta(conn, t, incluir_pagos=True, hoy=HOY)
    assert _pagos(e) == [(abono, "2026-03-06", 3_000, cuenta, 1, ["G-2"]),
                         (pago, "2026-03-08", 12_000, cuenta, 2, ["G-1", "G-2"])]        # el pago, una sola vez
    assert e["total_pagos"] == sum(p["valor"] for p in e["pagos"]) == 15_000
    assert e["total"] == 3_000                                                         # G-2 debe 8.000 − 5.000
    # un pago anulado no sale (sus guías vuelven a deber lo que les dio)
    with db.transaccion(conn):
        cartera.anular_pago(conn, pago)
    e = cartera.estado_cuenta(conn, t, incluir_pagos=True, hoy=HOY)
    assert _pagos(e) == [(abono, "2026-03-06", 3_000, cuenta, 1, ["G-2"])] and e["total_pagos"] == 3_000
    with db.transaccion(conn):
        cartera.anular_pago(conn, abono)
    e = cartera.estado_cuenta(conn, t, incluir_pagos=True, hoy=HOY)
    assert (e["pagos"], e["total_pagos"], e["total"]) == ([], 0, 18_000)
    assert abonos.revisar_invariantes(conn) == []


def test_el_pago_completo_de_varias_guias_sale_como_antes(ana):
    """Un pago completo de varias guías sale igual que con la consulta de antes; también uno de la historia, que apunta
    a sus guías sin tener partes (como quedaron los pagos anteriores a los abonos)."""
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        pago = cartera.cobrar(conn, [viejo, nuevo], "2026-03-08", _ef(conn))
    e = cartera.estado_cuenta(conn, t, incluir_pagos=True, hoy=HOY)
    assert [(p["id"], p["valor"], p["creditos"], _guias(p)) for p in e["pagos"]] == [(pago, 18_000, 2, ["G-1", "G-2"])]
    assert e["total_pagos"] == 18_000

    def como_antes():
        return [{**p, "guias": _guias(p)} for p in db.filas(conn, _PAGOS_COMO_ANTES, (t, e["pagos_desde"],
                                                                                         e["pagos_hasta"]))]
    assert [{**p, "guias": _guias(p)} for p in e["pagos"]] == como_antes()
    with db.transaccion(conn):
        conn.execute("DELETE FROM pagos_creditos WHERE pago_id = ?", (pago,))                # como la historia
    e = cartera.estado_cuenta(conn, t, incluir_pagos=True, hoy=HOY)
    assert [{**p, "guias": _guias(p)} for p in e["pagos"]] == como_antes() and e["total_pagos"] == 18_000


def test_anular_pago_devuelve_las_guias_que_tocaba(ana):
    """anular_pago devolvía [] (y la API «guias»: 0) aunque el pago tocara guías: mv.anular ya había quitado sus partes
    y la segunda llamada a abonos.quitar_pago no encontraba nada. Ahora devuelve las que anotó en creditos_soltados."""
    conn, t, viejo, nuevo = ana
    with db.transaccion(conn):
        otra = _credito(conn, "2026-03-06", 5_000, t, "G-3")
        abono = cartera.cobrar(conn, [nuevo], HOY, _ef(conn), valor=3_000)
        pago = cartera.cobrar(conn, [viejo, nuevo], HOY, _ef(conn), valor=12_000)
        completo = cartera.cobrar(conn, [otra], HOY, _ef(conn))
    with db.transaccion(conn):
        assert cartera.anular_pago(conn, pago) == sorted([viejo, nuevo])
    with db.transaccion(conn):
        assert cartera.anular_pago(conn, abono) == [nuevo]
    with db.transaccion(conn):
        assert cartera.anular_pago(conn, completo) == [otra]
    assert cartera.detalle(conn, t, hoy=HOY)["total_pendiente"] == 23_000
    assert abonos.revisar_invariantes(conn) == []


def _pagos_impresos(html: str) -> tuple[list[list[str]], str]:
    """Las filas de «Pagos recibidos» del estado de cuenta impreso (texto de cada celda) y el texto de su total."""
    import re
    tabla = re.search(r'class="doc-tabla doc-estado-pagos".*?</table>', html, re.S).group(0)
    cuerpo = re.search(r"<tbody>(.*?)</tbody>", tabla, re.S).group(1)
    filas = [[re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", f, re.S)]
             for f in re.findall(r"<tr>(.*?)</tr>", cuerpo, re.S)]
    return filas, re.sub(r"<[^>]+>", "", re.search(r"<tfoot>(.*?)</tfoot>", tabla, re.S).group(1))


def _pagos_en_excel(contenido: bytes) -> tuple[list[tuple], int]:
    """Las filas de los pagos del Excel del estado de cuenta (fecha, guías, forma de pago, cantidad, valor) y el
    «Total pagado»."""
    import io
    from openpyxl import load_workbook
    filas = [[c.value for c in f] for f in load_workbook(io.BytesIO(contenido)).active.iter_rows()]
    inicio = [i for i, f in enumerate(filas) if f[0] == "FECHA"][1] + 1               # el encabezado de los pagos
    pagos = []
    for f in filas[inicio:]:
        if f[1] == "Total pagado":
            return pagos, f[5]
        pagos.append((str(f[0])[:10], f[1], f[2], f[4], f[5]))
    raise AssertionError("El Excel no trae el «Total pagado».")


def test_el_estado_de_cuenta_impreso_y_el_excel_traen_los_abonos(admin, venta, cuentas):
    """Por la API, en el impreso y en el Excel: un abono de $ 30.000 y un pago de $ 40.000 que termina una guía y abona
    otra salen como dos pagos y el «Total pagado» es $ 70.000. Al anular el pago solo queda el abono, y la API dice
    cuántas guías tocaba."""
    import re

    from app.util import fecha_corta
    uno = _credito_api(admin, venta, "900012426341", 50000)
    dos = _credito_api(admin, venta, "900012426342", 40000, fecha="2026-03-02")
    abono = _abonar_api(admin, cuentas, [uno["id"]], 30000, fecha="2026-03-05")            # no termina ninguna guía
    pago = _abonar_api(admin, cuentas, [uno["id"], dos["id"]], 40000, fecha="2026-03-08")  # termina una, abona otra
    cliente = uno["tercero_id"]

    def revisar(esperados: list[tuple]) -> None:
        e = admin.get(f"/api/cartera/cliente/{cliente}/estado-cuenta",
                      params={"desde": "2026-03-01", "incluir_pagos": "true"}).json()
        assert [(p["id"], p["valor"], _guias(p)) for p in e["pagos"]] == esperados
        assert e["total_pagos"] == sum(p["valor"] for p in e["pagos"])
        filas, total = _pagos_impresos(admin.get(f"/imprimir/estado-cuenta/{cliente}?desde=2026-03-01&pagos=1").text)
        assert [(f[0], f[1], f[2], int(f[3]), int(re.sub(r"\D", "", f[4]))) for f in filas] == [
            (fecha_corta(p["fecha"]), p["guias"], p["cuenta"], p["creditos"], p["valor"]) for p in e["pagos"]]
        assert re.sub(r"\D", "", total) == str(e["total_pagos"])
        xlsx = admin.get(f"/api/cartera/cliente/{cliente}/estado-cuenta.xlsx",
                         params={"desde": "2026-03-01", "incluir_pagos": "true"})
        assert xlsx.status_code == 200, xlsx.text
        assert _pagos_en_excel(xlsx.content) == (
            [(p["fecha"], p["guias"], p["cuenta"], p["creditos"], p["valor"]) for p in e["pagos"]], e["total_pagos"])

    revisar([(abono, 30000, ["900012426341"]), (pago, 40000, ["900012426341", "900012426342"])])
    html = admin.get(f"/imprimir/estado-cuenta/{cliente}?desde=2026-03-01&pagos=1").text
    assert "Sin pagos en ese período" not in html and "70.000" in _pagos_impresos(html)[1]
    r = admin.post(f"/api/cartera/pago/{pago}/anular")
    assert (r.status_code, r.json()) == (200, {"ok": True, "guias": 2})
    revisar([(abono, 30000, ["900012426341"])])
    assert admin.post(f"/api/cartera/pago/{abono}/anular").json() == {"ok": True, "guias": 1}
    html = admin.get(f"/imprimir/estado-cuenta/{cliente}?desde=2026-03-01&pagos=1").text
    assert "Sin pagos en ese período." in html
