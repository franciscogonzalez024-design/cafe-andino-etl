import logging
import pandas as pd
import requests
import numpy as np
from sqlalchemy.engine import Engine
from datetime import date

logger = logging.getLogger(__name__)


def extract_ventas(ruta):
    """Lee el CSV de ventas sin interpretar tipos.

    Recibe: ruta del archivo CSV.
    Devuelve: DataFrame con todas las columnas como texto, tal cual el archivo.
    """
    # 1. leer con dtype=str y keep_default_na=False
    # 2. registrar con logger.info cuántas filas y columnas se leyeron
    # 3. devolver el DataFrame
    try:

        ventas = pd.read_csv(ruta, dtype=str, keep_default_na=False)

        logger.info(f"Cantidad de filas: {ventas.shape[0]}  "
                    f"Cantidad de columnas: {ventas.shape[1]}"
                    )
    except FileNotFoundError as e:
        logger.error(f"Origen no disponible {e}")
        raise

    return ventas


def _leer_respaldo(ruta, monedas):
    respaldo = pd.read_csv(ruta)
    respaldo = respaldo.rename(columns={"fecha_publicacion": "fecha_tasa"})
    respaldo["fuente"] = "respaldo"
    respaldo = respaldo[respaldo["moneda"].isin(monedas)]
    return respaldo[["moneda", "usd_por_unidad", "fecha_tasa", "fuente"]]


def extract_tasas(url, monedas, ruta_respaldo):
    """Obtiene las tasas de cada moneda a USD.

    Recibe: URL del endpoint /v2/rates, lista de monedas y ruta del CSV de respaldo.
    Devuelve: DataFrame con moneda, usd_por_unidad, fecha_tasa y fuente (api, respaldo o fija).
            Incluye USD con tasa 1.0.
    Errores:
    - Timeout, sin conexión o 5xx: usa el respaldo y registra un warning.
    - 4xx (solicitud inválida): registra un error y detiene.
    - Monedas que la API no devuelve: se completan desde el respaldo.
    - Si alguna moneda queda sin tasa: ValueError.
    """
    monedas = [m.strip().upper() for m in monedas]
    quotes_str = ",".join(monedas)
    columnas_contrato = ["moneda", "usd_por_unidad", "fecha_tasa", "fuente"]
    tasas = pd.DataFrame(columns=columnas_contrato)
    try:
        respuesta = requests.get(
            url, params={"base": "USD", "quotes": quotes_str}, timeout=10)
        respuesta.raise_for_status()
        datos = respuesta.json()

        if datos:
            tasas = pd.DataFrame(datos)

            tasas["usd_por_unidad"] = 1/tasas["rate"]

            tasas["fuente"] = "api"

            tasas = tasas.rename(columns={
                "date": "fecha_tasa",
                "quote": "moneda"
            }
            )
            tasas = tasas[columnas_contrato]

        faltantes = set(monedas) - set(tasas["moneda"])
        if faltantes:
            logger.warning(
                f"Monedas no devueltas por la API {list(faltantes)}; buscando en respaldo")
            df_faltantes = _leer_respaldo(ruta_respaldo, list(faltantes))
            tasas = pd.concat([tasas, df_faltantes], ignore_index=True)

    except requests.HTTPError as e:
        codigo = e.response.status_code
        if 400 <= codigo < 500:
            logger.error(
                f"La API rechazó la solicitud ({codigo}): {e.response.text}")
            raise
        logger.warning(
            f"Error del servidor de la API ({codigo}); se usa el respaldo")
        tasas = _leer_respaldo(ruta_respaldo, monedas)

    except (requests.Timeout, requests.ConnectionError) as e:
        logger.warning(
            f"API no disponible ({type(e).__name__}); se usa el respaldo")
        tasas = _leer_respaldo(ruta_respaldo, monedas)

    fila_usd = pd.DataFrame(
        [["USD", 1.0, None, "fija"]],
        columns=columnas_contrato
    )

    tasas = pd.concat([tasas, fila_usd], ignore_index=True)

    sin_tasa = set(monedas) - set(tasas["moneda"])
    if sin_tasa:
        raise ValueError(
            f"No hay tasa para {sorted(sin_tasa)} ni en la API ni en el respaldo")

    for cod_moneda, tasa, fecha, fuente in zip(tasas["moneda"], tasas["usd_por_unidad"], tasas["fecha_tasa"], tasas["fuente"]):
        logger.info(
            f"Moneda:{cod_moneda:<4}| Tasa:{tasa:.6f}| Fecha:{fecha or "-":<12} | Fuente:{fuente}")

    return tasas


def _normalizar_pais(serie: pd.Series) -> pd.Series:
    """Normaliza una Serie de países a código ISO de 2 letras.

    Los valores vacíos o no reconocidos quedan como NaN para ir a cuarentena.
    """
    mapa_paises = {
        "pa": "PA",
        "panamá": "PA",
        "panama": "PA",
        "estados unidos": "US",
        "us": "US",
        "usa": "US",
        "mexico": "MX",
        "mx": "MX",
        "méxico": "MX",
        "colombia": "CO",
        "co": "CO",
        "costa rica": "CR",
        "cr": "CR"
    }

    return serie.str.strip().str.lower().map(mapa_paises)


def _normalizar_moneda(serie_moneda: pd.Series, serie_pais: pd.Series) -> pd.Series:
    """Normaliza una Serie de monedas a monedas establecidas: CRC,MXN,COP,USD.
       Los valos con "$" se coloca la moneda del pais.
       Los valores vacios o no reconocidos quedan como NaN. 
    """

    mapa_monedas = {
        "crc": "CRC",
        "colones": "CRC",
        "₡": "CRC",
        "mx": "MXN",
        "mxn": "MXN",
        "mx$": "MXN",
        "pesos colombianos": "COP",
        "cop": "COP",
        "col$": "COP",
        "us$": "USD",
        "usd": "USD",
        "us": "USD",
        "dolares": "USD"
    }

    mapa_pais = {
        "CR": "CRC",
        "CO": "COP",
        "PA": "USD",
        "US": "USD",
        "MX": "MXN"
    }
    serie_limpia = serie_moneda.str.strip().str.lower()
    resultado = serie_limpia.map(mapa_monedas)

    sin_moneda = serie_limpia.isin(["$", ""])

    resultado.loc[sin_moneda] = serie_pais.loc[sin_moneda].map(mapa_pais)

    return resultado


def _parsear_fecha(serie_fecha: pd.Series, serie_pais: pd.Series) -> pd.Series:
    """Convierte las fechas de texto a tipo fecha según el formato de cada país.

    Recibe: la columna de fechas (texto) y la de países ya normalizados (pais_std).
    Devuelve: una Serie de tipo fecha. Quedan como NaT las fechas vacías,
              las que no coinciden con el formato de su país y las filas sin país.
    """

    fecha_pais = {
        "CR": "%d/%m/%Y",
        "MX": "%Y-%m-%d",
        "CO": "%d-%m-%Y",
        "PA": "%Y-%m-%d",
        "US": "%m/%d/%Y"
    }

    resultado = pd.Series(pd.NaT, index=serie_fecha.index,
                          dtype="datetime64[ns]")
    for pais, formato in fecha_pais.items():
        mascara = serie_pais == pais
        resultado.loc[mascara] = pd.to_datetime(
            serie_fecha.loc[mascara],
            format=formato,
            errors="coerce"
        )
    no_interpretadas = resultado.isna() & (
        serie_fecha.str.strip() != "") & serie_pais.notna()
    if no_interpretadas.any():
        logger.warning(
            f"{no_interpretadas.sum()} fechas no coinciden con el formato de su país")
    return resultado


def _parsear_monto(serie_monto: pd.Series, serie_moneda: pd.Series) -> pd.Series:
    """Convierte los montos de texto a número según las reglas de cada moneda.

    Recibe: la columna de montos (texto) y la de monedas ya normalizadas (moneda_std).
    Devuelve: una Serie numérica y una serie texto. Quedan como NaN los montos vacíos, "N/A",
              los que no se pueden convertir y los de filas sin moneda reconocida.
    """
    regla_moneda = {
        "CRC": r"[.,]",
        "COP": r"[.,]",
        "MXN": r",",
        "USD": r","
    }
    texto = serie_monto.str.replace(r"[^\d.,]", "", regex=True)
    resultado = pd.Series(np.nan, index=serie_monto.index, dtype="float64")

    for moneda, patron in regla_moneda.items():
        mascara = serie_moneda == moneda
        texto[mascara] = texto[mascara].str.replace(patron, "", regex=True)
        resultado[mascara] = pd.to_numeric(texto[mascara], errors="coerce")

    no_interpretados = resultado.isna() & (texto != "") & serie_moneda.notna()
    if no_interpretados.any():
        logger.warning(
            f"{no_interpretados.sum()} montos no se pudieron convertir")
    return resultado,texto


def _parsear_cantidad(serie_cantidad: pd.Series) -> pd.Series:
    """Convierte la cantidad que viene en formato texto a entero

    Recibe: La columna de cantidad (texto).
    Devuelve: Una serie de numeros enteros.
    Devuelve como NaN lo que no se pudo convertir 

    """

    texto = serie_cantidad.str.strip()
    cantidad = pd.to_numeric(texto, errors="coerce").astype("Int64")
    no_interpretadas = cantidad.isna() & (texto != "")

    if no_interpretadas.any():
        logger.warning(
            f"{no_interpretadas.sum()} cantidades no se pudieron convertir")
    return cantidad


def transform(ventas: pd.DataFrame,tasas:pd.DataFrame):
    """Limpia, normaliza, convierte y valida los datos crudos de ventas.

    Elimina duplicados exactos, normaliza país y moneda, convierte fechas,
    montos y cantidades a sus tipos correspondientes, y calcula el monto en USD
    usando la tabla de tasas. Las filas que incumplen alguna regla se separan
    en cuarentena registrando únicamente la primera causa detectada según
    orden de prioridad: país, moneda, fecha, monto, cantidad y monto atípico
    (> 5,000 USD).

    Recibe:
        ventas: DataFrame crudo con las ventas (columnas: venta_id, fecha,
            pais, producto, categoria, cantidad, monto, moneda).
        tasas: DataFrame con las tasas de cambio (columnas: moneda,
            usd_por_unidad).

    Devuelve:
        Tupla (limpias, cuarentena):
            - limpias: DataFrame con las filas válidas, columnas renombradas
              (venta_id, fecha, pais, producto, categoria, cantidad, moneda,
              monto_local, tasa_usd, monto_usd).
            - cuarentena: DataFrame con las filas rechazadas en su formato
              original más la columna ``motivo``.

    Raises:
        ValueError: Si la suma de filas limpias, en cuarentena y duplicadas
            no coincide con el total de filas crudas de entrada.
    """

    filas_crudas = len(ventas)
    df = ventas.drop_duplicates().copy()
    duplicados = filas_crudas - len(df)
    logger.info(f"Duplicados eliminados: {duplicados}; quedan {len(df)} filas")

    df["pais_std"] = _normalizar_pais(df["pais"])
    df["moneda_std"] = _normalizar_moneda(df["moneda"], df["pais_std"])
    df["fecha_dt"] = _parsear_fecha(df["fecha"], df["pais_std"])
    df["monto_local"],texto_monto = _parsear_monto(df["monto"], df["moneda_std"])
    df["cantidad_num"] = _parsear_cantidad(df["cantidad"])
    df["tasa_usd"] = df["moneda_std"].map(tasas.set_index("moneda")["usd_por_unidad"])
    df["monto_usd"] = (df["monto_local"] * df["tasa_usd"]).round(2)
    motivo = pd.Series("",index=df.index)
    moneda_original = df["moneda"].str.strip()
    fecha_original = df["fecha"].str.strip()
    monto_original = texto_monto.str.strip()


    #pais
    motivo[df["pais_std"].isna() & (motivo=="")] = "pais no reconocido"

    #moneda
    motivo[(df["moneda_std"].isna()) & (~moneda_original.isin(["","$"])) & (motivo == "")] ="moneda no reconocida"
    motivo[(df["moneda_std"].isna()) & (moneda_original.isin(["$",""])) & (motivo =="")] = "moneda no determinable"

    #fecha
    motivo [(df["fecha_dt"].isna()) & (fecha_original=="") & (motivo=="")] = "fecha faltante"
    motivo[(df["fecha_dt"].isna())  &  (fecha_original != "") & (motivo =="")] = "fecha no interpretable"

    #monto 
    motivo[(df["monto_local"].isna()) & (monto_original =="" ) & (motivo =="")] = "monto faltante"
    motivo[(df["monto_local"].isna()) & (monto_original != "") & (motivo == "")] = "monto no interpretable"

    #cantidad 
    motivo[((df["cantidad_num"].isna()) | (df["cantidad_num"]<= 0)) & (motivo=="")] = "cantidad inválida"

    #monto atipico 
    motivo[(df["monto_usd"] > 5000) & (motivo == "")] = "monto atípico"

    es_valida = motivo == ""

    
    cuarentena = df.loc[~es_valida,
                        ["venta_id","fecha","pais","producto","categoria","cantidad","monto","moneda"]].copy()
    cuarentena["motivo"] = motivo

    limpias = df.loc[es_valida,["venta_id","fecha_dt","pais_std","producto","categoria","cantidad_num","moneda_std","monto_local","tasa_usd","monto_usd"]].copy()
    limpias = limpias.rename(columns={
        "pais_std":"pais",
        "moneda_std":"moneda",
        "fecha_dt":"fecha",
        "cantidad_num":"cantidad"
    },errors="raise")

    if len(limpias) + len(cuarentena) + duplicados != filas_crudas:
        raise ValueError("Se perdieron filas en la transformación")
    logger.info(f"Transformación completada: {len(limpias)} filas limpias")
    if not cuarentena.empty:
        logger.warning(f"{len(cuarentena)} filas en cuarentena")
        for motivo_txt, n in cuarentena["motivo"].value_counts().items():
            logger.warning(f"  {motivo_txt}: {n}")
    return limpias,cuarentena

def aggregate(limpias: pd.DataFrame) -> pd.DataFrame:
    """Resume las ventas limpias por día y país.

    Recibe: el DataFrame de ventas limpias.
    Devuelve: DataFrame con fecha, pais, n_ventas y total_usd (2 decimales).
    """

    diarias = (
        limpias.groupby(["fecha","pais"]).agg(
            n_ventas=("venta_id","count"),
            total_usd=("monto_usd","sum")
        )
        .reset_index()
    )

    diarias["total_usd"] = diarias["total_usd"].round(2)


    if diarias["n_ventas"].sum() != len(limpias):
        raise ValueError("El resumen diario no suma las mismas ventas que el detalle")

    logger.info(f"Agregacion completada: el resumen tiene un total de {len(diarias)} filas")

    return diarias 

def load(limpias:pd.DataFrame,
         diarias:pd.DataFrame,
         cuarentena:pd.DataFrame,
         engine:Engine,
         ruta_cuarentena:str
         )-> None:

    """Carga las ventas limpias y agregadas en SQLite y exporta la cuarentena.

        Usa if_exists="replace" en las tablas y sobrescribe el archivo de cuarentena
        (mode="w") porque cada ejecución reprocesa la foto completa de los datos.
        Así la canalización es idempotente: ejecutarla varias veces produce
        exactamente las mismas filas sin duplicados.

        Recibe:
            limpias: DataFrame de ventas válidas.
            diarias: DataFrame agregado por día y país.
            cuarentena: DataFrame de filas rechazadas con la columna motivo.
            engine: conexión SQLAlchemy a la base de destino.

        La fecha cuarentena significa la fecha de la ultia ejecucion que la aparto
    """
    with engine.begin() as conexion:
        limpias.to_sql("ventas_limpias",conexion,if_exists="replace",index=False)
        diarias.to_sql("ventas_diarias",conexion,if_exists="replace",index=False)

    cuarentena_new = cuarentena.copy()
    cuarentena_new["fecha_cuarentena"]= date.today().isoformat()
    cuarentena_new.to_csv(ruta_cuarentena,index=False,mode="w")

    logger.info(f"Cargadas {len(limpias)} filas en ventas_limpias")
    logger.info(f"Cargadas {len(diarias)} filas en ventas_diarias")
    logger.info(f"Cuarentena guardada en {ruta_cuarentena}: {len(cuarentena_new)} filas")

def validate (limpias:pd.DataFrame,diarias:pd.DataFrame,engine:Engine)->None: 
    """Comprueba que lo cargado en la base coincide con lo transformado.

    Valida conteos de filas en ventas_limpias y ventas_diarias, y que la suma
    de monto_usd en la base coincida con la del DataFrame dentro de un margen
    de 0.01 por posibles diferencias de punto flotante.

    Lanza: ValueError si alguna validación no coincide.
    """
    n_limpias_db =pd.read_sql("select COUNT(*) as n FROM ventas_limpias",engine)["n"].iloc[0]
    n_diarias_db = pd.read_sql("SELECT COUNT(*) as n FROM ventas_diarias",engine)["n"].iloc[0]
    total_usd_db = pd.read_sql("SELECT SUM(monto_usd) as n FROM ventas_limpias",engine)["n"].iloc[0]

    n_limpias_df = len(limpias)
    n_diarias_df = len(diarias)
    total_usd_df = limpias["monto_usd"].sum()

    if n_limpias_db != n_limpias_df: 
        raise ValueError (f"Total de filas distintas en ventas_limpias: base={n_limpias_db}, df={n_limpias_df}")
    if n_diarias_db != n_diarias_df:
        raise ValueError(f"Total de filas distintas en ventas_diarias: base={n_diarias_db}, df={n_diarias_df}")
    if abs(total_usd_df-total_usd_db) >= 0.01:
        raise ValueError(f"Total USD distinto en ventas_limpias: base={total_usd_db:.2f}, df={total_usd_df:.2f}")
    logger.info(
    f"Validación OK | ventas_limpias: {n_limpias_db} | "
    f"ventas_diarias: {n_diarias_db} | total_usd: {total_usd_db:.2f}"
    )


