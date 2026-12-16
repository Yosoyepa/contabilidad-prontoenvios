"""Comprobante de egreso (F19): el número siguiente, el aviso de número ya usado y el comprobante para imprimir
(app/services/comprobantes.py y las rutas de app/web/caja.py)."""
from __future__ import annotations

from app import db
from app.services import comprobantes
from app.services import movimientos as mv

DIA = "2026-03-10"


def egreso(conn, fecha, comprobante, valor=1000, descripcion="Papelería", anulado=False) -> int:
    with db.transaccion(conn):
        mid = mv.crear(conn, fecha=fecha, tipo="egreso", valor=valor, cuenta_id=mv.cuentas_por_clave(conn)["efectivo"],
                       comprobante=comprobante, descripcion=descripcion)
        if anulado:
            mv.anular(conn, mid, "prueba")
    return mid


# ---------------------------------------------------------------------------------------------------------------------
# El número siguiente
# ---------------------------------------------------------------------------------------------------------------------
def test_sin_historia_no_propone(conn):
    assert comprobantes.siguiente(conn) is None


def test_sigue_la_serie_sin_dejarse_llevar_por_un_numero_raro(conn):
    for i, n in enumerate(["2990", "2991", "2992", "13667", "2993", "Recibo 7", ""]):
        egreso(conn, f"2026-03-{i + 1:02d}", n)
    assert comprobantes.siguiente(conn) == "2994"


def test_cuenta_los_anulados_y_conserva_los_ceros(conn):
    egreso(conn, DIA, "007")
    egreso(conn, DIA, "008", anulado=True)        # el papel ya se usó aunque el gasto se anule
    assert comprobantes.siguiente(conn) == "009"


def test_apagado_no_propone(conn):
    egreso(conn, DIA, "15")
    assert comprobantes.siguiente(conn) == "16"
    with db.transaccion(conn):
        db.set_config(conn, "comprobante_automatico", "no")
    assert comprobantes.siguiente(conn) is None


# ---------------------------------------------------------------------------------------------------------------------
# Dónde se usó un número
# ---------------------------------------------------------------------------------------------------------------------
def test_aviso_de_numero_ya_usado(conn):
    egreso(conn, "2026-07-16", "2997", 5000)
    u = comprobantes.usos(conn, "2997", fecha="2026-07-20")
    assert u["aviso"] == "El comprobante 2997 ya se usó el 16 de julio" and u["mismo_dia"] is None
    assert u["usos"] == [{"fecha": "2026-07-16", "n": 1, "valor": 5000}]
    assert comprobantes.usos(conn, "2997", fecha="2027-01-05")["aviso"] == (
        "El comprobante 2997 ya se usó el 16 de julio de 2026")
    egreso(conn, "2026-07-18", "2997", 2000)
    assert comprobantes.usos(conn, "2997", fecha="2026-07-20")["aviso"] == (
        "El comprobante 2997 ya se usó el 18 de julio y otro día más")
    u = comprobantes.usos(conn, "2997", fecha="2026-07-16")     # el mismo día: saldrán juntos, no es un error
    assert u["mismo_dia"] == {"n": 1, "valor": 5000}
    assert u["aviso"] == "El comprobante 2997 ya se usó el 18 de julio"
    assert comprobantes.usos(conn, "3000", fecha=DIA) == {"numero": "3000", "usos": [], "aviso": None,
                                                         "mismo_dia": None}


def test_los_anulados_y_los_ceros_a_la_izquierda(conn):
    egreso(conn, "2026-07-16", "0042", anulado=True)
    assert comprobantes.usos(conn, "42", fecha=DIA)["usos"] == []
    egreso(conn, "2026-07-17", "0042")
    assert comprobantes.usos(conn, "42", fecha=DIA)["aviso"] == "El comprobante 42 ya se usó el 17 de julio"


# ---------------------------------------------------------------------------------------------------------------------
# Por la API y el comprobante impreso
# ---------------------------------------------------------------------------------------------------------------------
def test_siguiente_y_usos_por_la_api(admin, cuentas):
    assert admin.get("/api/comprobantes/siguiente").json() == {"numero": None, "automatico": True}
    r = admin.post("/api/movimientos", json={"fecha": "2026-03-09", "tipo": "egreso", "valor": 3000,
                                             "cuenta_id": cuentas["efectivo"], "descripcion": "Tintos",
                                             "comprobante": "120"})
    assert r.status_code == 200, r.text
    assert admin.get("/api/comprobantes/siguiente").json() == {"numero": "121", "automatico": True}
    r = admin.get("/api/comprobantes/120", params={"fecha": DIA}).json()
    assert r["aviso"] == "El comprobante 120 ya se usó el 9 de marzo"
    assert admin.get("/api/comprobantes/120", params={"fecha": "no"}).status_code == 400


def test_comprobante_impreso_junta_los_gastos_del_mismo_numero(admin, cajero, cuentas):
    for fecha, valor, texto in ((DIA, 30000, "Arriendo de la bodega"), (DIA, 6000, "Tintos para la oficina"),
                                ("2026-03-09", 99000, "Otro día")):
        r = cajero.post("/api/movimientos", json={"fecha": fecha, "tipo": "egreso", "valor": valor,
                                                  "cuenta_id": cuentas["efectivo"], "descripcion": texto,
                                                  "comprobante": "2997", "tercero_nombre": "Inmobiliaria del Sur"})
        assert r.status_code == 200, r.text
    r = admin.get("/imprimir/comprobante/2997", params={"fecha": DIA})
    assert r.status_code == 200
    assert r.context["pagina"] == "imprimir_comprobante" and r.context["titulo"] == "Comprobante de egreso"
    h = r.text
    assert "doc-media-carta" in h and "2997" in h and "TREINTA Y SEIS MIL PESOS M/CTE" in h
    assert "Arriendo de la bodega" in h and "Tintos para la oficina" in h and "Otro día" not in h
    assert "Inmobiliaria del Sur" in h and "Recibí conforme" in h and "Elaboró" in h
    firmas = h[h.index('class="doc-firmas'):h.index('class="doc-pie')]
    assert "Cajero" in firmas                          # elaboró quien registró el gasto
    assert admin.get("/imprimir/comprobante/9999", params={"fecha": DIA}).status_code == 404
    # sin fecha: el día más reciente en que se usó ese número
    assert "Otro día" not in admin.get("/imprimir/comprobante/2997").text
