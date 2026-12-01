# tests/test_vigencia.py — Pruebas del cálculo de vigencia de pólizas
# Ejecutar: python tests/test_vigencia.py  (o con pytest si está instalado)

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.tools import parsear_fecha_sicas, poliza_vigente

HOY = date(2026, 11, 30)


def test_parsea_formatos_de_sicas():
    assert parsear_fecha_sicas("05/08/2026") == date(2026, 8, 5)          # dd/mm/aaaa
    assert parsear_fecha_sicas("05/08/2026 00:00:00") == date(2026, 8, 5)
    assert parsear_fecha_sicas("2026-08-05") == date(2026, 8, 5)          # ISO
    assert parsear_fecha_sicas("2026-08-05T00:00:00") == date(2026, 8, 5)
    assert parsear_fecha_sicas("/Date(1785888000000)/") == date(2026, 8, 5)  # JSON .NET


def test_fecha_invalida_o_vacia():
    assert parsear_fecha_sicas("") is None
    assert parsear_fecha_sicas(None) is None
    assert parsear_fecha_sicas("N/A") is None


def test_poliza_vencida_no_es_vigente():
    # Caso real del 30-nov: 9319AM01 vigente hasta 05/08/2026
    assert poliza_vigente("05/08/2026", HOY) is False


def test_polizas_futuras_son_vigentes():
    assert poliza_vigente("06/12/2026", HOY) is True
    assert poliza_vigente("05/08/2027", HOY) is True


def test_ultimo_dia_de_vigencia_cuenta_como_vigente():
    assert poliza_vigente("30/11/2026", HOY) is True


def test_sin_fecha_es_desconocida():
    assert poliza_vigente("", HOY) is None


if __name__ == "__main__":
    # Permite correr las pruebas sin pytest: python tests/test_vigencia.py
    pruebas = [f for n, f in list(globals().items()) if n.startswith("test_")]
    for prueba in pruebas:
        prueba()
        print(f"OK  {prueba.__name__}")
    print(f"\n{len(pruebas)} pruebas pasaron")
