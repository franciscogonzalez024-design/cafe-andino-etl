
import logging 

from pipeline_utils import extract_ventas,extract_tasas,transform,aggregate


logger=logging.getLogger(__name__)

def main():
    try:  
        logger.info("Inicio de canalizacion")

        ventas= extract_ventas("data/ventas_tienda.csv")
        tasas= extract_tasas(
            "https://api.frankfurter.dev/v2/rates", 
            ["MXN", "CRC", "COP"],
            "data/tasas_respaldo.csv")

        limpias,cuarentena = transform(ventas,tasas)
        diarias =aggregate(limpias)

        logger.info("Canalizacion completada")
    except Exception: 
        logger.exception("La canalizacion falló")
        raise

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        filename="pipeline.log",
    )
    main()