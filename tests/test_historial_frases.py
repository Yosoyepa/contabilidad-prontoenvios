"""Historial de cambios (F13, CF8): frases de la bitácora (app/services/historial.py), sin servidor web."""
from __future__ import annotations

import json
import re
import warnings
from datetime import date
from pathlib import Path

from app.services import historial

ANIO = date.today().year
D5 = f"{ANIO}-12-05"
D6 = f"{ANIO}-12-06"
NOMBRES = {"cuentas": {1: "Efectivo", 2: "Nequi"}, "categorias": {7: "Papelería", 8: "Aseo"},
           "terceros": {30: "Droguería La 14"}, "usuarios": {1: "Ana Pérez", 2: "Carlos"}}
VENTA = {"id": 41, "fecha": D5, "tipo": "ingreso", "valor": 20000, "es_credito": 0, "guia": "700012345678",
         "categoria_clave": "envios", "categoria": "Envíos", "tercero": None, "cuenta": "Efectivo"}


def f(accion, entidad=None, detalle=None, entidad_id=None, mov=None, **extra):
    fila = {"accion": accion, "entidad": entidad, "detalle": detalle, "entidad_id": entidad_id, **extra}
    return historial.frase(fila, mov, NOMBRES)


# ---------------------------------------------------------------- movimientos
def test_movimientos():
    assert f("crear", "movimiento", f"ingreso 18000 {D5} guía 700012345678", 41, VENTA) == \
        "Registró una venta de $ 18.000 (guía 700012345678) del 5 de diciembre."
    gasto = {"id": 9, "fecha": D6, "tipo": "egreso", "valor": 15000, "categoria_clave": "papeleria",
             "categoria": "Papelería"}
    assert f("crear", "movimiento", f"egreso 15000 {D6}", 9, gasto) == \
        "Registró un gasto de $ 15.000 en Papelería del 6 de diciembre."
    entrega = {"id": 3, "fecha": D6, "tipo": "egreso", "valor": 300000, "categoria_clave": "propietaria"}
    assert f("anular", "movimiento", "se registró dos veces", 3, entrega) == \
        "Anuló la entrega de $ 300.000 del 6 de diciembre. Motivo: «se registró dos veces»."
    credito = {"id": 4, "fecha": D5, "tipo": "ingreso", "valor": 18000, "es_credito": 1, "tercero": "Droguería La 14"}
    assert f("restaurar", "movimiento", None, 4, credito) == \
        "Restauró el crédito de $ 18.000 a Droguería La 14 del 5 de diciembre, que estaba anulado."
    cambios = json.dumps({"valor": [18000, 20000], "guia": [None, "700012345678"], "cuenta_id": [1, 2],
                          "descripcion": ["", "Envío a Ipiales"], "es_credito": [0, 1]})
    assert f("editar", "movimiento", cambios, 41, VENTA) == (
        "Corrigió la venta de $ 20.000 (guía 700012345678) del 5 de diciembre: valor de $ 18.000 a $ 20.000, "
        "agregó la guía 700012345678, cuenta de Efectivo a Nequi, agregó la descripción «Envío a Ipiales» y lo "
        "marcó como crédito.")
    # el movimiento ya no existe (se deshizo la importación): lo que dice el detalle
    assert f("crear", "movimiento", f"transferencia 50000 {D5}", 99) == \
        "Registró un traslado de $ 50.000 del 5 de diciembre."
    # detalle viejo en texto libre
    assert f("editar", "movimiento", "cambió el valor", 99) == "Corrigió un movimiento: cambió el valor."


def test_movimiento_en_su_propia_historia():
    fila = {"accion": "editar", "entidad": "movimiento", "entidad_id": 41,
            "detalle": json.dumps({"valor": [18000, 20000]})}
    assert historial.frase(fila, VENTA, NOMBRES, en_movimiento=True) == "Lo corrigió: valor de $ 18.000 a $ 20.000."
    fila = {"accion": "crear", "entidad": "movimiento", "entidad_id": 41, "detalle": f"ingreso 18000 {D5}"}
    assert historial.frase(fila, VENTA, NOMBRES, en_movimiento=True) == "Lo registró por $ 18.000."


# ---------------------------------------------------------------- caja, mes y Certipostal
def test_caja_y_cierres():
    assert f("base_caja", "cierre", f"{D6} base 50000") == "Guardó la base de la caja del 6 de diciembre: $ 50.000."
    assert f("cerrar_caja", "cierre", f"{D6} contado 54000 esperado 54000 diferencia 0") == \
        "Cerró la caja del 6 de diciembre: contó $ 54.000 y el programa esperaba $ 54.000; cuadró."
    assert f("cerrar_caja", "cierre", f"{D6} contado 52000 esperado 54000 diferencia -2000").endswith(
        "faltaron $ 2.000.")
    assert f("reabrir_caja", "cierre", D6) == "Reabrió la caja del 6 de diciembre."
    assert f("cerrar_mes", "mes", f"noviembre de {ANIO}", ANIO * 100 + 11) == f"Cerró el mes de noviembre de {ANIO}."
    assert f("reabrir_mes", "mes", f"noviembre de {ANIO}. Motivo: faltaba un gasto", ANIO * 100 + 11) == \
        f"Reabrió el mes de noviembre de {ANIO}. Motivo: faltaba un gasto."
    assert f("observacion_reporte", "conciliacion", f"{D5}: la guía 12 se anuló") == \
        "Escribió una observación en la comparación con Certipostal del 5 de diciembre: «la guía 12 se anuló»."


# ---------------------------------------------------------------- ingresos, copias y configuración
def test_ingresos_al_programa():
    # Decisión 8 del glosario: «entrar», nunca «ingresar» ni «iniciar sesión»
    assert f("iniciar_sesion", "usuario", "desde 127.0.0.1", 1) == "Entró al programa desde este computador."
    assert f("iniciar_sesion", "usuario", "desde 192.168.1.20", 1) == \
        "Entró al programa desde el equipo 192.168.1.20."
    assert f("inicio_fallido", "usuario", "«Ana» desde 127.0.0.1", 1) == \
        "Intento de entrar con una contraseña equivocada para el usuario «Ana» desde este computador."
    assert f("inicio_fallido", "usuario", "«pepe» desde 127.0.0.1", None) == \
        "Intento de entrar con el usuario «pepe», que no existe desde este computador."
    assert historial.TEMAS["ingresos"] == "Entradas al programa"
    assert f("cerrar_sesion", "usuario", None, 1) == "Salió del programa."
    assert f("restablecer_clave", "usuario", "con el código del archivo; desde 127.0.0.1", 2) == \
        "Restableció la contraseña de Carlos con el código del archivo desde este computador."


def test_quien_sin_entrar_y_el_programa():
    """La columna «Quién» de lo que no hizo una persona con su sesión (decisión 8: «entrar», nunca «ingresar»)."""
    assert historial.persona_de({"accion": "inicio_fallido", "usuario_id": None}) == "Sin entrar"
    assert historial.persona_de({"accion": "restablecer_clave_pedido", "usuario_id": None}) == "Sin entrar"
    assert historial.persona_de({"accion": "copia_fallida", "usuario_id": None}) == "El programa"
    assert historial.persona_de({"accion": "editar", "usuario_id": 7}) == "Usuario borrado"
    assert historial.persona_de({"accion": "editar", "usuario_id": 1, "usuario": "Administradora"}) == "Administradora"


def test_copias_y_configuracion():
    assert f("copia_fallida", "copia", "copia automática: no hay espacio suficiente en el disco") == \
        "Falló la copia automática: no hay espacio suficiente en el disco."
    assert f("carpeta_copias", "config", r"«E:\Copias»") == r"Eligió dónde guardar la segunda copia: E:\Copias."
    assert f("carpeta_copias", "config", r"sin segunda copia (antes «E:\Copias»)") == \
        r"Dejó de guardar la segunda copia (estaba en E:\Copias)."
    # las copias se nombran por su fecha, como en la lista de copias, no por el nombre del archivo (revisión RCO-07)
    assert f("recuperar_copia", "copia", "contabilidad_20261205_080000_manual.db: 11.060 movimientos hasta el "
                                         f"{D5}; antes se guardó contabilidad_20261207_103000_antes-de-restaurar.db") == (
        "Recuperó la copia de seguridad del 5 dic 2026, 8:00\u00a0a.\u00a0m., con 11.060 movimientos hasta el "
        "5 de diciembre (antes se guardó la copia del 7 dic 2026, 10:30\u00a0a.\u00a0m.).")
    # deshacer una recuperación también es recuperar_copia (la copia «antes de restaurar»)
    assert f("recuperar_copia", "copia", "contabilidad_20261207_075758_antes-de-restaurar.db: 11.067 movimientos hasta "
                                         f"el {D5}; antes se guardó contabilidad_y.db; para deshacer la anterior") == (
        "Deshizo la recuperación de una copia de seguridad: los datos volvieron a como estaban, con 11.067 "
        "movimientos hasta el 5 de diciembre (antes se guardó contabilidad_y.db).")
    # y dice cuál copia se había puesto: la anotación de esa recuperación se fue con los datos (revisión RCO-11)
    assert f("recuperar_copia", "copia", "contabilidad_20261207_075758_antes-de-restaurar.db: 11.067 movimientos hasta "
                                         f"el {D5}; antes se guardó contabilidad_20261207_080102_antes-de-restaurar.db; "
                                         "para deshacer la anterior; que había puesto "
                                         "contabilidad_20261205_080000_manual.db") == (
        "Deshizo la recuperación de la copia de seguridad del 5 dic 2026, 8:00 a. m.: los datos volvieron a "
        "como estaban, con 11.067 movimientos hasta el 5 de diciembre (antes se guardó la copia del 7 dic 2026, "
        "8:01 a. m.).")
    assert f("recuperar_copia", "copia", f"contabilidad_x.db: 1 movimientos hasta el {D5}; desde el primer uso") == (
        "Recuperó la copia de seguridad contabilidad_x.db, con 1 movimiento hasta el 5 de diciembre (desde el primer "
        "uso).")
    ruta = r"E:\Copias de contabilidad\contabilidad_20261205_080000_manual.db"
    assert f("recuperar_copia", "copia", f"contabilidad_20261205_080000_manual.db: 2 movimientos hasta el {D5}; "
                                         f"desde el archivo «{ruta}»") == (
        "Recuperó la copia de seguridad del 5 dic 2026, 8:00\u00a0a.\u00a0m., con 2 movimientos hasta el 5 de diciembre "
        f"(desde el archivo «{ruta}»).")
    assert f("descargar_copia", "copia", "contabilidad_20261205_180501_cierre_2.db") == \
        "Descargó la copia de seguridad del 5 dic 2026, 6:05\u00a0p.\u00a0m."
    assert f("descargar_copia", "copia", "contabilidad_20261399_180501_cierre.db") == \
        "Descargó la copia de seguridad contabilidad_20261399_180501_cierre.db."
    assert f("configurar", "config", "nombre_negocio, nit, respaldo_automatico") == \
        "Cambió la configuración: nombre del negocio, NIT, copia automática."
    assert f("crear", "regla", "papeleria → Papelería") == "Creó la regla: lo que diga «papeleria» va a Papelería."
    assert f("editar", "usuario", "carlos (contraseña, rol)", 2) == "Cambió el usuario «carlos»: contraseña, rol."
    assert f("saldar_historico", "cartera", f"hasta {D5}: 3 créditos", 30) == \
        "Dio por pagados 3 créditos de Droguería La 14 hasta el 5 de diciembre."
    assert f("deshacer_importacion", "importacion", json.dumps({"movimientos": 12, "dias": 2})) == \
        "Deshizo una importación de Excel: se quitaron 12 movimientos de 2 días."
    assert f("deshacer_importacion", "importacion", json.dumps({"movimientos": 1, "dias": 1})) == \
        "Deshizo una importación de Excel: se quitó 1 movimiento de 1 día."
    assert f("deshacer_importacion", "importacion", json.dumps({"movimientos": 1250, "dias": 31})) == \
        "Deshizo una importación de Excel: se quitaron 1.250 movimientos de 31 días."
    assert f("clasificar", "gastos", json.dumps({"categoria": "Aseo", "n": 4, "total": 52000, "tercero": None})) == \
        "Clasificó 4 gastos por $ 52.000 en Aseo."
    assert f("puesta_en_marcha_paso", "puesta_en_marcha", "Traer los libros de Excel: hecho (marcado a mano).") == \
        "Marcó como hecho el paso «Traer los libros de Excel» de la puesta en marcha."
    assert f("puesta_en_marcha_ocultar", "puesta_en_marcha", "Ocultó la puesta en marcha de Inicio.") == \
        "Ocultó la puesta en marcha de Inicio."


def test_acciones_desconocidas_se_leen_bien():
    assert f("verificar_saldo", "cuenta", f"saldo del banco {D6}: $ 1.200.000", 2).startswith(
        "Verificó el saldo de Nequi: saldo del banco 6 de diciembre")
    raro = f("hacer_magia", "sombrero", json.dumps({"valor": 5000, "conejos": 2}))
    assert raro == "Hacer magia (sombrero): valor $ 5.000; conejos 2."
    assert f("marcar_revisado", "movimiento_raro", "x") == "Marcó revisado: x."


def test_saldo_inicial_con_la_palabra_del_glosario():
    """Decisión 1 del glosario: «saldo inicial», nunca «saldo de partida»."""
    assert f("saldo_inicial", "cuenta", "Nequi: $ 50.000 desde el 05/12/2026", 2) == \
        "Cambió el saldo inicial de Nequi: $ 50.000 desde el 05/12/2026."
    assert f("", None, None) == "Cambio."


# ---------------------------------------------------------------- temas, delicados y enlaces
def test_temas_delicados_y_enlaces():
    fila = {"accion": "editar", "entidad": "movimiento", "entidad_id": 41, "detalle": json.dumps({"guia": ["1", "2"]})}
    assert historial.tema_de(fila) == "movimientos" and not historial.es_delicado(fila)
    fila["detalle"] = json.dumps({"valor": [1, 2]})
    assert historial.es_delicado(fila)
    assert historial.enlace(fila, VENTA) == {"url": f"/caja/{D5}?movimiento=41", "texto": "Ver en la caja"}
    assert historial.tema_de({"accion": "iniciar_sesion", "entidad": "usuario"}) == "ingresos"
    assert historial.tema_de({"accion": "crear", "entidad": "usuario"}) == "configuracion"
    assert historial.es_delicado({"accion": "crear", "entidad": "usuario"})
    assert historial.es_delicado({"accion": "reabrir_caja", "entidad": "cierre", "detalle": D6})
    assert historial.enlace({"accion": "reabrir_caja", "entidad": "cierre", "detalle": D6}) == \
        {"url": f"/caja/{D6}", "texto": "Ver la caja"}
    assert historial.enlace({"accion": "cerrar_mes", "entidad": "mes", "entidad_id": 202611})["url"] == \
        "/caja/mes/2026-11"
    assert historial.enlace({"accion": "saldar_historico", "entidad": "cartera", "entidad_id": 30})["url"] == \
        "/cartera?cliente=30"
    assert historial.enlace({"accion": "configurar", "entidad": "config", "detalle": "aviso_respaldo_dias"})["url"] \
        == "/configuracion/avisos"
    assert historial.enlace({"accion": "iniciar_sesion", "entidad": "usuario"}) is None


# ---------------------------------------------------------------- cartera y clientes (área Cartera)
def test_cartera_depurada_y_clientes():
    # Los lotes de Cartera son una letra, la fecha y un código (E… unir pagos, S… dar por pagados, A… asignar
    # cliente): el código sirve para deshacer y no sale en la frase (PE-50). Los de antes («Lote 3.») tampoco.
    assert f("enlazar_pagos", "cartera",
             "3 créditos quedaron pagados con la venta que ya tenían registrada ($ 45.000); esas ventas pasaron a ser "
             "pagos de crédito. Lote E20261207-1a2b3c4d.") == \
        ("Unió créditos con los pagos que ya estaban registrados: 3 créditos quedaron pagados con la venta que ya "
         "tenían registrada ($ 45.000); esas ventas pasaron a ser pagos de crédito.")
    assert f("deshacer_enlace", "cartera",
             "2 créditos ($ 30.000) volvieron a quedar pendientes y las ventas que los pagaban volvieron a su categoría "
             "de antes. Lote E20261207-1a2b3c4d.") == \
        ("Deshizo la unión de créditos con sus pagos: 2 créditos ($ 30.000) volvieron a quedar pendientes y las "
         "ventas que los pagaban volvieron a su categoría de antes.")
    assert f("asignar_cliente", "cartera", "2 créditos sin cliente ($ 30.000) quedaron a nombre de Droguería La 14. "
             "Lote 3.", 30) == ("Puso créditos sin cliente a nombre de Droguería La 14: 2 créditos sin cliente "
                                "($ 30.000) quedaron a nombre de Droguería La 14.")
    assert f("quitar_cliente", "cartera", "1 crédito ($ 4.000) volvió a quedar sin cliente. Lote A20261207-0f9e8d7c.",
             30) == "Deshizo una asignación de cliente: 1 crédito ($ 4.000) volvió a quedar sin cliente."
    assert f("deshacer_pagados", "cartera", f"hasta {D5}: 5 créditos ($ 60.000) volvieron a quedar pendientes. "
             "Lote S20261207-1a2b3c4d.", 30) == \
        "Deshizo «dar por pagados»: hasta el 5 de diciembre, 5 créditos ($ 60.000) volvieron a quedar pendientes."
    # «dar por pagados» con un solo crédito concuerda (PE-51)
    assert f("saldar_historico", "cartera", f"hasta {D5}: 1 crédito ($ 4.000, de un cliente), sin recibir dinero. "
             "Lote S20261207-1a2b3c4d.", 30) == "Dio por pagado 1 crédito de Droguería La 14 hasta el 5 de diciembre."
    assert f("saldar_historico", "cartera", f"hasta {D5}: 1250 créditos ($ 9.000.000, con y sin cliente), sin "
             "recibir dinero. Lote S20261207-1a2b3c4d.") == "Dio por pagados 1.250 créditos hasta el 5 de diciembre."
    assert f("marcar_cartera_depurada", "cartera", "La cartera quedó en $ 1.200.000 de 34 clientes.") == \
        "Marcó la cartera como depurada: la cartera quedó en $ 1.200.000 de 34 clientes."
    assert f("crear", "tercero", "Papelería El Sol", 31) == "Creó el cliente Papelería El Sol."
    assert f("borrar", "tercero", "Papelería El Sol", 31) == "Borró el cliente Papelería El Sol."
    assert f("editar", "tercero", json.dumps({"telefono": ["", "3001234567"], "direccion": [None, "Cra 5"]}), 30) == \
        "Cambió el teléfono y la dirección del cliente Droguería La 14."
    assert f("copiar_del_reporte", "tercero", json.dumps({"telefono": "3001234567"}), 30) == \
        "Copió del reporte de Certipostal el teléfono del cliente Droguería La 14."
    # enlaces: la cartera del cliente; un cliente borrado no tiene a dónde ir
    assert historial.enlace({"accion": "asignar_cliente", "entidad": "cartera", "entidad_id": 30}) == \
        {"url": "/cartera?cliente=30", "texto": "Ver la cartera"}
    assert historial.enlace({"accion": "marcar_cartera_depurada", "entidad": "cartera"}) == \
        {"url": "/cartera", "texto": "Ver la cartera"}
    assert historial.enlace({"accion": "borrar", "entidad": "tercero", "entidad_id": 31}) is None
    assert historial.es_delicado({"accion": "enlazar_pagos", "entidad": "cartera"})
    assert historial.es_delicado({"accion": "borrar", "entidad": "tercero"})
    for par in (("asignar_cliente", "cartera"), ("crear", "tercero"), ("copiar_del_reporte", "tercero")):
        assert historial.conocida(*par), par


def test_lo_que_anota_depurar_la_cartera_se_lee_sin_el_lote(conn):
    """Con lo que de verdad anota services/cartera.py (unir un pago, asignar cliente, dar por pagados y deshacer cada
    cosa): ninguna frase del Historial termina con el código del lote (PE-50) y uno solo va en singular (PE-51)."""
    from app import db
    from app.services import cartera, terceros
    from app.services import movimientos as mv
    from app.services.categorizar import Categorizador

    with db.transaccion(conn):
        envios = Categorizador(conn).id_por_clave("envios")
        efectivo = mv.cuentas_por_clave(conn)["efectivo"]
        cliente = terceros.obtener_o_crear(conn, "Papelería El Sol")
        credito = mv.crear(conn, fecha="2025-10-01", tipo="ingreso", valor=12000, es_credito=True, tercero_id=cliente,
                           guia="710000000001", categoria_id=envios, origen="importacion")
        pago = mv.crear(conn, fecha="2025-10-15", tipo="ingreso", valor=12000, cuenta_id=efectivo,
                        guia="710000000001", categoria_id=envios, origen="importacion")
        sin_cliente = mv.crear(conn, fecha="2025-10-02", tipo="ingreso", valor=4000, es_credito=True,
                               guia="710000000002", categoria_id=envios, origen="importacion")
        lotes = [cartera.enlazar_pagos(conn, [{"credito_id": credito, "pago_id": pago}])["lote"]]
        cartera.deshacer_lote(conn, lotes[-1])
        lotes.append(cartera.asignar_cliente(conn, [sin_cliente], tercero_id=cliente)["lote"])
        cartera.deshacer_lote(conn, lotes[-1])
        lotes.append(cartera.dar_por_pagados(conn, "2025-10-01", "cliente", cliente)["lote"])
        cartera.deshacer_lote(conn, lotes[-1])
    assert all(lotes) and [lote[0] for lote in lotes] == ["E", "A", "S"]

    items = [i for i in historial.consultar(conn)["items"] if i["tema"] == "cartera"]
    frases = {i["accion"]: i["frase"] for i in items}
    assert set(frases) >= {"enlazar_pagos", "deshacer_enlace", "asignar_cliente", "quitar_cliente",
                           "saldar_historico", "deshacer_pagados"}
    for accion, texto in frases.items():
        assert "Lote" not in texto and not any(lote in texto for lote in lotes), (accion, texto)
        assert texto.endswith("."), (accion, texto)
    assert frases["saldar_historico"] == \
        f"Dio por pagado 1 crédito de Papelería El Sol hasta el {historial.dia('2025-10-01')}."
    assert frases["enlazar_pagos"].endswith("pago de crédito.")


# ---------------------------------------------------------------- todas las acciones del código
_LLAMADA = re.compile(r"""(?:bitacora|_lote)\(\s*conn,\s*[^,]+,\s*"([a-z_]+)",\s*"([a-z_]+)\"""")


def test_todas_las_acciones_del_codigo_tienen_frase():
    """Cada db.bitacora(conn, usuario, "accion", "entidad", ...) del programa da una frase sin códigos crudos. Si una
    acción nueva todavía no tiene frase propia, se avisa (la frase genérica igual se lee bien)."""
    raiz = Path(__file__).resolve().parents[1] / "app"
    pares = set()
    for archivo in raiz.rglob("*.py"):
        pares |= set(_LLAMADA.findall(archivo.read_text(encoding="utf-8")))
    assert len(pares) > 40
    sin_frase = sorted(p for p in pares if not historial.conocida(*p))
    if sin_frase:
        warnings.warn(f"Acciones de la bitácora sin frase propia en historial.py: {sin_frase}")
    for accion, entidad in pares:
        texto = historial.frase({"accion": accion, "entidad": entidad, "detalle": "algo", "entidad_id": 1}, None,
                                NOMBRES)
        assert texto and texto[0].isupper() and texto.endswith((".", "»", ")")), (accion, entidad, texto)
        assert accion not in texto or "_" not in accion, (accion, texto)
