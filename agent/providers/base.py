# agent/providers/base.py — Clase base para proveedores de WhatsApp
# Generado por AgentKit

"""
Define la interfaz común que todos los proveedores de WhatsApp deben implementar.
Esto permite cambiar de proveedor sin modificar el resto del código.
"""

import os
import hmac
from abc import ABC, abstractmethod
from dataclasses import dataclass
from fastapi import Request


@dataclass
class MensajeEntrante:
    """Mensaje normalizado — mismo formato sin importar el proveedor."""
    telefono: str       # Número del remitente
    texto: str          # Contenido del mensaje
    mensaje_id: str     # ID único del mensaje
    es_propio: bool     # True si lo envió el agente (se ignora)


class ProveedorWhatsApp(ABC):
    """Interfaz que cada proveedor de WhatsApp debe implementar."""

    @abstractmethod
    async def parsear_webhook(self, request: Request) -> list[MensajeEntrante]:
        """Extrae y normaliza mensajes del payload del webhook."""
        ...

    @abstractmethod
    async def enviar_mensaje(self, telefono: str, mensaje: str) -> bool:
        """Envía un mensaje de texto. Retorna True si fue exitoso."""
        ...

    async def validar_webhook(self, request: Request) -> dict | int | str | None:
        """Verificación GET del webhook (solo Meta la requiere). Retorna respuesta o None."""
        return None

    def secretos_requeridos(self) -> list[str]:
        """
        Variables de entorno sin las cuales el webhook queda sin autenticar.
        main.py se niega a arrancar en producción si falta alguna (fail-closed).
        """
        return ["WEBHOOK_SECRET"]

    async def webhook_autorizado(self, request: Request) -> bool:
        """
        Verifica que el POST del webhook viene del proveedor y no de un tercero.
        Por defecto usa un secreto compartido (WEBHOOK_SECRET) en el header
        X-Webhook-Secret o en ?secret=...; si no está configurado, se omite.
        Meta sobreescribe este método para validar su firma HMAC.
        """
        secreto = os.getenv("WEBHOOK_SECRET", "")
        if not secreto:
            return True  # no configurado → no se aplica
        provisto = request.headers.get("X-Webhook-Secret") or request.query_params.get("secret", "")
        return hmac.compare_digest(provisto, secreto)
