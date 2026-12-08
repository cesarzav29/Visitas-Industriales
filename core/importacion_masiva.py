"""Carga masiva común para catálogos mediante XLSX y CSV."""
import csv
import io
import re
import secrets
import unicodedata
from datetime import datetime, date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.contrib.auth import get_user_model

from .models import Alumno, Carrera, Materia, Grupo, Departamento
from usuarios.models import Rol

Usuario = get_user_model()
MAX_BYTES = 2 * 1024 * 1024

COLUMNAS = {
    "alumnos": ["no_control", "nombres", "apellido_paterno", "apellido_materno", "sexo",
                "no_seguro_facultativo", "carrera", "correo"],
    "usuarios": ["nombres", "apellido_paterno", "apellido_materno", "correo", "telefono",
                 "rol", "departamento"],
    "materias": ["clave", "nombre", "semestre", "carreras"],
    "grupos": ["clave", "materia_clave", "docente_correo", "periodo"],
}
EJEMPLOS = {
    "alumnos": ["21140217", "Ana Sofía", "Martínez", "Torres", "M", "12345678901",
                "Ingeniería en Sistemas Computacionales", "ana@queretaro.tecnm.mx"],
    "usuarios": ["Ana", "Martínez", "Torres", "ana@queretaro.tecnm.mx", "4421234567",
                 "DOCENTE", "Ciencias Básicas"],
    "materias": ["SCD-1027", "Redes de Computadoras", 5,
                 "Ingeniería en Sistemas Computacionales|Ingeniería Industrial"],
    "grupos": ["5SA", "SCD-1027", "docente@queretaro.tecnm.mx", "AGO-DIC 2026"],
}
OBLIGATORIAS = {
    "alumnos": {"no_control", "nombres", "apellido_paterno", "sexo", "carrera"},
    "usuarios": {"nombres", "apellido_paterno", "correo", "rol"},
    "materias": {"clave", "nombre", "semestre", "carreras"},
    "grupos": {"clave", "materia_clave", "docente_correo", "periodo"},
}
ALIASES = {
    "numero_de_control":"no_control", "num_control":"no_control", "numero_control":"no_control",
    "nombre":"nombres", "paterno":"apellido_paterno", "primer_apellido":"apellido_paterno",
    "materno":"apellido_materno", "segundo_apellido":"apellido_materno", "nss":"no_seguro_facultativo",
    "seguro":"no_seguro_facultativo", "email":"correo", "correo_electronico":"correo",
    "rol_usuario":"rol", "tipo_usuario":"rol", "nombre_departamento":"departamento",
    "clave_materia":"materia_clave", "materia":"materia_clave", "correo_docente":"docente_correo",
    "docente":"docente_correo", "carreras_asociadas":"carreras",
    "semestre_numero":"semestre", "periodo_escolar":"periodo", "grupo":"clave",
}

def normalizar(valor):
    valor = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode()
    return "_".join(valor.strip().lower().replace(".", " ").split())

def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()

def leer_archivo(archivo):
    nombre = archivo.name.lower()
    if archivo.size > MAX_BYTES:
        raise ValidationError("El archivo supera el tamaño máximo permitido de 2 MB.")
    contenido = archivo.read()
    archivo.seek(0)
    if nombre.endswith(".xlsx"):
        try:
            from openpyxl import load_workbook
            libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
            hoja = libro.active
            filas = hoja.iter_rows(values_only=True)
            encabezados = next(filas, None)
            if not encabezados:
                raise ValidationError("El archivo Excel está vacío.")
            encabezados = [_texto(x) for x in encabezados]
            registros = []
            for numero, valores in enumerate(filas, start=2):
                registros.append((numero, dict(zip(encabezados, valores))))
            libro.close()
            return encabezados, registros
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError(f"No se pudo leer el archivo Excel: {exc}")
    if nombre.endswith(".csv"):
        texto = None
        for codificacion in ("utf-8-sig", "cp1252"):
            try:
                texto = contenido.decode(codificacion)
                break
            except UnicodeDecodeError:
                continue
        if texto is None:
            raise ValidationError("No se pudo leer el CSV. Guárdalo como CSV UTF-8.")
        primera = texto.splitlines()[0] if texto.splitlines() else ""
        delimitador = ";" if primera.count(";") > primera.count(",") else ","
        lector = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
        if not lector.fieldnames:
            raise ValidationError("El archivo CSV está vacío.")
        return list(lector.fieldnames), [(n, fila) for n, fila in enumerate(lector, start=2)]
    raise ValidationError("Formato no válido. Selecciona un archivo .xlsx o .csv.")

def _preparar(tipo, archivo):
    encabezados, filas = leer_archivo(archivo)
    mapa = {}
    for original in encabezados:
        key = normalizar(original)
        mapa[original] = (key if tipo == "materias" and key in ("carrera", "nombre")
                          else ALIASES.get(key, key))
    faltan = OBLIGATORIAS[tipo] - set(mapa.values())
    if faltan:
        raise ValidationError("Faltan columnas obligatorias: " + ", ".join(sorted(faltan)))
    normalizadas = []
    for renglon, fila in filas:
        datos = {}
        for original, valor in fila.items():
            if original in mapa:
                datos[mapa[original]] = _texto(valor)
        if any(datos.values()):
            # La segunda fila de las plantillas es únicamente ilustrativa.
            # Se compara por nombre de columna normalizado para soportar
            # encabezados equivalentes y cualquier orden de columnas.
            ejemplo = dict(zip(COLUMNAS[tipo], (_texto(v) for v in EJEMPLOS[tipo])))
            if all(
                _texto(datos.get(columna, "")).strip().casefold()
                == _texto(valor).strip().casefold()
                for columna, valor in ejemplo.items()
            ) and all(
                not _texto(valor).strip()
                for columna, valor in datos.items() if columna not in ejemplo
            ):
                continue
            normalizadas.append((renglon, datos))
    return normalizadas

def importar(tipo, archivo):
    if tipo not in COLUMNAS:
        raise ValidationError("Catálogo de importación no válido.")
    filas = _preparar(tipo, archivo)
    resultado = {"creados": 0, "actualizados": 0, "errores": [], "contrasenas_temporales": []}
    for renglon, d in filas:
        temporal_generada = None
        try:
            with transaction.atomic():
                if tipo == "alumnos":
                    obj, nuevo = _alumno(d)
                elif tipo == "usuarios":
                    obj, nuevo, temporal = _usuario(d)
                    if nuevo:
                        temporal_generada = {"renglon": renglon, "correo": obj.correo,
                                             "contrasena": temporal}
                elif tipo == "materias":
                    obj, nuevo = _materia(d)
                else:
                    obj, nuevo = _grupo(d)
            resultado["creados" if nuevo else "actualizados"] += 1
            if temporal_generada:
                resultado["contrasenas_temporales"].append(temporal_generada)
        except Exception as exc:
            mensaje = str(exc)
            if hasattr(exc, "message_dict"):
                mensaje = "; ".join(f"{campo}: {', '.join(errs)}" for campo, errs in exc.message_dict.items())
            elif hasattr(exc, "messages"):
                mensaje = "; ".join(exc.messages)
            resultado["errores"].append((renglon, mensaje or "No fue posible procesar el registro."))
    return resultado

def _alumno(d):
    sexo_map = {"h":"H", "hombre":"H", "masculino":"H", "m":"M", "mujer":"M", "f":"M", "femenino":"M"}
    carrera = Carrera.objects.filter(nombre__iexact=d.get("carrera", "")).first()
    if not carrera:
        raise ValidationError(f"La carrera «{d.get('carrera','')}» no existe.")
    control = d.get("no_control", "").upper()
    obj = Alumno.objects.filter(no_control=control).first()
    nuevo = obj is None
    if nuevo:
        obj = Alumno(no_control=control)
    obj.nombres = d.get("nombres", "")
    obj.apellido_paterno = d.get("apellido_paterno", "")
    obj.apellido_materno = d.get("apellido_materno", "")
    obj.sexo = sexo_map.get(normalizar(d.get("sexo", "")), "")
    obj.carrera = carrera
    obj.no_seguro_facultativo = "".join(c for c in d.get("no_seguro_facultativo", "") if c.isdigit())
    obj.correo = d.get("correo", "").lower()
    obj.full_clean()
    obj.save()
    return obj, nuevo

def _rol(valor):
    key = normalizar(valor).upper()
    aliases = {
        "DOCENTE":"DOCENTE", "JEFE_DEPTO":"JEFE_DEPTO", "JEFE_DE_DEPARTAMENTO":"JEFE_DEPTO",
        "JEFE_DEPARTAMENTO":"JEFE_DEPTO", "JEFE_DE_DEPARTAMENTO_ACADEMICO":"JEFE_DEPTO",
        "JEFE_DEPARTAMENTO_ACADEMICO":"JEFE_DEPTO", "JEFE_PROY_VINC":"JEFE_PROY_VINC",
        "JEFE_DE_PROYECTOS_DE_VINCULACION":"JEFE_PROY_VINC", "JEFE_VINCULACION":"JEFE_PROY_VINC",
    }
    clave = aliases.get(key)
    if not clave:
        raise ValidationError("El rol debe ser DOCENTE, JEFE_DEPTO o JEFE_PROY_VINC.")
    rol = Rol.objects.filter(clave=clave).first()
    if not rol:
        raise ValidationError(f"No existe el rol {clave} en el catálogo.")
    return rol

def _usuario(d):
    correo = d.get("correo", "").strip().lower()
    obj = Usuario.objects.filter(correo__iexact=correo).first()
    nuevo = obj is None
    rol_nuevo = _rol(d.get("rol", ""))
    if obj and obj.rol_id and obj.rol.clave not in (
        Rol.Clave.DOCENTE, Rol.Clave.JEFE_DEPTO, Rol.Clave.JEFE_PROY_VINC
    ):
        raise ValidationError("El correo ya pertenece a un usuario que no es docente ni jefe.")
    temporal = None
    if nuevo:
        temporal = "ITQ-" + secrets.token_urlsafe(9)
        obj = Usuario(correo=correo)
    obj.nombres = d.get("nombres", "")
    obj.apellido_paterno = d.get("apellido_paterno", "")
    obj.apellido_materno = d.get("apellido_materno", "")
    obj.telefono = "".join(c for c in d.get("telefono", "") if c.isdigit())
    if obj.telefono and len(obj.telefono) != 10:
        raise ValidationError("El teléfono debe contener 10 dígitos.")
    obj.rol = rol_nuevo
    departamento = d.get("departamento", "").strip()
    if departamento:
        obj.departamento = Departamento.objects.filter(nombre__iexact=departamento).first()
        if not obj.departamento:
            raise ValidationError(f"El departamento «{departamento}» no existe.")
    if nuevo:
        obj.set_password(temporal)
    obj.full_clean()
    obj.save()
    return obj, nuevo, temporal

def _materia(d):
    clave = d.get("clave", "").upper()
    obj = Materia.objects.filter(clave__iexact=clave).first()
    nuevo = obj is None
    if nuevo:
        obj = Materia(clave=clave)
    obj.nombre = d.get("nombre", "")
    try:
        semestre = float(d.get("semestre", ""))
        if not semestre.is_integer():
            raise ValueError
        obj.semestre = int(semestre)
    except (TypeError, ValueError):
        raise ValidationError("El semestre debe ser un número entero.")
    nombres = [x.strip() for x in d.get("carreras", "").split("|") if x.strip()]
    indice_carreras = {normalizar(c.nombre): c for c in Carrera.objects.all()}
    carreras = [indice_carreras[normalizar(n)] for n in nombres if normalizar(n) in indice_carreras]
    encontradas = {normalizar(c.nombre) for c in carreras}
    faltantes = [n for n in nombres if normalizar(n) not in encontradas]
    if faltantes:
        raise ValidationError("No existen estas carreras: " + ", ".join(faltantes))
    if not carreras:
        raise ValidationError("Indica al menos una carrera, separadas por |.")
    obj.full_clean()
    obj.save()
    obj.carreras.set(carreras)
    return obj, nuevo

def _grupo(d):
    clave = d.get("clave", "").upper()
    materia = Materia.objects.filter(clave__iexact=d.get("materia_clave", "").strip()).first()
    if not materia:
        raise ValidationError(f"No existe la materia con clave «{d.get('materia_clave','')}».")
    correo = d.get("docente_correo", "").strip().lower()
    docente = Usuario.objects.filter(correo__iexact=correo, rol__clave=Rol.Clave.DOCENTE).first()
    if not docente:
        raise ValidationError(f"No se encontró un docente con el correo «{correo}».")
    periodo = d.get("periodo", "").strip()
    obj = Grupo.objects.filter(clave__iexact=clave, materia=materia, periodo=periodo).first()
    nuevo = obj is None
    if nuevo:
        obj = Grupo(clave=clave, materia=materia, periodo=periodo)
    obj.docente = docente
    obj.full_clean()
    obj.save()
    return obj, nuevo

def plantilla_xlsx(tipo):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = tipo.capitalize()
    ws.append(COLUMNAS[tipo])
    ws.append(EJEMPLOS[tipo])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0B3768")
        cell.alignment = Alignment(horizontal="center")
    ws.freeze_panes = "A2"
    for column in ws.columns:
        letra = column[0].column_letter
        ancho = max(14, min(42, max(len(str(c.value or "")) for c in column) + 3))
        ws.column_dimensions[letra].width = ancho
    salida = io.BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida.getvalue()
