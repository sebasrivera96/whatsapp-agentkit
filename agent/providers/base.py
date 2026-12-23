# agent/providers/base.py — Clase base para proveedores de WhatsApp
# Generado por AgentKit

"""
Define la interfaz común que todos los proveedores de WhatsApp deben implementar.
Esto permite cambiar de proveedor sin modificar el resto del código.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from fastapi import Request


@dataclass
class MensajeEntrante:
    """Mensaje normalizado — mismo formato sin importar el proveedor."""
    telefono: str       # Número del remitente
    texto: str          # Contenido del mensaje ("" si no es de texto)
    mensaje_id: str     # ID único del mensaje
    tipo: str = "text"  # "text", "audio", "image", "document"...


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

    async def enviar_documento(self, telefono: str, contenido: bytes, nombre: str, caption: str = "") -> bool:
        """
        Envía un archivo como documento adjunto. Retorna True si fue exitoso.
        Por defecto no está soportado: el llamador debe mandar el enlace como respaldo.
        """
        return False

    async def enviar_aviso_asesor(self, telefono: str, cliente: str, detalle: str) -> str | None:
        """Avisa al asesor que un cliente lo necesita. Retorna el ID del mensaje o None si falló."""
        return None

    async def parsear_fallos_entrega(self, request: Request) -> list[str]:
        """IDs de mensajes que el proveedor aceptó pero después no pudo entregar."""
        return []

    async def validar_webhook(self, request: Request) -> dict | int | str | None:
        """Verificación GET del webhook. Retorna la respuesta o None si no aplica."""
        return None

    @abstractmethod
    def secretos_requeridos(self) -> list[str]:
        """
        Variables de entorno sin las cuales el webhook queda sin autenticar.
        main.py se niega a arrancar en producción si falta alguna (fail-closed).
        """
        ...

    @abstractmethod
    async def webhook_autorizado(self, request: Request) -> bool:
        """Verifica que el POST del webhook viene del proveedor y no de un tercero."""
        ...
