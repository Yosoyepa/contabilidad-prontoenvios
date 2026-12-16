"""Funciones de apoyo: texto, dinero, guias y fechas."""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime


class ErrorValidacion(ValueError):
    """Dato invalido; el mensaje se muestra al usuario (la API responde 400).

    Vive aqui para que util pueda usarla sin importar los servicios; `services.movimientos.ErrorValidacion`
    es la misma clase.
    """


def sin_tildes(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _a_bytes_windows(texto: str) -> bytes | None:
    """Revierte la decodificacion cp1252/latin-1 caracter por caracter."""
    salida = bytearray()
    for c in texto:
        try:
            salida += c.encode("cp1252")
        except UnicodeEncodeError:
            if ord(c) < 256:
                salida.append(ord(c))
            else:
                return None
    return bytes(salida)


# Caracteres que cp1252/latin-1 producen para los bytes 0x80-0xBF (continuacion UTF-8)
_CONT = ("\u0080-¿€‚ƒ„…†‡ˆ‰Š‹ŒŽ"
         "‘’“”•–—˜™š›œžŸ")
_SECUENCIA = re.compile(f"[ÃÂ][{_CONT}]|â[{_CONT}][{_CONT}]")


def _reparar_secuencia(m: re.Match) -> str:
    crudo = _a_bytes_windows(m.group(0))
    if crudo is None:
        return m.group(0)
    try:
        return crudo.decode("utf-8")
    except UnicodeDecodeError:
        return m.group(0)


def reparar_texto(texto: str | None) -> str | None:
    """Corrige texto danado por codificacion (p. ej. 'MUÃ‘OZ' -> 'MUÑOZ', 'GuÃ­a' -> 'Guía')."""
    if texto is None or not _SECUENCIA.search(texto):
        return texto
    return _SECUENCIA.sub(_reparar_secuencia, texto)


def limpiar_texto(valor) -> str | None:
    """Texto limpio (espacios colapsados, codificacion reparada) o None si esta vacio."""
    if valor is None:
        return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = reparar_texto(str(valor))
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto or None


_TITULOS = {"DR", "DRA", "DOCTOR", "DOCTORA", "SR", "SRA", "SENOR", "SENORA", "SENORITA", "DON", "DONA", "DEBE", "LIC"}


def normalizar_nombre(nombre: str | None) -> str | None:
    """Clave para comparar nombres de clientes: mayusculas, sin tildes ni titulos."""
    texto = limpiar_texto(nombre)
    if not texto:
        return None
    texto = sin_tildes(texto).upper()
    texto = re.sub(r"[^A-Z0-9 ]+", " ", texto)
    partes = [p for p in texto.split() if p not in _TITULOS]
    return " ".join(partes) or None


def texto_busqueda(texto: str | None) -> str:
    """Texto en minusculas y sin tildes para buscar palabras clave."""
    if not texto:
        return ""
    return re.sub(r"\s+", " ", sin_tildes(texto).lower()).strip()


# Letras con tilde (ya en minuscula) -> sin tilde. Lo demas que no sea ASCII pasa por NFKD.
_SIN_TILDE = str.maketrans("áéíóúüñàèìòùâêîôûäëïöçãõ", "aeiouunaeiouaeiouaeiocao")


def texto_comparable(texto):
    """Texto para comparar sin tildes, eñes ni mayúsculas: «Peña NÚÑEZ» -> «pena nunez» (no cambia espacios ni
    signos). None -> None. Es la funcion SQL sin_tildes(x) que registra db.conectar: compare siempre
    sin_tildes(columna) con texto_comparable(lo buscado) (SER-07). Rapida: el texto ASCII solo pasa a minuscula."""
    if texto is None:
        return None
    if not isinstance(texto, str):
        texto = str(texto)
    t = texto.lower()
    if t.isascii():
        return t
    t = t.translate(_SIN_TILDE)
    if t.isascii():
        return t
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def con_punto(texto: str) -> str:
    """La frase con su punto final, sin repetirlo: una hora («8:18 p. m.»), un nombre («Banco Ejemplo S.A.») o lo que
    escribió alguien ya pueden traerlo (QA1-administradora-15: decía «… p. m..»). Tampoco va después de «…» ni de «?».
    «Cuenta «Ejemplo S.A.»» sí lo lleva: el punto va después de las comillas. Vacío -> vacío."""
    texto = (texto or "").rstrip()
    return texto if not texto or texto.endswith((".", "…", "?", "!")) else texto + "."


def a_pesos(valor) -> int | None:
    """Convierte un valor de celda o texto a pesos enteros. None si no es un numero (tampoco infinito ni NaN)."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        return int(round(valor)) if math.isfinite(valor) else None
    texto = str(valor).strip()
    if not texto:
        return None
    texto = texto.replace("$", "").replace(" ", "").replace(" ", "")
    negativo = texto.startswith("-") or (texto.startswith("(") and texto.endswith(")"))
    texto = texto.strip("-()")
    if not re.fullmatch(r"[\d.,]+", texto):
        return None
    # Formato colombiano: punto de miles, coma decimal
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", texto):
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", texto):
        texto = texto.replace(",", "")
    else:
        texto = texto.replace(",", ".")
    try:
        numero = int(round(float(texto)))
    except (ValueError, OverflowError):   # OverflowError: tantas cifras que el numero da infinito
        return None
    return -numero if negativo else numero


def normalizar_guia(valor) -> str | None:
    """Numero de guia como texto (sin '.0', sin espacios)."""
    if valor is None:
        return None
    if isinstance(valor, float):
        if valor.is_integer():
            valor = int(valor)
        else:
            return None
    texto = str(valor).strip().upper()
    texto = re.sub(r"\s+", "", texto)
    return texto or None


# Signo menos tipografico (U+2212) de los valores negativos: «− $ 19.000» (NOTAS.md del diseno, G25).
MENOS = "−"
_NBSP = " "


def _pesos(valor, espacio: str) -> str:
    if valor is None:
        return ""
    numero = int(round(valor)) if isinstance(valor, float) else int(valor)
    cifras = f"{abs(numero):,}".replace(",", ".")
    texto = f"${espacio}{cifras}"
    return f"{MENOS}{espacio}{texto}" if numero < 0 else texto


def pesos(valor: int | float | None) -> str:
    """Dinero en pantalla (filtro |pesos de Jinja; MISMA salida que pesos() de app.js): «$ 1.234.567» y negativo
    «− $ 19.000», con menos U+2212 y espacios que no se parten (U+00A0). None -> ""."""
    return _pesos(valor, _NBSP)


def formato_pesos(valor: int | float | None) -> str:
    """Dinero en texto corriente (mensajes del importador, registros): como pesos() pero con espacios normales:
    «$ 1.234.567», «− $ 19.000». None -> ""."""
    return _pesos(valor, " ")


# ---------------------------------------------------------------------------------------------------------------------
# Valor en letras (recibos y comprobantes)
# ---------------------------------------------------------------------------------------------------------------------
_HASTA_29 = ["", "UN", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE",
             "TRECE", "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIÚN",
             "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO",
             "VEINTINUEVE"]
_DECENAS = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
_CENTENAS = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS",
             "OCHOCIENTOS", "NOVECIENTOS"]


def _menos_de_mil(n: int) -> str:
    """1..999 en letras, con «UN» (antes de un sustantivo: «veintiún pesos», «ciento un mil»)."""
    if n == 100:
        return "CIEN"
    centenas, resto = divmod(n, 100)
    partes = [_CENTENAS[centenas]] if centenas else []
    if resto:
        if resto < 30:
            partes.append(_HASTA_29[resto])
        else:
            decenas, unidades = divmod(resto, 10)
            partes.append(_DECENAS[decenas] + (f" Y {_HASTA_29[unidades]}" if unidades else ""))
    return " ".join(partes)


def _menos_de_un_millon(n: int) -> str:
    miles, unidades = divmod(n, 1000)
    partes = []
    if miles:
        partes.append("MIL" if miles == 1 else f"{_menos_de_mil(miles)} MIL")
    if unidades:
        partes.append(_menos_de_mil(unidades))
    return " ".join(partes)


def valor_en_letras(valor) -> str:
    """Valor en pesos escrito en letras, como en un recibo: 186000 -> «CIENTO OCHENTA Y SEIS MIL PESOS M/CTE»;
    1000000 -> «UN MILLÓN DE PESOS M/CTE»; 1 -> «UN PESO M/CTE»; negativo con «MENOS». None -> "".
    Hasta 999.999 billones (ValueError si es mayor)."""
    if valor is None:
        return ""
    n = int(round(valor)) if isinstance(valor, float) else int(valor)
    if n < 0:
        return "MENOS " + valor_en_letras(-n)
    if n >= 10**18:
        raise ValueError("Valor demasiado grande para escribirlo en letras.")
    if n == 0:
        return "CERO PESOS M/CTE"
    billones, resto = divmod(n, 10**12)
    millones, unidades = divmod(resto, 10**6)
    partes = []
    if billones:
        partes.append("UN BILLÓN" if billones == 1 else f"{_menos_de_un_millon(billones)} BILLONES")
    if millones:
        partes.append("UN MILLÓN" if millones == 1 else f"{_menos_de_un_millon(millones)} MILLONES")
    if unidades:
        partes.append(_menos_de_un_millon(unidades))
    elif billones or millones:
        partes.append("DE")             # «un millón de pesos», pero «un millón cien mil pesos»
    partes.append("PESO" if n == 1 else "PESOS")
    return " ".join(partes) + " M/CTE"


def hoy_local() -> str:
    """Fecha de hoy segun el reloj de este PC, como 'AAAA-MM-DD'."""
    return date.today().isoformat()


def ahora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


ANIO_MINIMO = 2000
ANIO_MAXIMO = 2099
# AAAA-MM-DD exacto; detras se tolera una hora ('T' o espacio, HH:MM, :SS y fraccion opcionales), que se descarta
_FECHA_ISO = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.[0-9]{1,6})?)?)?")


def _muestra(texto: str, largo: int = 30) -> str:
    return texto if len(texto) <= largo else texto[:largo] + "…"


def normalizar_fecha(valor, campo: str = "fecha", *, mostrar_valor: bool = True) -> str:
    """Fecha como 'AAAA-MM-DD' o ErrorValidacion con un mensaje para la persona.

    Acepta exactamente 'AAAA-MM-DD' (con espacios alrededor) y tolera una hora detras, que se descarta
    ('2026-03-10T10:00', '2026-03-10 10:00:00'); tambien objetos date o datetime. Rechaza cualquier otra forma
    ('2026-3-10', '10/03/2026', '20260310'), los dias que no existen ('2026-02-30') y los anios fuera de
    ANIO_MINIMO..ANIO_MAXIMO ('0025-03-10', un anio escrito con dos cifras en el calendario).

    `campo` es el nombre de la fecha en el mensaje, en femenino y minuscula: "fecha", "fecha de pago"...
    `mostrar_valor`: con False el mensaje no repite lo que llego («La fecha de inicio de uso no es válida: ese día no
    existe en el calendario.»), para los campos de un formulario, donde la persona ve lo que escribio (PE-26).
    Use esta funcion ANTES de comparar la fecha con otra cosa (dia cerrado, mes cerrado): lo que se revisa debe ser
    lo mismo que se guarda.
    """
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        texto = valor.isoformat()
        anio, mes, dia = valor.year, valor.month, valor.day
    else:
        texto = "" if valor is None else str(valor).strip()
        if not texto:
            raise ErrorValidacion(f"Escriba la {campo}.")
        m = _FECHA_ISO.fullmatch(texto)
        hora_mala = bool(m and m.group(4) is not None and (
            int(m.group(4)) > 23 or int(m.group(5)) > 59 or (m.group(6) is not None and int(m.group(6)) > 59)))
        if not m or hora_mala:
            raise ErrorValidacion(f"{_la_fecha(campo, texto, mostrar_valor)} no es válida. Use el formato del "
                                  "calendario.")
        anio, mes, dia = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not ANIO_MINIMO <= anio <= ANIO_MAXIMO:
        raise ErrorValidacion(f"{_la_fecha(campo, texto, mostrar_valor)} no es válida: revise el año "
                              f"(debe estar entre {ANIO_MINIMO} y {ANIO_MAXIMO}).")
    try:
        return date(anio, mes, dia).isoformat()
    except ValueError:
        raise ErrorValidacion(f"{_la_fecha(campo, texto, mostrar_valor)} no es válida: ese día no existe en el "
                              "calendario.") from None


def _la_fecha(campo: str, texto: str, mostrar_valor: bool) -> str:
    """Comienzo del mensaje de normalizar_fecha: «La fecha "10/03/2026"» o, sin el valor, «La fecha de pago»."""
    return f'La {campo} "{_muestra(texto)}"' if mostrar_valor else f"La {campo}"


def parse_fecha(texto: str | None) -> date | None:
    if not texto:
        return None
    try:
        return date.fromisoformat(str(texto)[:10])
    except ValueError:
        return None


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
NBSP = " "


def _a_fecha(valor) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return parse_fecha(valor) if valor else None


def fecha_larga(d: date | str | None) -> str:
    """«martes 26 de agosto de 2025» (en minuscula; en un titulo use |capitalize). Acepta date, datetime o
    'AAAA-MM-DD' (con hora o sin ella). Vacio o invalido -> ""."""
    d = _a_fecha(d)
    if not d:
        return ""
    return f"{DIAS_SEMANA[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def fecha_corta(valor) -> str:
    """Fecha de las tablas: «26/08/2025». None o "" -> ""; un texto que no es fecha se devuelve tal cual."""
    if valor is None or valor == "":
        return ""
    d = _a_fecha(valor)
    if not d:
        return str(valor)
    return f"{d.day:02d}/{d.month:02d}/{d.year:04d}"


def marca_tiempo(valor) -> str:
    """Momento de un registro: «6 dic 2026, 2:04 p. m.» (con espacios que no se parten, U+00A0, antes de «p.» y
    entre «p.» y «m.»). Solo fecha -> «6 dic 2026». Acepta datetime, date o 'AAAA-MM-DD[ HH:MM[:SS]]'. None o "" -> "";
    un texto que no es fecha se devuelve tal cual."""
    if valor is None or valor == "":
        return ""
    if isinstance(valor, datetime):
        momento = valor
    elif isinstance(valor, date):
        return f"{valor.day} {MESES_CORTOS[valor.month - 1]} {valor.year}"
    else:
        texto = str(valor).strip()
        m = _FECHA_ISO.fullmatch(texto)
        try:
            if not m:
                return texto
            if m.group(4) is None:
                d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                return f"{d.day} {MESES_CORTOS[d.month - 1]} {d.year}"
            momento = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)))
        except ValueError:
            return texto
    hora = momento.hour % 12 or 12
    sufijo = f"a.{NBSP}m." if momento.hour < 12 else f"p.{NBSP}m."
    return (f"{momento.day} {MESES_CORTOS[momento.month - 1]} {momento.year}, "
            f"{hora}:{momento.minute:02d}{NBSP}{sufijo}")
