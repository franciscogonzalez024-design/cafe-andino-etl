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

    ventas=pd.read_csv(ruta,dtype=str,keep_default_na=False)

    logger.info(f"Cantidad de filas: {ventas.shape[0]}  "
                f"Cantidad de columnas: {ventas.shape[1]}"
                )

    return ventas 

def extract_tasas(url,monedas):
    """Obtiene las tasas de cada moneda a USD desde la API.

    Recibe: URL del endpoint /v2/rates y lista de monedas, ej. ["MXN", "CRC", "COP"].
    Devuelve: DataFrame con columnas moneda, usd_por_unidad, fecha_tasa, fuente.
              Incluye USD con tasa 1.0.
    Etapa 2: si la API falla, usar tasas_respaldo.csv y registrar un warning.
    """
    # 1. requests.get con params base=USD y quotes=monedas separadas por coma
    #    (pista: ",".join(monedas)) y timeout
    # 2. raise_for_status()
    # 3. pasar el JSON a DataFrame
    # 4. calcular usd_por_unidad = 1 / rate
    # 5. renombrar y quedarte con las columnas del contrato; agregar fuente = "api"
    # 6. agregar la fila de USD
    # 7. logger.info con cada moneda, su tasa y su fecha
    # 8. devolver el DataFrame

    quotes_str =",".join(monedas)
    respuesta = requests.get(url,params={"base":"USD","quotes":quotes_str},timeout=10)

    respuesta.raise_for_status()

    datos = respuesta.json()

    tasas=pd.DataFrame(datos)

    tasas["usd_por_unidad"]=1/tasas["rate"]

    tasas["fuente"]="api"

    tasas = tasas.rename(columns=
        {
            "date":"fecha_tasa",
            "quote":"moneda"
        }
        )

    tasas = tasas[["moneda", "usd_por_unidad", "fecha_tasa", "fuente"]]


    fila_usd = pd.DataFrame(
            [["USD", 1.0, None, "fija"]],
            columns=["moneda", "usd_por_unidad", "fecha_tasa", "fuente"]
            )

    tasas = pd.concat([tasas, fila_usd], ignore_index=True)


    for cod_moneda,tasa,fecha in zip(tasas["moneda"],tasas["usd_por_unidad"],tasas["fecha_tasa"]):
        logger.info(f"Moneda:{cod_moneda:<4}| Tasa:{tasa:.6f}| Fecha:{fecha}")

    return tasas






