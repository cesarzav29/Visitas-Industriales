# Carga masiva Visitas ITQ

Se agregó carga masiva para Alumnos, Usuarios (docentes y jefes), Materias y Grupos. Se aceptan `.xlsx` y `.csv` de hasta 2 MB. Cada fila se procesa de forma independiente: los registros válidos se guardan aunque otras filas tengan errores.

## Plantillas

Las cuatro plantillas descargables también se incluyen en `plantillas/`:

- `plantilla_alumnos.xlsx`
- `plantilla_usuarios.xlsx`
- `plantilla_materias.xlsx`
- `plantilla_grupos.xlsx`

Conserva los encabezados. La primera fila contiene los encabezados y la segunda un ejemplo que debe reemplazarse.

## Identificadores y relaciones

- **Alumnos:** `no_control`. La carrera se resuelve por nombre; sexo acepta H/M y sus variantes comunes.
- **Usuarios:** `correo`. `rol` acepta `DOCENTE`, `JEFE_DEPTO` o `JEFE_PROY_VINC`. El departamento es opcional y se resuelve por nombre. Para cuentas nuevas se genera una contraseña temporal aleatoria, que se muestra una sola vez en el resultado; las contraseñas de cuentas existentes no se modifican.
- **Materias:** `clave`. `carreras` contiene nombres de carreras separados por `|`.
- **Grupos:** la identidad es la combinación `clave` + `materia_clave` + `periodo`. `docente_correo` debe corresponder a un usuario con rol Docente.

## Instalación

Instala las dependencias con `pip install -r requirements.txt`; `openpyxl` se utiliza para leer y generar archivos Excel.
