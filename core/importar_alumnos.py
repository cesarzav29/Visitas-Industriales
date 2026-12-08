"""Compatibilidad con las rutas y pruebas históricas de importación de alumnos."""
from .importacion_masiva import importar, COLUMNAS, EJEMPLOS

def importar_alumnos(archivo):
    return importar("alumnos", archivo)

def plantilla_csv():
    import csv, io
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(COLUMNAS["alumnos"])
    escritor.writerow(EJEMPLOS["alumnos"])
    return "\ufeff" + salida.getvalue()
