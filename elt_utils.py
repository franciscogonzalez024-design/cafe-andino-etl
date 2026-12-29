import logging
from pathlib import Path
from sqlalchemy import text


logger = logging.getLogger(__name__)

def load_raw (ventas,tasas,engine):
    with engine.begin() as conexion:
        ventas.to_sql("ventas_crudas",conexion, if_exists="replace",index=False)
        tasas.to_sql("tasas",conexion,if_exists="replace",index=False)
        logger.info(f"Cargadas {len(ventas)} filas en ventas_crudas y {len(tasas)} en tasas")

def transform_elt(engine, ruta_sql):
    """Ejecuta el script SQL de transformación ELT sobre SQLite y registra conteos."""
    script_path = Path(ruta_sql)
    if not script_path.exists():
        raise FileNotFoundError(f"No se encontró el script SQL en: {script_path}")

    script = script_path.read_text(encoding="utf-8")

    # El script controla su propia transacción con BEGIN/COMMIT
    with engine.connect() as conexion:
        conexion.connection.executescript(script)
        n_limpias = conexion.execute(text("SELECT COUNT(*) FROM ventas_limpias_elt")).scalar()
        n_cuarentena = conexion.execute(text("SELECT COUNT(*) FROM cuarentena_elt")).scalar()
        n_diarias = conexion.execute(text("SELECT COUNT(*) FROM ventas_diarias_elt")).scalar()

    logger.info(
        f"Transformación ELT completada: "
        f"{n_limpias} limpias, {n_cuarentena} en cuarentena, {n_diarias} filas diarias"
    )

def validate_elt(engine):
        """Valida la consistencia de conteos entre las tablas generadas por el ELT."""
        consulta = text("""
            SELECT
                (SELECT COUNT(*) FROM ventas_crudas)          AS crudas,
                (SELECT COUNT(*) FROM ventas_procesadas_elt)  AS sin_duplicados,
                (SELECT COUNT(*) FROM ventas_limpias_elt)     AS limpias,
                (SELECT COUNT(*) FROM cuarentena_elt)         AS cuarentena,
                (SELECT SUM(n_ventas) FROM ventas_diarias_elt) AS en_diarias
        """)

        with engine.connect() as conexion:
            fila = conexion.execute(consulta).mappings().one()

        if fila["limpias"] + fila["cuarentena"] != fila["sin_duplicados"]:
            raise ValueError(
                f"Descuadre en procesadas: limpias ({fila['limpias']}) + "
                f"cuarentena ({fila['cuarentena']}) != sin_duplicados ({fila['sin_duplicados']})"
            )

        if fila["en_diarias"] != fila["limpias"]:
            raise ValueError(
                f"Descuadre en diarias: en_diarias ({fila['en_diarias']}) != limpias ({fila['limpias']})"
            )
        duplicados = fila["crudas"] - fila["sin_duplicados"]
        logger.info(
            f"Validación ELT correcta: crudas={fila['crudas']}, "
            f"duplicados={duplicados}, "
            f"sin_duplicados={fila['sin_duplicados']}, limpias={fila['limpias']}, "
            f"cuarentena={fila['cuarentena']}, en_diarias={fila['en_diarias']}"
        )
