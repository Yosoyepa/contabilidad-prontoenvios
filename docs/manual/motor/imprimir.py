"""Revisión del PDF impreso, sus datos (título, autor) y paso de PDF a imágenes (una por página) para revisarlo a ojo.

revisar_pdf(): sin librerías externas. Lee el PDF (y sus flujos comprimidos) y cuenta páginas, enlaces internos,
marcadores, el título del documento y las fuentes incrustadas.
leer_marcadores() y revisar_marcadores(): el árbol de marcadores del PDF, comparado con los títulos del HTML (Edge arma
cada marcador con el texto que se pinta en un título: un título que no se pinta no da marcador). corregir_marcadores():
en un título de dos renglones Edge pierde el espacio del corte; se le pone el título exacto.
poner_metadatos(): Edge deja como autor nada y como creador su propio nombre de navegador; se agrega al final del PDF
una actualización (como hace cualquier editor de PDF) con el título, el autor, el asunto y el creador del manual.
a_png(): usa el lector de PDF de Windows (Windows.Data.Pdf) desde PowerShell 5.1 (motor/pdf_a_png.ps1).
"""
from __future__ import annotations

import re
import subprocess
import zlib
from pathlib import Path

from .rutas import MOTOR, ErrorDelManual


def _flujos(datos: bytes) -> list[bytes]:
    """Los flujos comprimidos del PDF que no son imágenes ni letras (ahí pueden estar los diccionarios)."""
    salida = []
    for m in re.finditer(rb"(?<!end)stream\r?\n", datos):
        inicio = m.end()
        fin = datos.find(b"endstream", inicio)
        if fin < 0:
            continue
        dic = datos[max(0, m.start() - 600):m.start()]
        dic = dic[dic.rfind(b"obj"):]
        if b"/FlateDecode" not in dic or b"/Image" in dic or b"/Length1" in dic:
            continue
        try:
            salida.append(zlib.decompressobj().decompress(datos[inicio:fin]))
        except zlib.error:
            pass
    return salida


def _texto_pdf(valor: bytes) -> str:
    """Una cadena de PDF: (texto) o <FEFF...> en UTF-16."""
    valor = valor.strip()
    if valor.startswith(b"<"):
        crudo = bytes.fromhex(valor[1:-1].decode("ascii"))
        return crudo[2:].decode("utf-16-be") if crudo.startswith(b"\xfe\xff") else crudo.decode("latin-1")
    texto = re.sub(rb"\\([()\\])", rb"\1", valor[1:-1])           # \( \) \\ de las cadenas literales
    if texto.startswith(b"\xfe\xff"):
        return texto[2:].decode("utf-16-be", errors="replace")
    return texto.decode("latin-1")


_TITULO = rb"/Title\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f]*>)"


def _objetos(pdf: bytes) -> dict[int, bytes]:
    objetos: dict[int, bytes] = {}
    for m in re.finditer(rb"(?:^|\n)(\d+)\s+0\s+obj\s*(.*?)endobj", pdf, re.S):
        objetos[int(m.group(1))] = m.group(2)            # si un objeto se actualizó al final, vale el último
    return objetos


def _arbol(objetos: dict[int, bytes]) -> list[tuple[int, str, int]]:
    """[(nivel, título, número del objeto)] de los marcadores, en orden."""
    def ref(cuerpo: bytes, clave: bytes) -> int | None:
        r = re.search(rb"/" + clave + rb"\s+(\d+)\s+0\s+R", cuerpo)
        return int(r.group(1)) if r else None

    raiz = next((ref(c, b"Outlines") for c in objetos.values() if re.search(rb"/Type\s*/Catalog\b", c)), None)
    salida: list[tuple[int, str, int]] = []
    vistos: set[int] = set()

    def recorrer(padre: int, nivel: int) -> None:
        hijo = ref(objetos.get(padre, b""), b"First")
        while hijo is not None and hijo not in vistos:
            vistos.add(hijo)
            cuerpo = objetos.get(hijo, b"")
            t = re.search(_TITULO, cuerpo)
            salida.append((nivel, " ".join(_texto_pdf(t.group(1)).split()) if t else "", hijo))
            recorrer(hijo, nivel + 1)
            hijo = ref(cuerpo, b"Next")

    if raiz is not None:
        recorrer(raiz, 1)
    return salida


def leer_marcadores(ruta: Path) -> list[tuple[int, str]]:
    """Los marcadores del PDF en orden, con su nivel (1 = los de arriba): [(1, «Parte 1. El día a día»), (2, …)]."""
    return [(nivel, texto) for nivel, texto, _ in _arbol(_objetos(Path(ruta).read_bytes()))]


def _esperados(encabezados: list) -> list[tuple[int, str]]:
    """Los marcadores que deben salir de los encabezados del HTML ([nivel h, texto], en orden). Un h3 que sigue a un
    h1 queda en el segundo nivel, como lo arma el PDF."""
    esperados: list[tuple[int, str]] = []
    abiertos: list[int] = []
    for h, texto in encabezados:
        while abiertos and abiertos[-1] >= h:
            abiertos.pop()
        abiertos.append(h)
        esperados.append((len(abiertos), " ".join(str(texto).split())))
    return esperados


def corregir_marcadores(ruta: Path, encabezados: list) -> int:
    """Edge arma el marcador de un título de dos renglones sin el espacio del corte («Pagos recibidosy créditos»).
    Donde el marcador es el título salvo por los espacios, le pone el título exacto, con una actualización al final del
    PDF (como poner_metadatos). Devuelve cuántos corrigió."""
    ruta = Path(ruta)
    pdf = ruta.read_bytes()
    objetos = _objetos(pdf)
    nuevos: dict[int, bytes] = {}
    for (nivel, texto, numero), (nivel_e, texto_e) in zip(_arbol(objetos), _esperados(encabezados)):
        if texto != texto_e and nivel == nivel_e and texto.replace(" ", "") == texto_e.replace(" ", ""):
            cuerpo = objetos[numero]
            t = re.search(_TITULO, cuerpo)
            nuevos[numero] = cuerpo[:t.start(1)] + _cadena_pdf(texto_e) + cuerpo[t.end(1):]
    if nuevos:
        _agregar_objetos(ruta, pdf, nuevos)
    return len(nuevos)


def revisar_marcadores(encabezados: list, marcadores: list[tuple[int, str]]) -> str | None:
    """Compara los marcadores del PDF con los encabezados del HTML ([nivel h, texto], en orden). Devuelve todo lo que
    no coincide (hasta 12 diferencias), o None si todo está bien."""
    esperados = _esperados(encabezados)
    if esperados == marcadores:
        return None
    difieren = [f"el {i + 1} debía ser «{e[1]}» (nivel {e[0]}) y salió «{m[1]}» (nivel {m[0]})"
                for i, (e, m) in enumerate(zip(esperados, marcadores)) if e != m]
    partes = []
    if difieren:
        partes.append("los marcadores del PDF no siguen los títulos: " + "; ".join(difieren[:12])
                      + (f"; y {len(difieren) - 12} más" if len(difieren) > 12 else ""))
    if len(marcadores) < len(esperados):
        partes.append(f"al PDF le faltan marcadores: tiene {len(marcadores)} y los títulos son {len(esperados)} "
                      f"(falta desde «{esperados[len(marcadores)][1]}»)")
    elif len(marcadores) > len(esperados):
        partes.append(f"el PDF tiene {len(marcadores)} marcadores y los títulos son {len(esperados)}")
    return "; ".join(partes)


def revisar_pdf(ruta: Path, titulo: str, paginas_esperadas: int, con_indice: bool = True) -> dict:
    """con_indice: el PDF trae la página de contenido, así que debe tener enlaces internos. Con --capitulo no la trae,
    y un capítulo sin referencias a otras secciones no tiene ninguno: eso no es una falla."""
    datos = Path(ruta).read_bytes()
    todo = datos + b"\n".join(_flujos(datos))
    paginas = len(re.findall(rb"/Type\s*/Page(?![s\w])", todo))
    fuentes = sorted({f.decode("latin-1") for f in re.findall(rb"/FontName\s*/([A-Za-z0-9+\-_,]+)", todo)})
    incrustadas = len(re.findall(rb"/FontFile2|/FontFile3|/FontFile\b", todo))
    enlaces = len(re.findall(rb"/Subtype\s*/Link", todo))
    internos = len(re.findall(rb"/Subtype\s*/Link[^>]*?/Dest\b", todo)) + len(re.findall(rb"/S\s*/GoTo\b", todo))
    marcadores = len(re.findall(rb"/Outlines\b", todo))
    m = re.search(rb"/Title\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f]+>)", todo)
    titulo_pdf = _texto_pdf(m.group(1)) if m else ""
    m = re.search(rb"/Outlines\s+(\d+)\s+0\s+R", todo)
    n_marcadores = 0
    if m:
        obj = re.search(rb"\n" + m.group(1) + rb"\s+0\s+obj\s*<<(.*?)>>", todo, re.S)
        if obj:
            c = re.search(rb"/Count\s+(-?\d+)", obj.group(1))
            n_marcadores = abs(int(c.group(1))) if c else 0
    informe = {
        "bytes": len(datos), "paginas": paginas, "fuentes": fuentes, "fuentes_incrustadas": incrustadas,
        "enlaces": enlaces, "enlaces_internos": internos, "marcadores": n_marcadores, "titulo": titulo_pdf,
    }
    problemas = []
    if paginas != paginas_esperadas:
        problemas.append(f"el PDF tiene {paginas} páginas y el compositor armó {paginas_esperadas}")
    if not any("InstrumentSans" in f or "Instrument" in f for f in fuentes) or not incrustadas:
        problemas.append(f"Instrument Sans no quedó incrustada (fuentes: {', '.join(fuentes) or 'ninguna'})")
    if extranas := [f for f in fuentes if "Instrument" not in f]:
        problemas.append(f"hay otras fuentes en el PDF: {', '.join(extranas)}")
    if not internos and con_indice:
        problemas.append("el índice no quedó con enlaces")
    if not marcadores or not n_marcadores:
        problemas.append("el PDF no tiene marcadores")
    if titulo not in titulo_pdf:
        problemas.append(f"el título del documento es «{titulo_pdf}»")
    informe["problemas"] = problemas
    return informe


def _cadena_pdf(texto: str) -> bytes:
    """Una cadena de texto de PDF en UTF-16 (sirve para tildes, «·» y «ñ»)."""
    return b"<FEFF" + texto.encode("utf-16-be").hex().upper().encode("ascii") + b">"


def poner_metadatos(ruta: Path, datos: dict[str, str]) -> None:
    """Reescribe el diccionario /Info del PDF con una actualización incremental: un objeto /Info nuevo, su tabla de
    referencias y un trailer que apunta al anterior (/Prev). El resto del archivo no se toca."""
    ruta = Path(ruta)
    pdf = ruta.read_bytes()
    m_inicio = list(re.finditer(rb"startxref\s+(\d+)\s+%%EOF", pdf))
    m_trailer = list(re.finditer(rb"trailer\s*<<(.*?)>>\s*startxref", pdf, re.S))
    if not m_inicio or not m_trailer:
        raise ErrorDelManual("No se pudieron poner los datos del PDF (título, autor): el PDF no tiene la forma esperada.")
    anterior = int(m_inicio[-1].group(1))
    trailer = m_trailer[-1].group(1)
    tam = re.search(rb"/Size\s+(\d+)", trailer)
    raiz = re.search(rb"/Root\s+(\d+\s+\d+\s+R)", trailer)
    info = re.search(rb"/Info\s+(\d+)\s+(\d+)\s+R", trailer)
    if not tam or not raiz:
        raise ErrorDelManual("No se pudieron poner los datos del PDF: falta /Size o /Root en el trailer.")
    numero = int(info.group(1)) if info else int(tam.group(1))
    viejo = {}
    if info:
        obj = re.search(rb"(?:^|\n)" + info.group(1) + rb"\s+" + info.group(2) + rb"\s+obj\s*<<(.*?)>>\s*endobj", pdf,
                        re.S)
        if obj:
            for clave in (b"Producer", b"CreationDate", b"ModDate"):
                v = re.search(rb"/" + clave + rb"\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f]*>)", obj.group(1))
                if v:
                    viejo[clave] = v.group(1)
    cuerpo = b"".join(b"/" + k.encode("ascii") + b" " + _cadena_pdf(v) + b"\n" for k, v in datos.items() if v)
    cuerpo += b"".join(b"/" + k + b" " + v + b"\n" for k, v in viejo.items())
    base = pdf if pdf.endswith(b"\n") else pdf + b"\n"
    desde = len(base)
    objeto = f"{numero} 0 obj\n".encode("ascii") + b"<<" + cuerpo + b">>\nendobj\n"
    xref_en = desde + len(objeto)
    tabla = f"xref\n{numero} 1\n{desde:010d} 00000 n \n".encode("ascii")
    tamano = max(int(tam.group(1)), numero + 1)
    nuevo_trailer = (f"trailer\n<</Size {tamano}\n/Root ".encode("ascii") + raiz.group(1)
                     + f"\n/Info {numero} 0 R\n/Prev {anterior}>>\nstartxref\n{xref_en}\n%%EOF\n".encode("ascii"))
    temporal = ruta.with_name(ruta.name + ".datos")
    temporal.write_bytes(base + objeto + tabla + nuevo_trailer)
    temporal.replace(ruta)


def _agregar_objetos(ruta: Path, pdf: bytes, nuevos: dict[int, bytes]) -> None:
    """Actualización incremental: los objetos nuevos (con su número de siempre), su tabla de referencias y un trailer
    que apunta al anterior (/Prev), con el mismo /Root y el mismo /Info."""
    m_inicio = list(re.finditer(rb"startxref\s+(\d+)\s+%%EOF", pdf))
    m_trailer = list(re.finditer(rb"trailer\s*<<(.*?)>>\s*startxref", pdf, re.S))
    if not m_inicio or not m_trailer:
        raise ErrorDelManual("No se pudieron corregir los marcadores del PDF: el PDF no tiene la forma esperada.")
    trailer = m_trailer[-1].group(1)
    tam = re.search(rb"/Size\s+(\d+)", trailer)
    raiz = re.search(rb"/Root\s+(\d+\s+\d+\s+R)", trailer)
    info = re.search(rb"/Info\s+\d+\s+\d+\s+R", trailer)
    if not tam or not raiz:
        raise ErrorDelManual("No se pudieron corregir los marcadores del PDF: falta /Size o /Root en el trailer.")
    base = pdf if pdf.endswith(b"\n") else pdf + b"\n"
    cuerpo, tabla, pos = b"", b"xref\n", len(base)
    for numero in sorted(nuevos):
        objeto = f"{numero} 0 obj\n".encode("ascii") + nuevos[numero].strip() + b"\nendobj\n"
        tabla += f"{numero} 1\n{pos:010d} 00000 n \n".encode("ascii")
        cuerpo += objeto
        pos += len(objeto)
    tamano = max(int(tam.group(1)), max(nuevos) + 1)
    nuevo_trailer = (f"trailer\n<</Size {tamano}\n/Root ".encode("ascii") + raiz.group(1)
                     + (b"\n" + info.group(0) if info else b"")
                     + f"\n/Prev {int(m_inicio[-1].group(1))}>>\nstartxref\n{pos}\n%%EOF\n".encode("ascii"))
    temporal = ruta.with_name(ruta.name + ".marcadores")
    temporal.write_bytes(base + cuerpo + tabla + nuevo_trailer)
    temporal.replace(ruta)


def leer_metadatos(ruta: Path) -> dict[str, str]:
    """El /Info vigente del PDF (el del último trailer), para revisar."""
    pdf = Path(ruta).read_bytes()
    trailer = list(re.finditer(rb"trailer\s*<<(.*?)>>\s*startxref", pdf, re.S))
    info = re.search(rb"/Info\s+(\d+)\s+(\d+)\s+R", trailer[-1].group(1)) if trailer else None
    if not info:
        return {}
    objs = list(re.finditer(rb"(?:^|\n)" + info.group(1) + rb"\s+" + info.group(2) + rb"\s+obj\s*<<(.*?)>>\s*endobj",
                            pdf, re.S))
    if not objs:
        return {}
    salida = {}
    for m in re.finditer(rb"/(\w+)\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f]*>)", objs[-1].group(1)):
        salida[m.group(1).decode("ascii")] = _texto_pdf(m.group(2))
    return salida


def a_png(pdf: Path, carpeta: Path, ancho: int = 1275) -> list[Path]:
    """Una imagen PNG por página (ancho en px; 1275 = 150 ppp en carta)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    for viejo in carpeta.glob("pagina-*.png"):
        viejo.unlink()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        str(MOTOR / "pdf_a_png.ps1"), "-Pdf", str(Path(pdf).resolve()), "-Carpeta",
                        str(carpeta.resolve()), "-Ancho", str(ancho)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    imagenes = sorted(carpeta.glob("pagina-*.png"))
    m = re.search(r"LISTO (\d+)", r.stdout or "")
    # PowerShell 5.1 a veces se cae al cerrar los objetos de Windows después de escribirlo todo: vale lo que dejó
    if not m or int(m.group(1)) != len(imagenes):
        raise ErrorDelManual("No se pudo pasar el PDF a imágenes: " + ((r.stderr or "") + (r.stdout or "")).strip()[-800:])
    return imagenes
