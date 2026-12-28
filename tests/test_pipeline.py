import pandas as pd 
import pytest
from pipeline_utils import     (_parsear_cantidad,
    _normalizar_moneda,
    _normalizar_pais,
    _parsear_fecha,
    _parsear_monto,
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