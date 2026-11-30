# agent/providers/__init__.py — Proveedor de WhatsApp
# Generado por AgentKit

"""
El bot usa únicamente la API oficial de WhatsApp (Meta Cloud API).
La interfaz ProveedorWhatsApp (base.py) se conserva para aislar a main.py
de los detalles de Meta (firma del webhook, formato del payload, envío).
"""

from agent.providers.base import ProveedorWhatsApp


def obtener_proveedor() -> ProveedorWhatsApp:
    """Retorna el proveedor de WhatsApp (Meta Cloud API)."""
    from agent.providers.meta import ProveedorMeta
    return ProveedorMeta()
