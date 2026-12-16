"""Genera el icono del programa a partir del monograma de la marca (sin dependencias externas).

Dibuja una ficha azul noche de esquinas redondeadas con el monograma en negativo, la rasteriza con
Microsoft Edge sin ventana a cada tamano exacto y arma:
  - lanzador/contabilidad.ico            (16 a 256 px, para Contabilidad.exe y el acceso directo)
  - app/static/img/icono-192.png y app/static/favicon.ico   (para la ventana del programa)

Uso: runtime\\python\\python.exe -I lanzador\\hacer_icono.py
"""
from __future__ import annotations

import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PROGRAMA = AQUI.parent
MARCA = PROGRAMA / "app" / "static" / "img" / "marca"
SALIDA_WEB = PROGRAMA / "app" / "static" / "img"
NAVEGADORES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
AZUL_NOCHE = "#032E43"
LIENZO = 600  # la captura siempre es de 600x600 y luego se recorta

# (archivo, ancho y alto del viewBox, margen interno del SVG, proporcion del ancho de la ficha que ocupa el dibujo)
GRANDE = ("eu-monograma-negativo.svg", 306.8, 264.53, 12.0, 0.66)
PEQUENO = ("eu-monograma-pequeno-negativo.svg", 290.8, 258.51, 12.0, 0.76)
TAMANOS_ICO = [16, 20, 24, 32, 40, 48, 64, 128, 256]
TAMANOS_WEB = [192]                  # base.html y _suelta.html: <link rel="icon" ... sizes="192x192">


def html_ficha(n: int) -> str:
    archivo, vb_w, vb_h, margen, proporcion = PEQUENO if n <= 32 else GRANDE
    dibujo_w = vb_w - 2 * margen
    dibujo_h = vb_h - 2 * margen
    escala = n * proporcion / dibujo_w
    izquierda = (n - dibujo_w * escala) / 2 - margen * escala
    arriba = (n - dibujo_h * escala) / 2 - margen * escala
    radio = max(2.0, n * 0.22)
    svg = (MARCA / archivo).as_uri()
    return f"""<!doctype html><meta charset="utf-8">
<style>
html, body {{ margin: 0; background: transparent; }}
#ficha {{ position: absolute; left: 0; top: 0; width: {n}px; height: {n}px; background: {AZUL_NOCHE};
         border-radius: {radio:.2f}px; overflow: hidden; }}
#ficha img {{ position: absolute; left: {izquierda:.3f}px; top: {arriba:.3f}px; width: {vb_w * escala:.3f}px; height: {vb_h * escala:.3f}px; }}
</style>
<div id="ficha"><img src="{svg}" alt=""></div>
"""


def capturar(navegador: str, html: Path, png: Path, perfil: Path) -> None:
    subprocess.run([
        navegador, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
        "--force-device-scale-factor=1", "--default-background-color=00000000", f"--user-data-dir={perfil}",
        f"--window-size={LIENZO},{LIENZO}", "--virtual-time-budget=1500", f"--screenshot={png}", html.as_uri(),
    ], check=False, timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not png.exists():
        raise RuntimeError(f"El navegador no generó {png.name}")


# ------------------------------------------------------------------ PNG minimo (8 bits, RGB o RGBA, sin entrelazado)
def leer_png(ruta: Path) -> tuple[int, int, bytearray]:
    d = ruta.read_bytes()
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("No es un PNG")
    pos, idat, ancho, alto, canales = 8, bytearray(), 0, 0, 4
    while pos < len(d):
        largo, tipo = struct.unpack(">L4s", d[pos:pos + 8])
        cuerpo = d[pos + 8:pos + 8 + largo]
        if tipo == b"IHDR":
            ancho, alto, bits, color, _, _, entrelazado = struct.unpack(">LLBBBBB", cuerpo)
            if bits != 8 or color not in (2, 6) or entrelazado:
                raise ValueError(f"PNG no soportado (bits={bits}, color={color})")
            canales = 4 if color == 6 else 3
        elif tipo == b"IDAT":
            idat += cuerpo
        pos += 12 + largo
    crudo = zlib.decompress(bytes(idat))
    paso = ancho * canales
    filas: list[bytearray] = []
    anterior = bytearray(paso)
    p = 0
    for _ in range(alto):
        filtro = crudo[p]
        fila = bytearray(crudo[p + 1:p + 1 + paso])
        p += 1 + paso
        if filtro == 1:
            for i in range(canales, paso):
                fila[i] = (fila[i] + fila[i - canales]) & 255
        elif filtro == 2:
            for i in range(paso):
                fila[i] = (fila[i] + anterior[i]) & 255
        elif filtro == 3:
            for i in range(paso):
                izq = fila[i - canales] if i >= canales else 0
                fila[i] = (fila[i] + ((izq + anterior[i]) >> 1)) & 255
        elif filtro == 4:
            for i in range(paso):
                a = fila[i - canales] if i >= canales else 0
                b = anterior[i]
                c = anterior[i - canales] if i >= canales else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                fila[i] = (fila[i] + pred) & 255
        filas.append(fila)
        anterior = fila
    rgba = bytearray(ancho * alto * 4)
    for y, fila in enumerate(filas):
        base = y * ancho * 4
        if canales == 4:
            rgba[base:base + ancho * 4] = fila
        else:
            for x in range(ancho):
                rgba[base + 4 * x:base + 4 * x + 3] = fila[3 * x:3 * x + 3]
                rgba[base + 4 * x + 3] = 255
    return ancho, alto, rgba


def recortar(ancho: int, rgba: bytearray, n: int) -> bytearray:
    salida = bytearray(n * n * 4)
    for y in range(n):
        salida[y * n * 4:(y + 1) * n * 4] = rgba[y * ancho * 4:y * ancho * 4 + n * 4]
    return salida


def escribir_png(n: int, rgba: bytearray) -> bytes:
    def trozo(tipo: bytes, cuerpo: bytes) -> bytes:
        return struct.pack(">L", len(cuerpo)) + tipo + cuerpo + struct.pack(">L", zlib.crc32(tipo + cuerpo) & 0xFFFFFFFF)

    crudo = bytearray()
    for y in range(n):
        crudo.append(0)
        crudo += rgba[y * n * 4:(y + 1) * n * 4]
    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">LLBBBBB", n, n, 8, 6, 0, 0, 0))
            + trozo(b"IDAT", zlib.compress(bytes(crudo), 9)) + trozo(b"IEND", b""))


def entrada_bmp(n: int, rgba: bytearray) -> bytes:
    """Imagen de icono clasica: BITMAPINFOHEADER + pixeles BGRA de abajo hacia arriba + mascara AND."""
    cabecera = struct.pack("<LllHHLLllLL", 40, n, 2 * n, 1, 32, 0, 0, 0, 0, 0, 0)
    pixeles = bytearray()
    for y in range(n - 1, -1, -1):
        fila = rgba[y * n * 4:(y + 1) * n * 4]
        for x in range(n):
            r, g, b, a = fila[4 * x:4 * x + 4]
            pixeles += bytes((b, g, r, a))
    ancho_mascara = ((n + 31) // 32) * 4
    mascara = bytearray()
    for y in range(n - 1, -1, -1):
        fila = bytearray(ancho_mascara)
        for x in range(n):
            if rgba[(y * n + x) * 4 + 3] == 0:
                fila[x // 8] |= 0x80 >> (x % 8)
        mascara += fila
    return cabecera + bytes(pixeles) + bytes(mascara)


def armar_ico(imagenes: dict[int, bytearray]) -> bytes:
    tamanos = sorted(imagenes)
    datos = [escribir_png(n, imagenes[n]) if n >= 256 else entrada_bmp(n, imagenes[n]) for n in tamanos]
    salida = struct.pack("<HHH", 0, 1, len(tamanos))
    desplazamiento = 6 + 16 * len(tamanos)
    for n, d in zip(tamanos, datos):
        salida += struct.pack("<BBBBHHLL", n if n < 256 else 0, n if n < 256 else 0, 0, 0, 1, 32, len(d), desplazamiento)
        desplazamiento += len(d)
    return salida + b"".join(datos)


def main() -> int:
    navegador = next((n for n in NAVEGADORES if Path(n).exists()), None)
    if not navegador:
        print("No se encontró Microsoft Edge ni Chrome para dibujar el icono.")
        return 1
    SALIDA_WEB.mkdir(parents=True, exist_ok=True)
    imagenes: dict[int, bytearray] = {}
    with tempfile.TemporaryDirectory(prefix="icono-eu-") as tmp:
        carpeta = Path(tmp)
        for n in sorted(set(TAMANOS_ICO + TAMANOS_WEB)):
            html = carpeta / f"ficha-{n}.html"
            html.write_text(html_ficha(n), encoding="utf-8")
            png = carpeta / f"ficha-{n}.png"
            capturar(navegador, html, png, carpeta / "perfil")
            ancho, _, rgba = leer_png(png)
            imagenes[n] = recortar(ancho, rgba, n)
            print(f"  {n} px listo")
    (AQUI / "contabilidad.ico").write_bytes(armar_ico({n: imagenes[n] for n in TAMANOS_ICO}))
    (PROGRAMA / "app" / "static" / "favicon.ico").write_bytes(armar_ico({n: imagenes[n] for n in (16, 32, 48)}))
    for n in TAMANOS_WEB:
        (SALIDA_WEB / f"icono-{n}.png").write_bytes(escribir_png(n, imagenes[n]))
    print("Icono generado:", AQUI / "contabilidad.ico")
    return 0


if __name__ == "__main__":
    sys.exit(main())
