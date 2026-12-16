"""Importacion de los libros de Excel de la oficina y de los reportes de la plataforma.

Uso:  from app.importers import runner
      runner.detectar_plantilla(ruta); runner.preview(conn, ruta, opciones)
      runner.commit(conn, ruta, opciones, usuario_id); runner.deshacer(conn, importacion_id)
"""
from .common import ErrorFormato
from .runner import commit, deshacer, detectar_plantilla, preview

__all__ = ["ErrorFormato", "commit", "deshacer", "detectar_plantilla", "preview"]
