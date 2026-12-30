# Práctica: canalización ETL de ventas multimoneda

## Contexto

**Café Andino** es una tienda en línea ficticia que vende café y accesorios en cinco países: Costa Rica, México, Colombia, Panamá y Estados Unidos. Cada país exporta sus ventas con su propio sistema, y gerencia quiere un reporte diario de ventas **en USD**.

Tu trabajo: construir la canalización que extrae, limpia, convierte, agrega, carga y valida esos datos, con logs, manejo de errores y pruebas.

## Archivos

| Archivo | Qué contiene |
|---|---|
| `ventas_tienda.csv` | Ventas de noviembre de 2026 de los cinco países. Desordenado a propósito. |
| `tasas_respaldo.csv` | Tasas de respaldo publicadas por el área de finanzas (USD por 1 unidad de cada moneda). |

## Lo que te dijo el equipo de TI (diccionario de datos)

| Columna | Significado |
|---|---|
| `venta_id` | Identificador de la venta. |
| `fecha` | Fecha de la venta. **Cada país exporta en su formato** (ver abajo). |
| `pais` | País de la venta. Escrito a mano: viene en varias formas. |
| `producto`, `categoria` | Producto vendido y su categoría. |
| `cantidad` | Unidades vendidas. |
| `monto` | **Total de la línea** (no precio unitario), en la moneda local, como texto. |
| `moneda` | Moneda del monto. Escrita a mano: viene en varias formas. |

**Formatos de fecha por país:**

| País | Formato |
|---|---|
| Costa Rica | `dd/mm/aaaa` |
| México | `aaaa-mm-dd` |
| Colombia | `dd-mm-aaaa` |
| Panamá | `aaaa-mm-dd` |
| Estados Unidos | `mm/dd/aaaa` |

**Monedas:** Costa Rica usa CRC, México MXN, Colombia COP, Panamá y Estados Unidos USD. Cuando la moneda viene vacía o solo como `$`, se deduce del país.

## Tipos de cambio

- **MXN:** se obtiene de la API de [Frankfurter](https://www.frankfurter.app) (gratuita, sin registro). Ejemplo: `https://api.frankfurter.dev/v2/rates`. Ojo con la dirección de la tasa.
- **CRC y COP:** comprueba si la API los trae. Si no, usa `tasas_respaldo.csv`.
- **Si la API falla** (caída, sin internet), la canalización no se detiene: usa la tasa de respaldo de MXN y deja un `WARNING` en el log.

## Reglas de negocio

1. Las filas **duplicadas exactas** se eliminan.
2. `cantidad` debe ser mayor que 0.
3. Ninguna línea de venta puede superar **5,000 USD**: ningún producto cuesta tanto.
4. Toda fila que no cumpla una regla, o a la que le falte algo imprescindible para el reporte (fecha, monto, moneda que no se pueda determinar), va a **cuarentena** con su motivo. Nunca se descarta en silencio.
5. Nunca se inventa una moneda ni una tasa.

## Salidas esperadas

**Base SQLite `ventas.db`** (`create_engine("sqlite:///ventas.db")`):

- Tabla `ventas_limpias`: `venta_id`, `fecha` (tipo fecha), `pais` (código de 2 letras), `producto`, `categoria`, `cantidad`, `moneda` (código ISO de 3 letras), `monto_local` (número), `tasa_usd`, `monto_usd` (2 decimales).
- Tabla `ventas_diarias`: `fecha`, `pais`, `n_ventas`, `total_usd`.

**Además:**

- `cuarentena.csv`: las filas apartadas, con columnas `motivo` y `fecha_cuarentena`.
- `pipeline.log`: el registro de cada ejecución.

## Requisitos técnicos

- Estructura: `pipeline_utils.py` (definiciones), `run_pipeline.py` (ejecución), `tests/test_pipeline.py` (pruebas).
- `logging` con niveles bien elegidos y `try-except` con errores específicos.
- **Idempotencia:** ejecutar la canalización dos veces seguidas deja exactamente el mismo resultado en la base.
- Validación después de la carga: releer con `read_sql` y comparar conteos.
- Pruebas mínimas con pytest y fixtures:
  - `transform` devuelve un DataFrame.
  - Ninguna fila limpia tiene `cantidad <= 0` ni `monto_usd > 5000`.
  - Todas las monedas finales están en `{CRC, MXN, COP, USD}`.
  - Limpias + cuarentena + duplicados = filas crudas.
- **Variante ELT (etapa 7):** carga el CSV crudo en SQLite y reproduce la transformación con SQL. Los totales deben coincidir con la versión ETL.

## Etapas sugeridas

| Etapa | Qué construyes |
|---|---|
| 0 | Carpeta, `.venv`, Git, estructura de archivos |
| 1 | Extraer el CSV y las tasas de la API |
| 2 | `try-except` y `logging`; romper cosas a propósito |
| 3 | Transformar y poner en cuarentena |
| 4 | Agregar por día y país |
| 5 | Cargar en SQLite y validar; comprobar idempotencia |
| 6 | Pruebas con pytest |
| 7 | Variante ELT |
| 8 | Programarla con el Programador de tareas de Windows |

## Para verificar tus resultados

Cuando termines la etapa 5, compara estos números con la solución de referencia:

- Filas crudas, duplicados eliminados y filas limpias.
- Filas en cuarentena, por motivo.
- Suma de `monto_local` por moneda.
- Total en USD (indica qué tasa de MXN usaste, porque la de la API cambia cada día).
- Número de filas en `ventas_diarias`.

Primer punto de control: el archivo crudo tiene **1,525 filas**.

## Ejecución programada

La canalización ETL corre todos los días de forma automática con el **Programador de tareas de Windows**.

### Configuración de la tarea

| Campo | Valor |
|---|---|
| Nombre | `Cafe Andino - ETL` |
| Frecuencia | Diaria, a las 1:30 |
| Programa | `C:\proyectos\cafe-andino\.venv\Scripts\python.exe` |
| Argumentos | `run_pipeline.py` |
| Iniciar en | `C:\proyectos\cafe-andino` |
| Cuenta | Solo cuando el usuario ha iniciado sesión |
| Si no corre a su hora | Se ejecuta lo antes posible |
| Si falla | Reintenta cada 5 minutos, hasta 3 veces |

Notas sobre la configuración:

- **Programa:** se usa el `python.exe` del entorno virtual, no el Python global. La tarea no activa el entorno, así que necesita el ejecutable que ya tiene instaladas las dependencias.
- **Iniciar en es obligatorio.** El código usa rutas relativas (`data/ventas_tienda.csv`, `ventas.db`, `pipeline.log`), que se resuelven desde la carpeta de inicio. Si este campo queda vacío, la tarea arranca desde `C:\Windows\System32` y la canalización falla porque no encuentra sus archivos.
- **Reintentos:** el Programador detecta los fallos por el código de salida de Python. `main()` registra el error con `logger.exception` y lo relanza con `raise`, lo que hace que Python termine con código 1 y la tarea se marque como fallida.

### Cómo comprobar una ejecución

- En el Programador de tareas, la columna **Resultado de la última ejecución**:
  - `0x0`: la canalización terminó correctamente.
  - `0x1`: terminó con error.
- En `pipeline.log`, cada ejecución empieza con `Inicio de canalizacion` y, si terminó bien, cierra con `Canalizacion completada`. Si falta esa última línea, el `ERROR` y su traceback indican qué falló.

### Limitaciones

Esta programación es la forma más simple de orquestar la canalización, y tiene límites conocidos:

- **No avisa si falla:** hay que revisar el log o el Programador para enterarse.
- **Depende de la computadora:** solo corre si está encendida y con la sesión iniciada.
- **Reintenta todo desde el principio**, no solo el paso que falló.
- **No guarda un historial** fácil de consultar de las ejecuciones pasadas.

Un orquestador como Airflow, Prefect o Dagster resolvería estos puntos: corre en un servidor siempre encendido, envía alertas, reintenta cada paso por separado y muestra el historial en una interfaz web.
