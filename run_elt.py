import logging
from elt_utils import load_raw,transform_elt,validate_elt
from sqlalchemy import create_engine 
from pipeline_utils import extract_ventas,extract_tasas


logger=logging.getLogger(__name__)

def main (): 
    try: 
        logger.info(f"Inicio de la canalizacion")
        engine = create_engine("sqlite:///ventas.db")
        ventas= extract_ventas("data/ventas_tienda.csv")
        tasas= extract_tasas(
                    "https://api.frankfurter.dev/v2/rates", 
                    ["MXN", "CRC", "COP"],
                    "data/tasas_respaldo.csv")
        load_raw(ventas,tasas,engine)
        transform_elt(engine,"sql/transform_elt.sql")
        validate_elt(engine)
        logger.info(f"Canalizacion completa")
    except Exception:
        logger.exception("La canalizacion falló")
        raise




if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        filename="pipeline_elt.log",
    )
    main()
