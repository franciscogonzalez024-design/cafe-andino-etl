# Café Andino: canalización ETL y ELT de ventas multimoneda
 
Canalización de datos en Python que consolida las ventas de una tienda en línea que opera en cinco países, limpia datos exportados con formatos inconsistentes, convierte los montos a USD con tasas de cambio obtenidas de una API y carga el resultado en una base SQLite lista para reportes.
 
El proyecto implementa la misma transformación de dos formas, **ETL** (con pandas) y **ELT** (con SQL dentro de la base), y verifica que ambas producen exactamente las mismas ventas.
 
> Los datos de ventas son sintéticos y se generaron con problemas de calidad conocidos, para poder comprobar cada resultado contra una solución de referencia.
 
## El problema
 
Café Andino vende en Costa Rica, México, Colombia, Panamá y Estados Unidos. Cada país exporta sus ventas desde un sistema distinto, y el archivo consolidado llega con:
 
| Problema | Ejemplos |
|---|---|
| Países escritos de muchas formas | `CR`, `Costa Rica`, `costa rica`, `COSTA RICA ` (con espacio) |
| Monedas escritas de muchas formas | `CRC`, `colones`, `₡`, `crc`; o vacía o `$`, que hay que deducir del país |
| Un formato de fecha por país | `03/11/2026` (CR), `11/03/2026` (US), `03-11-2026` (CO), `2026-11-03` (MX, PA) |
| Montos con símbolos y separadores distintos | `₡40,380`, `1.041.520` (COP), `MX$1,234.50`, `US$ 99.99` |
| Datos inválidos o faltantes | Monedas desconocidas (`BTC`), fechas y montos vacíos, `N/A`, cantidades en 0 |
| Filas duplicadas y montos imposibles | 25 duplicados exactos; líneas de venta de más de 5,000 USD |
 
El objetivo es un reporte diario en USD en el que cada número sea confiable y cada fila descartada tenga una explicación.
 
## Flujo
 
```mermaid
flowchart LR
    A[ventas_tienda.csv] --> E[Extracción]
    B[API Frankfurter v2] --> E
    C[tasas_respaldo.csv] -.si la API falla.-> E
    E --> T[Transformación]
    T --> L[ventas_limpias]
    T --> Q[cuarentena.csv]
    L --> G[Agregación diaria]
    G --> D[ventas_diarias]
    L --> V{Validación}
    D --> V
```
 
1. **Extracción:** lee el CSV sin interpretar tipos y consulta las tasas a USD en la API de [Frankfurter](https://frankfurter.dev). Si la API no responde, usa las tasas de respaldo del área de finanzas.
2. **Transformación:** elimina duplicados, normaliza países y monedas, interpreta fechas y montos según el país y la moneda, y aparta a cuarentena toda fila que no cumpla las reglas del negocio.
3. **Conversión y agregación:** convierte cada venta a USD y resume las ventas por día y país.
4. **Carga y validación:** carga las tablas en SQLite y comprueba, releyendo la base, que lo cargado coincide con lo transformado.
 
## Resultados
 
Sobre las 1,525 filas del archivo de noviembre de 2026:
 
| Paso | Filas |
|---|---|
| Filas crudas | 1,525 |
| Duplicados eliminados | 25 |
| **Ventas limpias** | **1,446** |
| **En cuarentena** | **54** |
| Filas en el resumen diario (30 días × 5 países) | 150 |
 
Motivos de cuarentena:
 
| Motivo | Filas |
|---|---|
| Monto faltante (vacío o `N/A`) | 17 |
| Cantidad inválida | 15 |
| Fecha faltante | 10 |
| Moneda no reconocida | 6 |
| País no reconocido | 4 |
| Monto atípico (más de 5,000 USD) | 2 |
 
La cuenta se comprueba en cada ejecución: **limpias + cuarentena + duplicados = filas crudas**. Ninguna fila se pierde sin explicación.
 
El total en USD depende de las tasas del día en que se ejecuta, por eso cada ejecución registra la tasa, la fecha y la fuente (API o respaldo) de cada moneda.
 
## Decisiones de diseño
 
**Cuarentena en lugar de descartar.** Las filas inválidas no se borran: van a `cuarentena.csv` con sus valores originales y el motivo. Así, quien la revise ve exactamente qué llegó y puede corregirlo en el origen.
 
**Un motivo por fila, priorizando la causa original.** Si una fila tiene varios problemas, recibe el motivo de la causa raíz. Por ejemplo, una fila sin país tampoco tiene formato de fecha ni moneda deducible; su motivo es "país no reconocido", no "fecha no interpretable".
 
**Reglas por país y por moneda, no genéricas.** Un monto como `99.999` es ambiguo para una regla genérica. Como en COP los montos no tienen decimales, el punto siempre es separador de miles. Conocer la moneda elimina la ambigüedad.
 
**Definir lo válido y atrapar todo lo demás.** Las normalizaciones solo aceptan valores conocidos: cualquier variante nueva queda vacía y llega a cuarentena, en lugar de pasar como válida.
 
**Manejo de errores según quién tiene la culpa.**
 
| Fallo | Respuesta |
|---|---|
| La API no responde, no hay conexión o error 5xx | Usa el respaldo y registra un `WARNING` |
| La API rechaza la solicitud (4xx, por ejemplo una moneda inválida) | Registra un `ERROR` y detiene: es un error de configuración que hay que corregir |
| La API no devuelve alguna moneda | La completa desde el respaldo y registra un `WARNING` |
| No hay tasa para alguna moneda en ningún lado | Detiene con un error claro |
| El archivo de ventas no existe | Detiene: no hay nada que procesar |
 
**Carga idempotente.** Cada ejecución procesa la foto completa del mes, así que las tablas se reemplazan en lugar de agregarse. Ejecutar la canalización dos veces deja exactamente el mismo resultado, sin duplicados.
 
**Validación después de cargar.** La canalización relee la base y compara conteos y totales con lo que transformó. El mensaje de fin solo se registra si la validación pasa.
 
**Configuración en el borde.** Las funciones de `pipeline_utils.py` no conocen rutas, URLs ni bases de datos: las reciben como parámetros. El script de ejecución decide el contexto, lo que permite que las pruebas usen una base temporal.
 
## ETL frente a ELT
 
| | ETL (`run_pipeline.py`) | ELT (`run_elt.py`) |
|---|---|---|
| Orden | Extraer → Transformar → Cargar | Extraer → Cargar → Transformar |
| Transformación | pandas, en Python | SQL, dentro de SQLite |
| Qué guarda la base | Solo datos limpios | También los datos crudos y las tasas usadas |
| Atomicidad | Tablas cargadas con `replace` | Script SQL dentro de una transacción (`BEGIN`/`COMMIT`) |
 
Las dos variantes producen las mismas 1,446 ventas, con los mismos montos, fechas, países y cantidades, comprobado fila por fila con `EXCEPT`.
 
Lo que dejó la comparación:
 
- **SQLite es limitado para transformar:** no tiene expresiones regulares ni funciones para interpretar formatos de fecha, así que hubo que reconstruir las fechas con `SUBSTR` y limpiar los montos con `REPLACE` y `GLOB`. En un almacén como Snowflake o Databricks, la misma lógica sería más corta.
- **Mantener la misma lógica en dos lugares tiene costo:** detalles como el texto de los motivos o el formato de las fechas se desincronizaron y hubo que alinearlos.
- **Los insumos externos afectan la reproducibilidad:** el ELT guarda las tasas que usó; el ETL solo las registra en el log.
 
## Tecnologías
 
- **Python 3.14** · **pandas** · **requests** · **SQLAlchemy** · **SQLite**
- **pytest** para las pruebas
- **logging** para el registro de cada ejecución
- **Programador de tareas de Windows** para la ejecución programada
 
## Estructura
 
```
cafe-andino/
├── data/
│   ├── ventas_tienda.csv      # ventas de noviembre 2026 (sintéticas)
│   └── tasas_respaldo.csv     # tasas de respaldo, USD por unidad
├── sql/
│   └── transform_elt.sql      # transformación ELT en SQL
├── tests/
│   └── test_pipeline.py       # pruebas con pytest
├── pipeline_utils.py          # funciones del ETL: extract, transform, aggregate, load, validate
├── elt_utils.py               # funciones del ELT: carga cruda, transformación SQL, validación
├── run_pipeline.py            # ejecuta el ETL
├── run_elt.py                 # ejecuta el ELT
├── exploracion.ipynb          # exploración inicial de los datos y la API
└── requirements.txt
```
 
## Cómo ejecutarlo
 
```powershell
git clone https://github.com/franciscogonzalez024-design/cafe-andino-etl.git
cd cafe-andino-etl
 
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
 
python run_pipeline.py     # variante ETL
python run_elt.py          # variante ELT
```
 
Las dos crean (o reemplazan) las tablas en `ventas.db`. El ETL escribe su registro en `pipeline.log` y la cuarentena en `cuarentena.csv`; el ELT, en `pipeline_elt.log` y en la tabla `cuarentena_elt`.
 
Tablas resultantes:
 
| Tabla | Contenido |
|---|---|
| `ventas_limpias` | Una fila por venta válida: fecha, país, producto, cantidad, moneda, monto local, tasa y monto en USD |
| `ventas_diarias` | Una fila por día y país: número de ventas y total en USD |
 
## Pruebas
 
```powershell
python -m pytest -v
```
 
Las pruebas usan datos pequeños e inventados, sin depender del archivo real ni de la API:
 
- **Funciones auxiliares:** normalización de países y monedas, fechas según el formato de cada país, montos según cada moneda.
- **Transformación completa:** cada fila problemática termina en cuarentena con el motivo correcto; ninguna fila limpia rompe las reglas del negocio; la cuenta de filas cuadra; la conversión a USD es correcta.
- **Carga:** la carga es idempotente y la validación falla cuando los datos cargados no coinciden, usando una base temporal (`tmp_path`).
 
## Ejecución programada
 
La canalización ETL corre a diario con el Programador de tareas de Windows, usando el Python del entorno virtual y la carpeta del proyecto como directorio de inicio. Si falla, el código de salida de Python marca la tarea como fallida y se reintenta hasta tres veces.
 
Esta programación tiene límites conocidos: no avisa si falla, depende de que la computadora esté encendida y reintenta todo desde el principio. Un orquestador como Airflow, Prefect o Dagster resolvería estos puntos.
 
## Próximas mejoras
 
- Guardar en el ETL las tasas que usó cada ejecución, como ya hace el ELT.
- Un identificador de ejecución en las tablas y la cuarentena, para rastrear cada número hasta las tasas con que se calculó.
- Rutas basadas en la ubicación del script (`Path(__file__)`), para no depender del directorio de inicio.
- Aviso por correo cuando la canalización falle.
- Orquestación con Airflow o Prefect, con cada etapa como una tarea.
- Migrar de SQLite a PostgreSQL.
 
