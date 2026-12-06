# tests/test_menu.py — Pruebas del menú de acciones del saludo
# Ejecutar: python tests/test_menu.py  (o con pytest si está instalado)

import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)  # brain.py lee config/prompts.yaml con ruta relativa

from agent.brain import _cargar_system_prompt, obtener_menu_acciones
from agent.tools import TOOLS


def test_menu_existe_y_esta_numerado():
    menu = obtener_menu_acciones()
    lineas = [l for l in menu.splitlines() if l.strip()]
    assert len(lineas) == 3
    for i, linea in enumerate(lineas, start=1):
        assert linea.startswith(f"{i}. ")


def test_menu_se_inyecta_en_system_prompt():
    system = _cargar_system_prompt()
    assert "## Menú de acciones" in system
    assert obtener_menu_acciones() in system
    assert "## Saludo y menú de acciones" in system


def test_herramientas_del_menu_existen():
    # Cada opción del menú depende de una herramienta real del agente
    nombres = {t["name"] for t in TOOLS}
    for requerida in ("buscar_cliente", "obtener_polizas", "obtener_documento",
                      "obtener_formulario", "notificar_agente"):
        assert requerida in nombres


if __name__ == "__main__":
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_") and callable(fn):
            fn()
            print(f"OK  {nombre}")
