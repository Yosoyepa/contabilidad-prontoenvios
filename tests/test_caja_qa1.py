"""Ronda 1 de pruebas (QA1), área Caja del día: cada prueba reproduce un hallazgo confirmado y comprueba el arreglo.

QA1-cajero-01  la base: el campo selecciona la cifra al entrar (un clic y lo escrito ya no se pega a la propuesta),
               una base desproporcionada pide confirmación con la cifra en palabras y nota obligatoria, y el campo es
               ancho para la cifra completa
QA1-cifras-02  la base del día siguiente lleva el efectivo que entró o salió del último día cerrado después de contarlo;
               lo registrado tarde que explica la diferencia del cierre (ya estaba en el conteo) no va dos veces; un
               día cerrado cuya base cambió después lo dice, y al reabrirlo la base vuelve a ser la propuesta
QA1-cifras-01  la hoja de un día que cambió después del cierre cuadra: debe haber con lo registrado después, lo
               registrado después, lo que debía haber al cerrar, el contado y la diferencia al cerrar
QA1-cajero-02  un gasto o una entrega en efectivo mayor que lo que hay en la caja pregunta antes de guardarse; con lo
               registrado en negativo el cierre no dice «Sobran» ni deja cerrar
QA1-cajero-03  «Reabrir y cerrar de nuevo» trae el conteo, la entrega y las observaciones del cierre anterior
QA1-cajero-05  la lista de ventas de la hoja es una sola tabla, en dos columnas que se reparten por hoja
QA1-cajero-06  gastos y entregas: títulos fijos al desplazar y el aviso «Más abajo» cuando algo no se ve
QA1-cajero-09  el título «Detalle» del libro queda fijo como los demás
QA1-cajero-10  la deuda del cliente se busca con la misma clave del servidor (util.normalizar_nombre)
QA1-cajero-11  la franja del pie no corta los rótulos con menos de 1600 px
QA1-cajero-12  el crédito sin pagar leído con la pistola no es un error: Enter registra el pago
QA1-cajero-13  la guía nueva solo menciona el reporte si se comparó, y con el valor escrito dice que Enter la registra
QA1-cajero-14  el campo del cliente del crédito es ancho
QA1-cajero-15  el concepto de un gasto o una entrega baja a un segundo renglón en vez de cortarse

Lo que se ve (clics, teclas y capturas a 1366 × 697 y 1920 × 1009) lo probó el guion de la corrección con Edge.
"""
from __future__ import annotations

import re

from app import db
from app.config import APP_DIR
from app.services import caja, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import _TITULOS

D1, D2, D3, D4 = "2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"
PLANTILLA = APP_DIR / "templates" / "caja.html"
JS = APP_DIR / "static" / "js" / "caja.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "caja.css"


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
def _cu(conn) -> dict[str, int]:
    return mv.cuentas_por_clave(conn)


def _cat(conn, clave: str) -> int:
    return Categorizador(conn).id_por_clave(clave)


def mov(conn, fecha, valor, tipo="ingreso", cuenta="efectivo", **extra) -> int:
    with db.transaccion(conn):
        if extra.pop("credito", False):
            extra["tercero_id"] = terceros.obtener_o_crear(conn, extra.pop("cliente", "Cliente"))
            return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, es_credito=True, **extra)
        return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, cuenta_id=_cu(conn)[cuenta], **extra)


def gasto(conn, fecha, valor, concepto="Domicilio") -> int:
    return mov(conn, fecha, valor, tipo="egreso", categoria_id=_cat(conn, "papeleria"), descripcion=concepto)


def pago_credito(conn, fecha, valor) -> int:
    return mov(conn, fecha, valor, categoria_id=_cat(conn, "recaudo"), descripcion="Pago de crédito")


def cerrar(conn, fecha, contado, entrega=0) -> dict:
    with db.transaccion(conn):
        return caja.cerrar(conn, fecha, {"otros": contado}, entrega)


def reabrir(conn, fecha) -> None:
    with db.transaccion(conn):
        caja.reabrir(conn, fecha, None, motivo="Cerrar con los cambios")


def _js() -> str:
    return JS.read_text(encoding="utf-8")


def _metodo(js: str, nombre: str) -> str:
    """El cuerpo de un método de Alpine.data('caja') (sangría de 6 espacios)."""
    m = re.search(r"\n      (?:async )?" + re.escape(nombre) + r"\([^)]*\) \{\n(.*?)\n      \},?\n", js, re.S)
    assert m, f"caja.js no tiene {nombre}()"
    return m.group(1)


def _texto(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ").replace("\xa0", " ")).strip()


def _seccion(html: str, titulo: str) -> str:
    i = html.index(titulo)
    return html[i:html.index("</table>", i)]


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cifras-02: la base del día siguiente
# ---------------------------------------------------------------------------------------------------------------------
def test_la_base_lleva_lo_que_entro_despues_de_contar(conn):
    """El caso del hallazgo: el día 1 se cierra cuadrado (54.000, entrega 4.000: quedan 50.000) y después se registra
    con esa fecha un pago de crédito de 20.000 en efectivo. La base del día 2 era 50.000 y, con la caja completa
    (88.500), el cierre decía «Sobró $ 20.000». Ahora la propuesta es 70.000 y el cierre cuadra."""
    mov(conn, D1, 54000)
    cerrar(conn, D1, 54000, entrega=4000)
    pago_credito(conn, D1, 20000)                          # después del cierre, con la fecha del día 1
    r = caja.resumen_dia(conn, D2)
    assert r["ultimo_cierre"] == {"fecha": D1, "queda": 50000, "cambio": 20000}
    assert r["base_sugerida"] == 70000 and r["base_inicial"] == 70000 and caja.sugerir_base(conn, D2) == 70000
    for valor in (15000, 8500, 5000):
        mov(conn, D2, valor)
    pago_credito(conn, D2, 26000)
    gasto(conn, D2, 6000)
    mov(conn, D2, 20000, tipo="egreso", categoria_id=_cat(conn, "propietaria"), descripcion="Entrega de turno")
    with db.transaccion(conn):
        mv.crear(conn, fecha=D2, tipo="transferencia", valor=10000, cuenta_id=_cu(conn)["efectivo"],
                 cuenta_destino_id=_cu(conn)["banco"])
    c = cerrar(conn, D2, 88500, entrega=38500)
    assert (c["cierre"]["base_inicial"], c["cierre"]["efectivo_esperado"], c["cierre"]["diferencia"]) == (70000, 88500, 0)
    assert caja.resumen_dia(conn, D3)["ultimo_cierre"] == {"fecha": D2, "queda": 50000, "cambio": 0}


def test_lo_registrado_tarde_que_explica_la_diferencia_no_va_dos_veces(conn):
    """Lo que se registra después del cierre y explica su diferencia ya estaba en el conteo: un domicilio pagado con la
    caja que se olvidó registrar (por eso faltaron 15.000) o una venta repetida que se anula (por eso faltó). No se
    resta otra vez de la base del día siguiente. Lo que no explica la diferencia sí va."""
    mov(conn, D1, 60000)
    cerrar(conn, D1, 45000)                                # faltaron 15.000
    gasto(conn, D1, 15000)                                 # el domicilio, registrado después
    assert caja.resumen_dia(conn, D2)["ultimo_cierre"] == {"fecha": D1, "queda": 45000, "cambio": 0}
    assert caja.sugerir_base(conn, D2) == 45000
    # explica solo una parte: faltaron 7.000, se registra un gasto olvidado de 2.000 (los otros 5.000 se perdieron)
    mov(conn, D2, 10000)
    cerrar(conn, D2, 48000)                                # 45.000 + 10.000 = 55.000: faltaron 7.000
    gasto(conn, D2, 2000)
    assert caja.sugerir_base(conn, D3) == 48000
    # al revés de la diferencia: faltaron 5.000 y después entra un pago de 3.000 (no estaba en el conteo)
    mov(conn, D3, 2000)
    cerrar(conn, D3, 45000)                                # 48.000 + 2.000 = 50.000: faltaron 5.000
    pago_credito(conn, D3, 3000)
    assert caja.resumen_dia(conn, D4)["ultimo_cierre"]["cambio"] == 3000 and caja.sugerir_base(conn, D4) == 48000
    # una venta repetida que se anula después del cierre (por eso faltó)
    dia5, dia6 = "2026-03-06", "2026-03-07"
    with db.transaccion(conn):
        caja.guardar_base(conn, dia5, 0, None)
    mov(conn, dia5, 30000)
    repetida = mov(conn, dia5, 12000)
    cerrar(conn, dia5, 30000)                              # faltaron 12.000
    with db.transaccion(conn):
        mv.anular(conn, repetida, "Se registró dos veces")
    assert caja.sugerir_base(conn, dia6) == 30000


def test_sin_nada_registrado_despues_del_cierre_la_base_es_lo_que_quedo(conn):
    """Un cierre cuyo cuadre de ahora no da lo guardado sin que nada del día se haya tocado después (datos viejos, de
    otra versión) no mueve la base: el cambio es solo lo que se registró, cambió o anuló después de contar."""
    mov(conn, D1, 54000)
    cerrar(conn, D1, 54000, entrega=4000)
    with db.transaccion(conn):
        conn.execute("UPDATE cierres SET efectivo_esperado = 60000, diferencia = -6000, cerrado_en = '2099-01-01 00:00:00'"
                     " WHERE fecha = ?", (D1,))
    assert caja.resumen_dia(conn, D2)["ultimo_cierre"] == {"fecha": D1, "queda": 50000, "cambio": 0}
    # una venta del día 1 que después del cierre se pasa a otro día: el día 1 no tiene nada nuevo, la bitácora sí
    venta = mov(conn, D1, 7000)
    with db.transaccion(conn):
        conn.execute("UPDATE movimientos SET creado_en = '1999-01-01 00:00:00' WHERE fecha = ?", (D1,))
        conn.execute("UPDATE cierres SET efectivo_contado = 61000, efectivo_esperado = 61000, diferencia = 0, "
                     "queda_en_caja = 57000, cerrado_en = '2000-01-01 00:00:00' WHERE fecha = ?", (D1,))
    assert caja.resumen_dia(conn, D2)["ultimo_cierre"] == {"fecha": D1, "queda": 57000, "cambio": 0}
    with db.transaccion(conn):
        mv.actualizar(conn, venta, {"fecha": D3})
    assert caja.resumen_dia(conn, D2)["ultimo_cierre"]["cambio"] == -7000


def test_un_dia_cerrado_dice_si_su_base_cambio(conn):
    """Segunda parte del hallazgo: el día 2 ya se había cerrado con la base vieja (50.000) y un sobrante falso de 20.000.
    El día 2 lo dice: se cerró con 50.000, hoy la propuesta es 70.000 y con ella la diferencia es 0; sigue igual
    después de cerrar de nuevo el día 1 (quedan 70.000). Al reabrirlo, la base es la propuesta y el cierre cuadra."""
    mov(conn, D1, 54000)
    cerrar(conn, D1, 54000, entrega=4000)                  # quedan 50.000
    mov(conn, D2, 15000)
    c = cerrar(conn, D2, 85000)                            # con los 20.000 que entraron el día 1 después del cierre
    assert c["cierre"]["diferencia"] == 20000 and c["base_tras_cierre"] is None
    pago_credito(conn, D1, 20000)                          # se registran después: el día 2 ya estaba cerrado
    r = caja.resumen_dia(conn, D2)
    assert r["base_tras_cierre"] == {"base_al_cerrar": 50000, "base_ahora": 70000, "diferencia_al_cerrar": 20000,
                                     "diferencia_ahora": 0}
    assert r["cambios_tras_cierre"] is None                # su propio cuadre no cambió
    reabrir(conn, D1)
    cerrar(conn, D1, 74000, entrega=4000)                  # el día 1 de nuevo: quedan 70.000
    assert caja.resumen_dia(conn, D2)["base_tras_cierre"]["base_ahora"] == 70000
    reabrir(conn, D2)
    r = caja.resumen_dia(conn, D2)
    assert (r["base_guardada"], r["base_inicial"], r["base_distinta"]) == (None, 70000, False)
    c = cerrar(conn, D2, 85000)
    assert (c["cierre"]["base_inicial"], c["cierre"]["diferencia"], c["base_tras_cierre"]) == (70000, 0, None)


def test_la_base_escrita_a_mano_se_respeta(conn):
    """Una base distinta de la propuesta, escrita con su nota, no se cambia sola: el día cerrado no avisa y al
    reabrirlo sigue la suya. La propuesta confirmada con Enter (la ayuda lo pide así cada mañana) sí sigue a la
    propuesta: si no, el aviso no saldría nunca."""
    mov(conn, D1, 50000)
    cerrar(conn, D1, 50000)
    with db.transaccion(conn):
        caja.guardar_base(conn, D2, 80000, None, nota="La propietaria dejó 30.000 más")
    cerrar(conn, D2, 80000)
    pago_credito(conn, D1, 5000)                           # el día 1 cambia después
    assert caja.resumen_dia(conn, D2)["base_tras_cierre"] is None
    reabrir(conn, D2)
    r = caja.resumen_dia(conn, D2)
    assert (r["base_guardada"], r["base_inicial"], r["base_sugerida"], r["base_distinta"]) == (80000, 80000, 55000, True)
    # la propuesta confirmada: el día 3 abre con los 80.000 que quedaron el día 2, y después el día 2 se recuenta
    cerrar(conn, D2, 80000)
    with db.transaccion(conn):
        caja.guardar_base(conn, D3, 80000, None)           # Enter sobre la propuesta
    r = caja.resumen_dia(conn, D3)
    assert (r["base_guardada"], r["base_inicial"], r["cierre"]["base_inicial"]) == (None, 80000, 80000)
    reabrir(conn, D2)
    cerrar(conn, D2, 90000, entrega=0)                     # recontó: quedan 90.000
    r = caja.resumen_dia(conn, D3)
    assert (r["base_guardada"], r["base_inicial"], r["base_distinta"]) == (None, 90000, False)
    # sin un cierre anterior no hay propuesta que seguir: la base escrita se respeta
    with db.transaccion(conn):
        caja.guardar_base(conn, "2026-02-27", 30000, None)
    assert caja.resumen_dia(conn, "2026-02-27")["base_guardada"] == 30000


def test_la_api_y_la_hoja_lo_dicen(admin, venta, cuentas):
    """Por la API (la pantalla lee ultimo_cierre.cambio y base_tras_cierre) y en la hoja impresa."""
    dia1, dia2 = "2026-03-09", "2026-03-10"
    assert venta(admin, guia="Q1", valor=54000, fecha=dia1).status_code == 200
    assert admin.post(f"/api/caja/{dia1}/cerrar", json={"conteo": {"otros": 54000}, "entrega": 4000}).status_code == 200
    assert venta(admin, guia="Q2", valor=15000, fecha=dia2).status_code == 200
    assert admin.post(f"/api/caja/{dia2}/cerrar", json={"conteo": {"otros": 85000}, "entrega": 0}).status_code == 200
    assert venta(admin, guia="Q3", valor=20000, fecha=dia1).status_code == 200      # el día 1, después de cerrarlo
    r = admin.get(f"/api/caja/{dia2}").json()
    assert r["base_tras_cierre"]["base_ahora"] == 70000
    assert admin.get("/api/caja/2026-03-11").json()["ultimo_cierre"]["cambio"] == 0
    hoja = admin.get(f"/imprimir/caja/{dia2}").text
    assert "La base de este día cambió después del cierre" in hoja
    assert "con la base de ahora" in _texto(hoja[hoja.index('class="doc-franja'):hoja.index("</dl>")])


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cifras-01: la hoja de un día que cambió después del cierre cuadra
# ---------------------------------------------------------------------------------------------------------------------
def test_la_hoja_del_dia_cambiado_cuadra(admin, venta):
    """La hoja decía «= Debe haber en caja $ 74.000 · Efectivo contado $ 54.000 · Diferencia $ 0 · cuadrada»: tres
    cifras que no cuadran entre sí. Ahora muestra el cuadre del cierre y, aparte, lo registrado después."""
    dia = "2026-03-10"
    assert venta(admin, guia="H1", valor=54000, fecha=dia).status_code == 200
    assert admin.post(f"/api/caja/{dia}/cerrar", json={"conteo": {"otros": 54000}, "entrega": 4000}).status_code == 200
    assert venta(admin, guia="H2", valor=20000, fecha=dia).status_code == 200         # después del cierre
    h = admin.get(f"/imprimir/caja/{dia}").text
    cuadre = _texto(_seccion(h, "Cuadre de efectivo"))
    assert ("= Debe haber en caja · con lo registrado después del cierre $ 74.000 − Registrado después del cierre "
            "$ 20.000 = Debía haber al cerrar $ 54.000 Efectivo contado $ 54.000 Diferencia al cerrar $ 0 · cuadrada") in cuadre
    franja = _texto(h[h.index('class="doc-franja'):h.index("</dl>")])
    assert "Diferencia al cerrar $ 0 cuadrada · el día cambió" in franja
    # sin cambios, la hoja sigue como siempre
    assert admin.post(f"/api/caja/{dia}/reabrir", json={"motivo": "Cerrar con los cambios"}).status_code == 200
    assert admin.post(f"/api/caja/{dia}/cerrar", json={"conteo": {"otros": 74000}, "entrega": 4000}).status_code == 200
    h = admin.get(f"/imprimir/caja/{dia}").text
    cuadre = _texto(_seccion(h, "Cuadre de efectivo"))
    assert "= Debe haber en caja $ 74.000 Efectivo contado $ 74.000 Diferencia $ 0 · cuadrada" in cuadre
    assert "después del cierre" not in cuadre


def test_la_pantalla_del_dia_cambiado_dice_lo_registrado_despues():
    html = PLANTILLA.read_text(encoding="utf-8")
    assert 'x-pesos="registradoTrasCierre()"' in html and "Registrado después del cierre" in html
    assert 'x-text="rotuloDiferenciaCierre()"' in html
    js = _js()
    assert "c.esperado_ahora - c.esperado_al_cerrar" in _metodo(js, "registradoTrasCierre")
    assert "' al cerrar'" in _metodo(js, "rotuloDiferenciaCierre")
    estado = _metodo(js, "estadoDia")
    assert "r.cambios_tras_cierre || r.base_tras_cierre" in estado
    banda = _metodo(js, "armarBanda")
    assert "r.base_tras_cierre" in banda and "La base de este día cambió después del cierre" in banda


def test_la_nota_de_la_base_dice_lo_registrado_despues_del_cierre():
    nota = _metodo(_js(), "notaBase")
    assert "u.cambio" in nota and "después de cerrarla" in nota


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-01: la base al abrir la caja
# ---------------------------------------------------------------------------------------------------------------------
def test_la_base_se_selecciona_al_entrar_y_cabe_entera():
    html = PLANTILLA.read_text(encoding="utf-8")
    campo = re.search(r'<input class="entrada entrada-s" id="caja-base".*?>', html, re.S).group(0)
    assert '@focus="$event.target.select()"' in campo
    css = CSS.read_text(encoding="utf-8")
    # la última regla es la que vale (la sección 25 del diseño se copia tal cual, con 116 px)
    anchos = re.findall(r"\.cuadre \.campo-dinero \{[^}]*width: (\d+)px", css)
    assert int(anchos[-1]) >= 136          # «$ 4.850.050.000» entera (antes 116 px: se cortaba)


def test_una_base_desproporcionada_pide_confirmacion_con_nota():
    js = _js()
    muy_alta = _metodo(js, "baseMuyAlta")
    assert "10 * referencia" in muy_alta and "gasto_desde" in muy_alta
    guardar = _metodo(js, "guardarBase")
    assert "const grande = this.baseMuyAlta(valor);" in guardar
    assert "pesosEnPalabras(valor)" in guardar and "Revise que no tenga ceros de más." in guardar
    assert "obligatorio: true" in guardar and "'Corregir la base'" in guardar
    assert "function pesosEnPalabras(v) {" in js


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-02: la caja no queda en negativo sin preguntar
# ---------------------------------------------------------------------------------------------------------------------
def test_gasto_o_entrega_mayor_que_la_caja_pregunta():
    js = _js()
    negativa = _metodo(js, "dejaCajaNegativa")
    assert "r.cuadre.debe_haber" in negativa
    for metodo, campo in (("registrarGasto", "g-cuenta"), ("registrarEntrega", "t-de")):
        cuerpo = _metodo(js, metodo)
        assert "this.dejaCajaNegativa(" in cuerpo and "'Cambiar la cuenta'" in cuerpo, metodo
        assert f"document.getElementById('{campo}')" in cuerpo, metodo
    nota = _metodo(js, "notaCierre")
    assert "if (dh < 0)" in nota and "da negativo" in nota
    cierre = _metodo(js, "confirmarCierre")
    assert "if (dh < 0)" in cierre
    html = PLANTILLA.read_text(encoding="utf-8")
    assert "es-negativa" in html


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-03: cerrar de nuevo con el conteo anterior
# ---------------------------------------------------------------------------------------------------------------------
def test_cerrar_de_nuevo_trae_el_conteo_anterior():
    js = _js()
    abrir = _metodo(js, "abrirCierre")
    assert "const anterior = this.cierreAnterior();" in abrir and "this.ci = anterior || this.cierreVacio();" in abrir
    anterior = _metodo(js, "cierreAnterior")
    for pieza in ("r.reapertura", "c.conteo", "c.entrega_cierre", "c.observaciones", "x.origen === 'cierre'"):
        assert pieza in anterior, pieza
    assert "this._ciInicial" in _metodo(js, "cierreConDatos")
    html = PLANTILLA.read_text(encoding="utf-8")
    assert 'x-text="textoCierreAnterior()"' in html


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-05: la lista de ventas de la hoja, en orden
# ---------------------------------------------------------------------------------------------------------------------
def test_la_lista_de_ventas_es_una_sola_tabla_en_orden(admin, venta):
    """La hoja llevaba dos tablas ya partidas por la mitad: en PDF, la hoja 1 tenía las ventas 1-5 y 21-25 y la hoja 2
    del 6 al 20 y del 26 al 39, y un renglón quedaba encima de «Pagos de créditos». Ahora es una sola tabla en orden
    que la hoja reparte en dos columnas (column-count), la izquierda y después la derecha, hoja por hoja (probado en
    PDF con el motor de Edge, 40 ventas: 1-2 | 3-5 y 6-23 | 24-40, nada encima de otra cosa)."""
    dia = "2026-03-10"
    for i in range(1, 16):
        assert venta(admin, guia=f"G{i:02d}", valor=1000 * i, fecha=dia).status_code == 200
    h = admin.get(f"/imprimir/caja/{dia}").text
    lista = h[h.index("Ventas del día <span>"):]
    lista = lista[:lista.index("</table>")]
    assert lista.count("<table") == 1 and 'class="doc-lista-cols"' in lista
    guias = re.findall(r'<td class="g">(G\d\d)</td>', lista)
    assert guias == [f"G{i:02d}" for i in range(1, 16)]
    assert "Total vendido · 15 registros" in _texto(lista)
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.doc-lista-cols \{[^}]*column-count: 2;", css)
    from app.web import caja as caja_web
    import inspect
    assert "columnas" not in inspect.getsource(caja_web.hoja_del_dia)


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-06, -09, -11, -14, -15: lo que se ve
# ---------------------------------------------------------------------------------------------------------------------
def _angosta(css: str) -> str:
    """Las reglas de la pantalla con menos de 1600 px (la de la oficina: 1366 × 697)."""
    angosta = css[css.index("@media (max-width: 1599.98px)"):]
    return angosta[:angosta.index("\n}\n")]


def test_gastos_y_entregas_con_titulos_fijos_y_aviso_de_lo_que_no_se_ve():
    """Con el día cerrado, a 1366 × 697 el bloque de gastos y entregas medía 232 px para 350 de contenido: el título
    «Entregas a la propietaria» quedaba partido y las entregas (también la del cierre) debajo, sin señal. Los títulos
    quedan fijos al desplazar (con la raya de su primer renglón) y «Hay más abajo» sale debajo de la lista mientras
    algo no se ve; un clic lleva al final. Desde la ronda 2 (R2-03) el aviso tiene su propio renglón, fuera de lo que
    se desplaza: encima del pie de la lista tapaba la mitad de la última entrega (test_caja_ronda2)."""
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.salidas-grupo \.margen-cabeza \{[^}]*position: sticky;", css)
    assert ".salidas-grupo .margen-cabeza { box-shadow: 0 -12px 0 var(--hoja), 0 1px 0 var(--filete-fuerte); }" in css
    mas = re.search(r"\n\.salidas-mas \{([^}]*)\}", css).group(1)
    assert "position:" not in mas                                   # en su renglón: no se encima a la lista
    assert ".salidas-mas.es-al-final { visibility: hidden; }" in css   # al llegar al final se va (su lugar queda)
    html = PLANTILLA.read_text(encoding="utf-8")
    salidas = html[html.index('<section class="margen-seccion salidas"'):]
    salidas = salidas[:salidas.index("</section>")]
    boton = salidas[salidas.index('<button class="salidas-mas"'):]
    assert 'tabindex="-1" aria-hidden="true"' in boton[:boton.index(">")] and "Hay más abajo</button>" in boton
    assert "$refs.salidas.scrollTo({ top: $refs.salidas.scrollHeight, behavior: 'smooth' })" in boton
    assert salidas.index('x-ref="salidas"') < salidas.index('<button class="salidas-mas"')   # fuera de lo que se desplaza


def test_el_titulo_detalle_del_libro_queda_fijo():
    """«.libro .c-detalle { position: relative }» (para las acciones de la fila) le ganaba al «position: sticky» del
    encabezado: «Detalle» se iba con las filas. Solo las celdas del cuerpo llevan esa regla."""
    css = CSS.read_text(encoding="utf-8")
    assert ".libro td.c-detalle { position: relative; }" in css
    assert ".libro .c-detalle { position: relative; }" not in css


def test_la_franja_del_pie_no_corta_los_rotulos():
    """A 1366 px se leía «Efectivo (caj…», «Nequi …» dos veces, «Banco Caja S…», «Pagos de cré…». Las columnas se
    acercan (8 px) y un día corriente cabe en un renglón con los rótulos enteros; con más cuentas, solo los rótulos
    largos bajan a un segundo renglón (min-width: auto: los cortos no se encogen), el «· N» pegado a su palabra, y lo
    que no cabe queda detrás del total, que no se corta nunca."""
    angosta = _angosta(CSS.read_text(encoding="utf-8"))
    assert ".caja-pie .franja dt { white-space: normal; overflow: visible; text-overflow: clip; text-wrap: balance; }" in angosta
    assert re.search(r"\.caja-pie \.franja > div \{[^}]*min-width: auto; padding: 0 var\(--e-2\); \}", angosta)
    assert re.search(r"\.caja-pie \.franja > \.franja-final \{[^}]*position: sticky; right: 0; background: var\(--hoja\);", angosta)
    html = PLANTILLA.read_text(encoding="utf-8")
    pie = html[html.index('<div class="caja-pie">'):html.index('<div class="caja-pie-margen">')]
    assert "x-text=\"c.rotulo.replace(' · ', '&nbsp;·&nbsp;')\"" in pie
    assert "'Pagos&nbsp;de créditos&nbsp;·&nbsp;'" in pie and "'A&nbsp;crédito'" in pie
    assert pie.count("'&nbsp;·&nbsp;' +") == 2 and "\u00a0" not in pie      # Vendido y A crédito; sin NBSP invisibles


def test_el_cliente_del_credito_es_ancho():
    """«Cliente del crédito» medía lo que «Valor» (205 px de una fila de 708) y escondía el comienzo del nombre. Solo en
    su renglón (F4) ocupa dos columnas (363 px a 1366, 513 a 1920: «Distribuidora La Esperanza del Sur S.A.S.» entera);
    con «Más datos» vuelve a la suya, junto a destino, destinatario y detalle, en un renglón."""
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.registro-mas \.campo-cliente \{[^}]*grid-column: span 2;", css)
    assert re.search(r"\.registro-mas\.con-datos \.campo-cliente \{[^}]*grid-column: auto;", css)
    html = PLANTILLA.read_text(encoding="utf-8")
    assert '<div class="campo campo-cliente" x-show="v.es_credito || masDatos">' in html
    assert re.search(r'<div class="registro-mas" id="caja-mas"[^>]*:class="masDatos \? \'con-datos\' : \'\'"', html)


def test_el_concepto_de_gastos_y_entregas_no_se_corta():
    """A 1366 px al concepto le quedaban 127 px entre la cuenta y el valor: «Bolsas para empa…», «Pago de arri…». Con
    menos de 1600 px la cuenta va debajo, en letra pequeña, y el concepto se lleva el ancho de la columna (hasta dos
    renglones); con más, la cuenta sigue en su columna y el concepto también baja a un segundo renglón."""
    css = CSS.read_text(encoding="utf-8")
    dos = re.search(r"\.salida > span:first-child \{[^}]*white-space: normal;[^}]*-webkit-line-clamp: 2;", css)
    assert dos                             # después de la regla de la sección 25 (un renglón con «…»), que queda tal cual
    assert dos.start() > css.index(".salida > span:first-child { white-space: nowrap;")
    angosta = _angosta(css)
    assert ".salida:not(.salida-total) { grid-template-columns: minmax(0, 1fr) auto;" in angosta
    assert ".salida:not(.salida-total) > .cta { grid-column: 1; grid-row: 2;" in angosta
    assert ".salida:not(.salida-total) > span:last-child { grid-column: 2; grid-row: 1 / span 2; }" in angosta
    # en la hoja impresa, «Pagado con» también baja de renglón, como el concepto («Banco Caja / Social», no «Banco Caja …»)
    assert ".doc-salidas td:nth-child(3) { overflow: hidden; white-space: normal; overflow-wrap: break-word; }" in css


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-10: la deuda del cliente, con la clave del servidor
# ---------------------------------------------------------------------------------------------------------------------
def test_la_deuda_se_busca_con_la_clave_del_servidor():
    js = _js()
    titulos = re.search(r"const TITULOS = new Set\(\[([^\]]*)\]\);", js)
    assert titulos, "caja.js no tiene los títulos de util.normalizar_nombre"
    assert set(re.findall(r"'([A-Z]+)'", titulos.group(1))) == _TITULOS
    assert "const claveNombre = t =>" in js
    deuda = _metodo(js, "revisarDeuda")
    assert "claveNombre(this.v.cliente)" in deuda and "claveNombre(x.nombre) === q" in deuda


# ---------------------------------------------------------------------------------------------------------------------
# QA1-cajero-12 y -13: la línea de la guía
# ---------------------------------------------------------------------------------------------------------------------
def test_el_credito_sin_pagar_no_es_un_error_y_enter_lo_paga():
    """La guía de un crédito de otro día sin pagar sigue siendo una guía ya registrada (no se vende otra vez, la pistola
    la deja al leer la siguiente), pero no suena ni se pinta como error y Enter registra el pago."""
    js = _js()
    por_cobrar = _metodo(js, "porCobrar")
    assert "this.estadoGuia === 'repetida'" in por_cobrar and "p.es_credito" in por_cobrar
    repetida = _metodo(js, "lineaRepetida")
    assert "clase: cobrar ? 'es-pago' : 'es-error'" in repetida
    lista = js[js.index("async guiaLista("):js.index("async registrarVenta(")]
    assert "if (!silenciosa && !this.porCobrar()) Sonido.error();" in lista
    enter = _metodo(js, "enterGuia")
    assert "if (this.porCobrar()) { this.cobrarPendiente(); return; }" in enter
    assert "this.cobrarPendiente()" in _metodo(js, "enterValor")
    html = PLANTILLA.read_text(encoding="utf-8")
    assert '@keydown.enter.prevent="enterValor()"' in html
    assert ":aria-invalid=\"estadoGuia === 'repetida' && otraVez !== v.guia.trim() && !porCobrar() ? 'true' : null\"" in html
    css = CSS.read_text(encoding="utf-8")
    assert ".registro-estado.es-pago .ico {" in css


def test_la_guia_nueva_no_habla_del_reporte_si_no_se_comparo():
    js = _js()
    nueva = _metodo(js, "lineaNueva")
    assert "estado !== 'sin_comparar'" in nueva and "nueva: true" in nueva
    assert "Presione Enter para registrarla." in nueva
    assert "if (this.estadoGuia === 'nueva' && this.linea.nueva) this.ponerLinea(this.lineaNueva(" in js


# ---------------------------------------------------------------------------------------------------------------------
# Defectos del manual (17:00): el crédito con abonos y anular un pago de créditos en la caja
# ---------------------------------------------------------------------------------------------------------------------
def test_el_credito_con_abonos_dice_lo_que_debe(admin, venta, cuentas):
    """La línea de una guía a crédito con abonos decía «Crédito sin pagar del …: <cliente>, $ 22.000.» y el pago se
    registraba por el saldo ($ 5.800). Ahora /api/guias trae lo abonado de cada registro y la línea dice «Crédito del
    …: <cliente> debe $ 5.800 de $ 22.000.» (corta: a 1366 px cabe junto a «Registrar el pago» y «Ver»)"""
    r = venta(admin, guia="900012426328", valor=22000, fecha="2026-03-01", es_credito=True,
              tercero_nombre="Julián Montenegro", cuenta_id=None)
    assert r.status_code == 200, r.text
    c = r.json()
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [c["id"]], "fecha": "2026-03-05", "valor": 16200,
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    movs = admin.get("/api/guias/900012426328").json()["movimientos"]
    assert [m["abonado"] for m in movs if m["id"] == c["id"]] == [16200]
    repetida = _metodo(_js(), "lineaRepetida")
    assert "const abonado = pagada ? 0 : (p.abonado || 0);" in repetida
    assert "['Crédito ' + de + ': ', ...(p.tercero ? [{ b: p.tercero }, ' '] : []), 'debe ',\n" in repetida
    assert "{ p: p.valor - abonado }, ' de ', { p: p.valor }, '.']" in repetida


def test_anular_un_pago_de_creditos_en_la_caja_no_promete_restaurarlo(conn):
    """La pregunta de Anular decía «… y se puede restaurar.» también para un pago de créditos, que no se restaura (el
    aviso después no traía «Restaurar»). Ahora la lista del día trae paga_creditos y la pregunta lo dice con las
    palabras de Cartera; el aviso no ofrece «Restaurar» a un pago que hizo volver a deber a sus guías."""
    from app.services import cartera
    credito = mov(conn, D1, 22000, credito=True, cliente="Julián Montenegro", guia="900012426328")
    with db.transaccion(conn):
        pago = cartera.cobrar(conn, [credito], D2, _cu(conn)["efectivo"], valor=16200)
    contado = mov(conn, D2, 5000)
    dia = {m["id"]: m for m in caja.movimientos_dia(conn, D2)}
    assert (dia[pago]["paga_creditos"], dia[contado]["paga_creditos"]) == (1, 0)
    anular = _metodo(_js(), "anular")
    assert "mensaje: m.paga_creditos\n" in anular
    assert ("'Las guías vuelven a deber lo que este pago les dio y el dinero sale de ' + deDonde + '. Si fue un error, "
            "se registra de nuevo desde Cartera.'") in anular
    assert "const restaurable = !r.creditos_soltados && r.origen !== 'cobro';" in anular


def test_anular_un_pago_de_creditos_dice_de_que_cuenta_sale_el_dinero(conn):
    """La pregunta de Anular un pago de créditos decía «el dinero sale de la caja» también cuando el pago entró a Nequi
    o al banco. Ahora dice la cuenta donde entró («la caja» si fue en efectivo), en la caja del día y en Cartera."""
    from app.services import cartera
    credito = mov(conn, D1, 22000, credito=True, cliente="Julián Montenegro", guia="900012426328")
    cuentas = _cu(conn)
    nequi = next(v for k, v in cuentas.items() if k != "efectivo"
                 and conn.execute("SELECT tipo FROM cuentas WHERE id = ?", (v,)).fetchone()[0] != "efectivo")
    with db.transaccion(conn):
        cartera.cobrar(conn, [credito], D2, nequi, valor=10000)
    tercero = conn.execute("SELECT tercero_id FROM movimientos WHERE id = ?", (credito,)).fetchone()[0]
    pagos = cartera.detalle(conn, tercero)["pagos"]
    tipo = conn.execute("SELECT tipo FROM cuentas WHERE id = ?", (nequi,)).fetchone()[0]
    assert [(p["valor"], p["cuenta_tipo"]) for p in pagos] == [(10000, tipo)]
    anular = _metodo(_js(), "anular")
    assert "const deDonde = cta ? (cta.tipo === 'efectivo' ? 'la caja' : cta.nombre) : (m.cuenta || 'la caja');" in anular
    cartera_js = (APP_DIR / "static" / "js" / "cartera.js").read_text(encoding="utf-8")
    assert ("const deDonde = p.cuenta && p.cuenta_tipo && p.cuenta_tipo !== 'efectivo' ? p.cuenta : 'la caja';"
            in cartera_js)
    assert "'Las guías vuelven a deber lo que este pago les dio y el dinero sale de ' + deDonde + '.'," in cartera_js
