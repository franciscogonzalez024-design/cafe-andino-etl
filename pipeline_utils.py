import logging
import pandas as pd 
import requests 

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
         
        ventas=pd.read_csv(ruta,dtype=str,keep_default_na=False)

        logger.info(f"Cantidad de filas: {ventas.shape[0]}  "
                    f"Cantidad de columnas: {ventas.shape[1]}"
                    )
    except FileNotFoundError as e: 
         logger.error(f"Origen no disponible {e}")

    return ventas 

def _leer_respaldo(ruta,monedas):
    respaldo = pd.read_csv(ruta)
    respaldo = respaldo.rename(columns={"fecha_publicacion":"fecha_tasa"})
    respaldo ["fuente"] ="respaldo"
    respaldo = respaldo[respaldo["moneda"].isin(monedas)]
    return respaldo[["moneda", "usd_por_unidad", "fecha_tasa", "fuente"]]
def extract_tasas(url,monedas,ruta_respaldo):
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
    quotes_str =",".join(monedas)
    columnas_contrato=["moneda", "usd_por_unidad", "fecha_tasa", "fuente"]
    tasas = pd.DataFrame(columns=columnas_contrato)
    try:
        respuesta = requests.get(url,params={"base":"USD","quotes":quotes_str},timeout=10)
        respuesta.raise_for_status()
        datos = respuesta.json()

        if datos:
            tasas=pd.DataFrame(datos)

            tasas["usd_por_unidad"]=1/tasas["rate"]

            tasas["fuente"]="api"

            tasas = tasas.rename(columns=
                {
                    "date":"fecha_tasa",
                    "quote":"moneda"
                }
                )
            tasas = tasas[columnas_contrato]

        faltantes = set(monedas) - set(tasas["moneda"])
        if faltantes: 
                    logger.warning(f"Monedas no devueltas por la API {list(faltantes)}; buscando en respaldo")
                    df_faltantes = _leer_respaldo(ruta_respaldo,list(faltantes))
                    tasas = pd.concat([tasas,df_faltantes],ignore_index=True)

    except requests.HTTPError as e: 
            codigo = e.response.status_code
            if 400 <= codigo < 500:
                logger.error(f"La API rechazó la solicitud ({codigo}): {e.response.text}")
                raise
            logger.warning(f"Error del servidor de la API ({codigo}); se usa el respaldo")
            tasas = _leer_respaldo(ruta_respaldo, monedas)

    except (requests.Timeout, requests.ConnectionError) as e:
            logger.warning(f"API no disponible ({type(e).__name__}); se usa el respaldo")
            tasas = _leer_respaldo(ruta_respaldo, monedas)
 


    fila_usd = pd.DataFrame(
            [["USD", 1.0, None, "fija"]],
            columns=columnas_contrato
            )

    tasas = pd.concat([tasas, fila_usd], ignore_index=True)

    sin_tasa = set(monedas) - set(tasas["moneda"])
    if sin_tasa:
        raise ValueError(f"No hay tasa para {sorted(sin_tasa)} ni en la API ni en el respaldo")

    for cod_moneda,tasa,fecha,fuente in zip(tasas["moneda"],tasas["usd_por_unidad"],tasas["fecha_tasa"],tasas["fuente"]):
        logger.info(f"Moneda:{cod_moneda:<4}| Tasa:{tasa:.6f}| Fecha:{fecha or "-":<12} | Fuente:{fuente}")

    return tasas






