import pandas as pd 
import pytest
from sqlalchemy import create_engine
from pipeline_utils import     (_parsear_cantidad,
    _normalizar_moneda,
    _normalizar_pais,
    _parsear_fecha,
    _parsear_monto,
    transform,
    aggregate,
    validate,
    load
)

def test_normalizar_pais():
    entrada = pd.Series(["COSTA RICA ", "mexico","USA","Chitre","",None])
    resultado =_normalizar_pais(entrada)

    assert resultado.iloc[0] == "CR"
    assert resultado.iloc[1] == "MX"
    assert resultado.iloc[2] == "US"
    assert pd.isna(resultado.iloc[3])
    assert pd.isna(resultado.iloc[4])
    assert pd.isna(resultado.iloc[5])

def test_normalizar_moneda_casos():
    monedas = pd.Series(["colones", "$", "$", "BTC",""])
    paises = pd.Series(["CR", "MX", None, "US","CR"])
    resultado = _normalizar_moneda(monedas, paises)

    assert resultado.iloc[0] == "CRC"
    assert resultado.iloc[1] == "MXN"
    assert pd.isna(resultado.iloc[2])  
    assert pd.isna(resultado.iloc[3])  
    assert resultado.iloc[4] == "CRC"


def test_parsear_fecha_por_pais():
    fechas = pd.Series(["03/11/2026", "11/03/2026"])
    paises = pd.Series(["CR", "US"])
    resultado = _parsear_fecha(fechas, paises)

    fecha_esperada = pd.Timestamp("2026-11-03")
    assert resultado.iloc[0] == fecha_esperada
    assert resultado.iloc[1] == fecha_esperada


def test_parsear_monto_por_moneda():
    montos = pd.Series(["1.041.520", "$99.999", "MX$1,234.50", "N/A"])
    monedas = pd.Series(["COP", "COP", "MXN", "USD"])
    resultado, _ = _parsear_monto(montos, monedas)

    assert resultado.iloc[0] == pytest.approx(1041520.0)
    assert resultado.iloc[1] == pytest.approx(99999.0)
    assert resultado.iloc[2] == pytest.approx(1234.5)
    assert pd.isna(resultado.iloc[3]) 


def test_parsear_cantidad_casos():
    entrada = pd.Series(["3", "0", "abc"])
    resultado = _parsear_cantidad(entrada)

    assert resultado.iloc[0] == 3
    assert resultado.iloc[1] == 0
    assert pd.isna(resultado.iloc[2])


@pytest.fixture
def tasas():
    return pd.DataFrame({
        "moneda": ["USD", "MXN", "CRC", "COP"],
        "usd_por_unidad": [1.0, 0.05, 0.002, 0.00025],
        "fecha_tasa": [None, "2026-11-30", "2026-11-30", "2026-11-30"],
        "fuente": ["fija", "test", "test", "test"],
    })

@pytest.fixture
def ventas_crudas():
    filas = [
        # válidas (4: una por cada país/moneda)
        {"venta_id": "V_OK_CR", "fecha": "03/11/2026", "pais": "Costa Rica", "producto": "Café",
         "categoria": "Café", "cantidad": "2", "monto": "₡5,000", "moneda": "colones"},
        {"venta_id": "V_OK_US", "fecha": "11/03/2026", "pais": "USA", "producto": "Termo",
         "categoria": "Accesorios", "cantidad": "1", "monto": "US$ 24.00", "moneda": "USD"},
        {"venta_id": "V_OK_MX", "fecha": "2026-11-05", "pais": "méxico", "producto": "Molinillo",
         "categoria": "Equipo", "cantidad": "1", "monto": "MX$1,200.00", "moneda": "mxn"},
        {"venta_id": "V_OK_CO", "fecha": "10-11-2026", "pais": "Colombia", "producto": "Prensa",
         "categoria": "Equipo", "cantidad": "3", "monto": "100.000", "moneda": "COP"},

        # duplicada exacta (1)
        {"venta_id": "V_OK_CR", "fecha": "03/11/2026", "pais": "Costa Rica", "producto": "Café",
         "categoria": "Café", "cantidad": "2", "monto": "₡5,000", "moneda": "colones"},

        # problemas (6: uno por cada motivo de cuarentena)
        {"venta_id": "V_CANT_0", "fecha": "2026-11-05", "pais": "MX", "producto": "Taza",
         "categoria": "Accesorios", "cantidad": "0", "monto": "MX$145.60", "moneda": "mxn"},
        {"venta_id": "V_BTC", "fecha": "12/11/2026", "pais": "USA", "producto": "Filtro",
         "categoria": "Accesorios", "cantidad": "1", "monto": "0.001", "moneda": "BTC"},
        {"venta_id": "V_FECHA_VACIA", "fecha": "", "pais": "COSTA RICA ", "producto": "Café",
         "categoria": "Café", "cantidad": "1", "monto": "3,000", "moneda": "CRC"},
        {"venta_id": "V_PAIS_INV", "fecha": "14/11/2026", "pais": "Narnia", "producto": "Té",
         "categoria": "Bebida", "cantidad": "1", "monto": "10.00", "moneda": "USD"},
        {"venta_id": "V_MONTO_BAD", "fecha": "15-11-2026", "pais": "Colombia", "producto": "Taza",
         "categoria": "Accesorios", "cantidad": "1", "monto": "N/A", "moneda": "COP"},
        {"venta_id": "V_ATIPICO", "fecha": "11/16/2026", "pais": "USA", "producto": "Máquina",
        "categoria": "Equipo", "cantidad": "1", "monto": "US$ 9,999.99", "moneda": "USD"},
    ]
    return pd.DataFrame(filas)

def test_transform_devuelve_dataframes(ventas_crudas, tasas):
    limpias, cuarentena = transform(ventas_crudas, tasas)
    assert isinstance(limpias, pd.DataFrame)
    assert isinstance(cuarentena, pd.DataFrame)

def test_cantidad_cero_va_a_cuarentena(ventas_crudas, tasas):
    limpias, cuarentena = transform(ventas_crudas, tasas)
    motivos = cuarentena.set_index("venta_id")["motivo"]

    assert "V_CANT_0" not in limpias["venta_id"].values
    assert motivos["V_CANT_0"] == "cantidad inválida"

@pytest.mark.parametrize(
    "venta_id, motivo_esperado",
    [
        ("V_CANT_0", "cantidad inválida"),
        ("V_BTC", "moneda no reconocida"),
        ("V_FECHA_VACIA", "fecha faltante"),
        ("V_PAIS_INV", "pais no reconocido"),
        ("V_MONTO_BAD", "monto no interpretable"),
        ("V_ATIPICO", "monto atípico"),
    ],
)
def test_transform_motivos_cuarentena(ventas_crudas, tasas, venta_id, motivo_esperado):
    _, cuarentena = transform(ventas_crudas, tasas)
    motivos = cuarentena.set_index("venta_id")["motivo"]

    assert venta_id in motivos.index
    assert motivos[venta_id] == motivo_esperado


def test_transform_reglas_readme(ventas_crudas, tasas):
    limpias, _ = transform(ventas_crudas, tasas)

    assert (limpias["cantidad"] > 0).all()
    assert (limpias["monto_usd"] <= 5000).all()
    assert set(limpias["moneda"]).issubset({"CRC", "MXN", "COP", "USD"})


def test_transform_cuadra_conteo_filas(ventas_crudas, tasas):
    limpias, cuarentena = transform(ventas_crudas, tasas)

    # +1 por la fila duplicada exacta de V_OK_CR
    assert len(limpias) + len(cuarentena) + 1 == len(ventas_crudas)


def test_transform_conversion_monto_usd(ventas_crudas, tasas):
    limpias, _ = transform(ventas_crudas, tasas)
    montos = limpias.set_index("venta_id")["monto_usd"]

    assert montos["V_OK_CR"] == pytest.approx(10.0)   # 5,000 CRC * 0.002
    assert montos["V_OK_US"] == pytest.approx(24.0)   # 24.00 USD * 1.0
    assert montos["V_OK_MX"] == pytest.approx(60.0)   # 1,200.00 MXN * 0.05
    assert montos["V_OK_CO"] == pytest.approx(25.0)   # 100,000 COP * 0.00025

@pytest.fixture
def resultado(ventas_crudas, tasas):
    limpias, cuarentena = transform(ventas_crudas, tasas)
    diarias = aggregate(limpias)
    return limpias, diarias, cuarentena


@pytest.fixture
def engine(tmp_path):
    return create_engine(f"sqlite:///{tmp_path / 'test.db'}")


@pytest.fixture
def ruta_cuarentena(tmp_path):
    return tmp_path / "cuarentena.csv"


def test_load_es_idempotente(resultado, engine, ruta_cuarentena):
    limpias, diarias, cuarentena = resultado

    load(limpias, diarias, cuarentena, engine, ruta_cuarentena)
    n_limpias_1 = pd.read_sql("SELECT COUNT(*) AS n FROM ventas_limpias", engine)["n"].iloc[0]
    n_diarias_1 = pd.read_sql("SELECT COUNT(*) AS n FROM ventas_diarias", engine)["n"].iloc[0]

    load(limpias, diarias, cuarentena, engine, ruta_cuarentena)  # segunda carga
    n_limpias_2 = pd.read_sql("SELECT COUNT(*) AS n FROM ventas_limpias", engine)["n"].iloc[0]
    n_diarias_2 = pd.read_sql("SELECT COUNT(*) AS n FROM ventas_diarias", engine)["n"].iloc[0]

    assert n_limpias_1 == len(limpias)
    assert n_limpias_2 == n_limpias_1
    assert n_diarias_1 == len(diarias)
    assert n_diarias_2 == n_diarias_1


def test_validate_pasa_con_datos_correctos(resultado, engine, ruta_cuarentena):
    limpias, diarias, cuarentena = resultado
    load(limpias, diarias, cuarentena, engine, ruta_cuarentena)

    validate(limpias, diarias, engine)


def test_validate_falla_si_datos_no_coinciden(resultado, engine, ruta_cuarentena):
    limpias, diarias, cuarentena = resultado
    load(limpias, diarias, cuarentena, engine, ruta_cuarentena)

    with pytest.raises(ValueError):
        validate(limpias.iloc[:-1], diarias, engine)

    with pytest.raises(ValueError):
        validate(limpias, diarias.head(1), engine)


def test_load_cuarentena_csv_tras_dos_cargas(resultado, engine, ruta_cuarentena):
    limpias, diarias, cuarentena = resultado

    load(limpias, diarias, cuarentena, engine, ruta_cuarentena)
    load(limpias, diarias, cuarentena, engine, ruta_cuarentena)

    assert ruta_cuarentena.exists()
    df_cuarentena = pd.read_csv(ruta_cuarentena)

    assert len(df_cuarentena) == 6
    assert "fecha_cuarentena" in df_cuarentena.columns
