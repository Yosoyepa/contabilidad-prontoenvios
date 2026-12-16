"""Configuración, rutas: datos del negocio y avisos (/api/config), categorías y palabras clave, usuarios y lo que
puede ver el cajero; todo cambio deja la bitácora con una frase que se entiende."""
from __future__ import annotations

import json
import re

import pytest


def _bitacora(sql, entidad: str) -> list[dict]:
    return sql("SELECT accion, entidad_id, detalle FROM bitacora WHERE entidad = ? ORDER BY id", (entidad,))


def _categoria(admin, clave: str) -> dict:
    return next(c for c in admin.get("/api/categorias").json() if c["clave"] == clave)


# ---------------------------------------------------------------------------------------------------------------------
# Negocio y avisos
# ---------------------------------------------------------------------------------------------------------------------
def test_guardar_el_negocio_deja_lo_que_cambio(admin, sql):
    r = admin.put("/api/config", json={"nombre_negocio": "Prontoenvíos Centro", "nit": "900.123.456-7",
                                       "direccion": "Calle 18 # 25-40", "telefono": "602 7000000",
                                       "correo": "oficina@prontoenvios.co", "responsable": "Ana Gómez",
                                       "pie_documentos": "Gracias por su confianza.", "ciudad": "Pasto, Nariño",
                                       "descripcion_negocio": "Punto Certipostal"})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["nombre_negocio"] == "Prontoenvíos Centro" and datos["direccion"] == "Calle 18 # 25-40"
    detalle = _bitacora(sql, "config")[-1]["detalle"]
    assert "Nombre del negocio: «Prontoenvíos Pasto» → «Prontoenvíos Centro»" in detalle
    assert "Dirección: — → «Calle 18 # 25-40»" in detalle
    # lo que no cambia no se anota (guardar sin cambiar nada no llena el historial)
    antes = len(_bitacora(sql, "config"))
    assert admin.put("/api/config", json={"nombre_negocio": "Prontoenvíos Centro"}).status_code == 200
    assert len(_bitacora(sql, "config")) == antes
    # la barra superior toma el nombre nuevo
    assert "Prontoenvíos Centro" in admin.get("/configuracion").text


def test_los_avisos_se_guardan_con_su_frase(admin, sql):
    r = admin.put("/api/config", json={"aviso_venta_desde": "300.000", "aviso_gasto_desde": 600000,
                                       "aviso_soporte_desde": "0", "cartera_plazo_dias": "45",
                                       "aviso_diferencia_caja": "2000", "aviso_respaldo_dias": "3",
                                       "comprobante_automatico": False, "fecha_inicio_uso": "2026-02-01",
                                       "aviso_verificacion_dias": "0"})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert (datos["aviso_venta_desde"], datos["comprobante_automatico"], datos["fecha_inicio_uso"]) == \
           ("300000", "no", "2026-02-01")
    detalle = _bitacora(sql, "config")[-1]["detalle"]
    assert "Confirmar ventas desde: 200000 → 300000" in detalle
    assert "Número de comprobante automático: si → no" in detalle


def test_el_texto_del_recordatorio_solo_acepta_marcas_conocidas(admin):
    r = admin.put("/api/config", json={"texto_recordatorio": "Hola {cliente}, debe {valor} desde {fecha}."})
    assert r.status_code == 400 and "{fecha}" in r.json()["detail"]
    r = admin.put("/api/config", json={"texto_recordatorio": "Hola {cliente}: {n_guias} guías por {valor}. {negocio}"})
    assert r.status_code == 200
    # vacío vuelve al texto de fábrica
    r = admin.put("/api/config", json={"texto_recordatorio": ""})
    assert r.status_code == 200 and r.json()["texto_recordatorio"].startswith("Buen día.")


def test_la_pistola_probada_se_guarda(admin):
    assert admin.get("/api/config").json()["pistola_probada"] == "no"
    assert admin.put("/api/config", json={"pistola_probada": "si"}).json()["pistola_probada"] == "si"


def test_permisos_del_cajero_con_frase_en_la_bitacora(admin, sql):
    r = admin.put("/api/config", json={"permisos_cajero": {"informes": False, "bancos": True, "movimientos": False,
                                                           "cartera": True}})
    assert r.status_code == 200
    assert json.loads(r.json()["permisos_cajero"])["informes"] is False
    detalle = _bitacora(sql, "config")[-1]["detalle"]
    assert "Lo que puede ver el cajero: Informes y utilidad: no; Movimientos de otros días: no" in detalle
    r = admin.put("/api/config", json={"permisos_cajero": {"informes": "talvez"}})
    assert r.status_code == 400


def test_denominaciones(admin, sql):
    r = admin.put("/api/config", json={"denominaciones": [1000, 50000, 2000, 50000]})
    assert r.status_code == 200 and json.loads(r.json()["denominaciones"]) == [50000, 2000, 1000]
    assert "Billetes y monedas del conteo" in _bitacora(sql, "config")[-1]["detalle"]
    assert admin.put("/api/config", json={"denominaciones": []}).status_code == 400


# ---------------------------------------------------------------------------------------------------------------------
# Categorías y palabras clave
# ---------------------------------------------------------------------------------------------------------------------
def test_las_categorias_del_sistema_no_se_desactivan(admin, sql):
    for clave in ("envios", "recaudo", "otros_ingresos", "otros_gastos", "propietaria", "impuestos"):
        c = _categoria(admin, clave)
        assert c["sistema"] is True
        r = admin.put(f"/api/categorias/{c['id']}", json={"nombre": c["nombre"], "tipo": c["tipo"], "activa": False})
        assert r.status_code == 400 and "no se puede desactivar" in r.json()["detail"], clave
    # pero se pueden renombrar
    c = _categoria(admin, "otros_gastos")
    r = admin.put(f"/api/categorias/{c['id']}", json={"nombre": "Gastos varios", "tipo": "egreso", "activa": True})
    assert r.status_code == 200 and r.json()["nombre"] == "Gastos varios"
    assert _bitacora(sql, "categoria")[-1]["detalle"] == "«Otros gastos» → «Gastos varios»"
    # las demás sí se desactivan, y queda dicho
    cafe = _categoria(admin, "cafeteria")
    assert cafe["sistema"] is False
    r = admin.put(f"/api/categorias/{cafe['id']}", json={"nombre": cafe["nombre"], "tipo": "egreso", "activa": False})
    assert r.status_code == 200 and r.json()["activa"] == 0
    assert _bitacora(sql, "categoria")[-1]["detalle"] == "Cafetería y refrigerios: desactivada"


def test_las_frases_de_las_categorias_del_sistema_dicen_pago_de_credito_y_entrega(admin):
    """PE-44 (decisiones 6 y 7 del glosario): la nota de Configuración › Categorías y el aviso al querer desactivarlas
    decían «es la de los cobros de créditos» y «separa los retiros de la propietaria de los gastos del negocio». Lo que
    entra por un crédito es un pago de crédito y lo que se lleva la propietaria, una entrega."""
    h = admin.get("/configuracion/categorias").text
    m = re.search(r'<script type="application/json" id="datos-config">(.*?)</script>', h, re.S)
    sistema = json.loads(m.group(1))["sistema"]
    assert sistema["recaudo"] == "es la de los pagos de créditos"
    assert sistema["propietaria"] == "separa las entregas a la propietaria de los gastos del negocio"
    for frase in sistema.values():
        for palabra in ("cobro", "recaudo", "abono", "retiro"):
            assert palabra not in frase.lower(), frase
    for clave in ("recaudo", "propietaria"):
        c = _categoria(admin, clave)
        r = admin.put(f"/api/categorias/{c['id']}", json={"nombre": c["nombre"], "tipo": c["tipo"], "activa": False})
        assert r.status_code == 400 and f"({sistema[clave]})" in r.json()["detail"], clave


def test_las_categorias_traen_sus_usos_y_reglas(admin):
    c = _categoria(admin, "cafeteria")
    assert c["usos"] == 0 and {"id", "patron", "prioridad", "categoria_id"} <= set(c["reglas"][0])
    assert [r["patron"] for r in c["reglas"]][:2] == ["agua en bolsa", "botellon*"]       # por prioridad


def test_crear_y_quitar_palabras_clave_con_bitacora(admin, sql):
    cafe = _categoria(admin, "cafeteria")
    r = admin.post("/api/reglas", json={"patron": "  Empanada* ", "categoria_id": cafe["id"]})
    assert r.status_code == 200 and r.json()["patron"] == "empanada*"
    rid = r.json()["id"]
    assert _bitacora(sql, "regla")[-1] == {"accion": "crear", "entidad_id": rid,
                                           "detalle": "empanada* → Cafetería y refrigerios"}
    # la misma palabra en otra categoría del mismo tipo se rechaza con la categoría que ya la tiene
    papeleria = _categoria(admin, "papeleria")
    r = admin.post("/api/reglas", json={"patron": "empanada*", "categoria_id": papeleria["id"]})
    assert r.status_code == 400 and "Cafetería y refrigerios" in r.json()["detail"]
    # repetida en la misma categoría: devuelve la que ya existe
    r = admin.post("/api/reglas", json={"patron": "EMPANADA*", "categoria_id": cafe["id"]})
    assert r.status_code == 200 and r.json()["id"] == rid
    assert admin.delete(f"/api/reglas/{rid}").json() == {"ok": True}
    assert _bitacora(sql, "regla")[-1] == {"accion": "borrar", "entidad_id": rid,
                                           "detalle": "empanada* → Cafetería y refrigerios"}
    # «Deshacer»: se vuelve a crear con la misma prioridad
    r = admin.post("/api/reglas", json={"patron": "empanada*", "categoria_id": cafe["id"], "prioridad": 40})
    assert r.status_code == 200 and r.json()["prioridad"] == 40


def test_probar_una_descripcion(admin, cajero):
    r = admin.get("/api/reglas/probar", params={"texto": "Agua en bolsa para la oficina"}).json()
    assert r["categoria"] == "Cafetería y refrigerios" and r["regla"]["patron"] == "agua en bolsa"
    r = admin.get("/api/reglas/probar", params={"texto": "qwerty asdfg"}).json()
    assert r["categoria"] == "Otros gastos" and r["regla"] is None
    assert admin.get("/api/reglas/probar", params={"texto": "x", "tipo": "otro"}).status_code == 400
    assert cajero.get("/api/reglas/probar", params={"texto": "agua"}).status_code == 403


def test_palabras_de_la_persona_le_ganan_a_las_de_fabrica(admin):
    """Sin prioridad, la palabra nueva lleva la de la persona (como en Clasificar gastos) y se escribe igual."""
    cafe = _categoria(admin, "cafeteria")
    r = admin.post("/api/reglas", json={"patron": "Tintos y Café*", "categoria_id": cafe["id"]})
    assert r.status_code == 200 and r.json()["patron"] == "tintos y cafe*" and r.json()["prioridad"] == 1
    assert admin.post("/api/reglas", json={"patron": "ab", "categoria_id": cafe["id"]}).status_code == 400


def test_crear_categoria_con_bitacora(admin, sql):
    r = admin.post("/api/categorias", json={"nombre": "  Publicidad ", "tipo": "egreso"})
    assert r.status_code == 200 and r.json()["nombre"] == "Publicidad"
    assert _bitacora(sql, "categoria")[-1]["detalle"] == "Publicidad (gasto)"
    assert admin.post("/api/categorias", json={"nombre": "publicidad", "tipo": "egreso"}).status_code == 400


# ---------------------------------------------------------------------------------------------------------------------
# Usuarios
# ---------------------------------------------------------------------------------------------------------------------
def test_usuarios_con_su_ultimo_ingreso(admin, cajero):
    usuarios = {u["usuario"]: u for u in admin.get("/api/usuarios").json()}
    assert set(usuarios) == {"admin", "cajero"}
    assert usuarios["cajero"]["ultimo_ingreso"]                     # entró en la fixture
    assert {"id", "usuario", "nombre", "rol", "activo", "creado_en", "ultimo_ingreso"} == set(usuarios["admin"])


@pytest.mark.parametrize("datos, frase", [
    ({"usuario": "", "nombre": "Ana", "clave": "clave-larga-1", "rol": "cajero"}, "usuario"),
    ({"usuario": "ana maría", "nombre": "Ana", "clave": "clave-larga-1", "rol": "cajero"}, "espacios"),
    ({"usuario": "a" * 41, "nombre": "Ana", "clave": "clave-larga-1", "rol": "cajero"}, "largo"),
    ({"usuario": "ana", "nombre": "A" * 81, "clave": "clave-larga-1", "rol": "cajero"}, "largo"),
    ({"usuario": "ana", "nombre": "Ana", "clave": "123", "rol": "cajero"}, "6 caracteres"),
    ({"usuario": "ana", "nombre": "Ana", "clave": "clave-larga-1", "rol": "jefe"}, "Rol"),
])
def test_crear_usuario_valida(admin, datos, frase):
    r = admin.post("/api/usuarios", json=datos)
    assert r.status_code == 400 and frase in r.json()["detail"]


def test_editar_usuario_deja_lo_que_cambio(admin, cajero, sql):
    uid = next(u["id"] for u in admin.get("/api/usuarios").json() if u["usuario"] == "cajero")
    r = admin.put(f"/api/usuarios/{uid}", json={"usuario": "cajero", "nombre": "Carlos Caja", "rol": "cajero",
                                                 "activo": False, "clave": "otra-clave-99"})
    assert r.status_code == 200
    detalle = _bitacora(sql, "usuario")[-1]["detalle"]
    assert detalle == "cajero (nombre «Cajero» → «Carlos Caja»; contraseña nueva; desactivado)"   # «usuario (cambios)»


def test_pasar_un_cajero_a_administrador_pide_contrasena_nueva(admin, cajero, sql):
    """La del cajero se aceptó con 6 caracteres: para administrador hacen falta 8, así que se pide una nueva."""
    uid = next(u["id"] for u in admin.get("/api/usuarios").json() if u["usuario"] == "cajero")
    datos = {"usuario": "cajero", "nombre": "Cajero", "rol": "admin"}
    r = admin.put(f"/api/usuarios/{uid}", json=datos)
    assert r.status_code == 400 and "contraseña nueva" in r.json()["detail"]
    assert next(u for u in admin.get("/api/usuarios").json() if u["id"] == uid)["rol"] == "cajero"   # nada cambió
    assert admin.put(f"/api/usuarios/{uid}", json={**datos, "clave": "clave-de-admin-1"}).status_code == 200
    assert _bitacora(sql, "usuario")[-1]["detalle"] == "cajero (rol: cajero → administrador; contraseña nueva)"
    # quien ya es administrador no necesita ponerla otra vez para cambiar el nombre
    assert admin.put(f"/api/usuarios/{uid}", json={**datos, "nombre": "Carlos"}).status_code == 200
