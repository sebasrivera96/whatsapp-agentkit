# agent/providers/meta.py — Adaptador para Meta WhatsApp Cloud API
# Generado por AgentKit

import os
import hmac
import hashlib
import logging
import httpx
from fastapi import Request, HTTPException
from agent.providers.base import ProveedorWhatsApp, MensajeEntrante

logger = logging.getLogger("agentkit")

# Límite de caracteres de un mensaje de texto en la Cloud API
_MAX_TEXTO = 4096


def normalizar_numero_mx(telefono: str) -> str:
    """
    Meta entrega los números mexicanos con el "1" legado (521 + 10 dígitos),
    pero al ENVIAR rechaza ese formato: hay que mandar 52 + 10 dígitos.
    """
    numero = telefono.replace("+", "").strip()
    if numero.startswith("521") and len(numero) == 13:
        return "52" + numero[3:]
    return numero


# Eventos que llegan como mensaje pero no esperan respuesta
_TIPOS_SIN_RESPUESTA = {"reaction", "system", "ephemeral", "request_welcome"}

# Tipos de documento que la Cloud API acepta (límite: 100 MB por archivo)
_TIPOS_DOCUMENTO = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain",
}


def tipo_mime_documento(nombre: str) -> str | None:
    """Tipo MIME según la extensión, o None si WhatsApp no lo acepta como documento."""
    ext = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    return _TIPOS_DOCUMENTO.get(ext)


def _partir_texto(texto: str, limite: int = _MAX_TEXTO) -> list[str]:
    """Divide un texto largo en partes que respeten el límite de Meta, cortando en saltos de línea."""
    partes = []
    while len(texto) > limite:
        corte = texto.rfind("\n", 0, limite)
        if corte <= 0:
            corte = limite
        partes.append(texto[:corte])
        texto = texto[corte:].lstrip("\n")
    if texto:
        partes.append(texto)
    return partes


class ProveedorMeta(ProveedorWhatsApp):
    """Proveedor de WhatsApp usando la API oficial de Meta (Cloud API)."""

    def __init__(self):
        self.access_token = os.getenv("META_ACCESS_TOKEN")
        self.phone_number_id = os.getenv("META_PHONE_NUMBER_ID")
        self.verify_token = os.getenv("META_VERIFY_TOKEN", "agentkit-verify")
        # App Secret (App Settings → Basic): firma cada webhook con X-Hub-Signature-256
        self.app_secret = os.getenv("META_APP_SECRET", "")
        self.api_version = os.getenv("META_API_VERSION", "v21.0")

    async def validar_webhook(self, request: Request) -> dict | int | None:
        """Meta requiere verificación GET con hub.verify_token."""
        params = request.query_params
        mode = params.get("hub.mode")
        if mode is None:
            return None  # no es una verificación de Meta (p. ej. health check)
        token = params.get("hub.verify_token", "")
        challenge = params.get("hub.challenge", "")
        if mode == "subscribe" and hmac.compare_digest(token, self.verify_token):
            # Meta espera el challenge tal cual, en texto plano
            return challenge
        logger.warning("Verificación de webhook de Meta rechazada: verify token no coincide")
        raise HTTPException(status_code=403, detail="Forbidden")

    def secretos_requeridos(self) -> list[str]:
        """Sin META_APP_SECRET no se valida la firma; sin META_VERIFY_TOKEN se usaría el valor por defecto."""
        return ["META_APP_SECRET", "META_VERIFY_TOKEN"]

    async def webhook_autorizado(self, request: Request) -> bool:
        """Valida la firma HMAC-SHA256 (X-Hub-Signature-256) que Meta agrega a cada webhook."""
        if not self.app_secret:
            logger.warning("META_APP_SECRET no configurado — firma del webhook NO verificada")
            return True
        firma = request.headers.get("X-Hub-Signature-256", "")
        body = await request.body()
        esperada = "sha256=" + hmac.new(self.app_secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(firma, esperada)

    async def parsear_webhook(self, request: Request) -> list[MensajeEntrante]:
        """
        Parsea el payload anidado de Meta Cloud API. Los mensajes que no son de texto
        (audio, foto, archivo...) salen con texto vacío y su tipo, para poder contestarlos.
        """
        body = await request.json()
        mensajes = []
        for entry in body.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for msg in value.get("messages", []):
                    tipo = msg.get("type")
                    if tipo == "text":
                        texto = msg.get("text", {}).get("body", "")
                    elif tipo == "button":
                        texto = msg.get("button", {}).get("text", "")
                    elif tipo == "interactive":
                        interactivo = msg.get("interactive", {})
                        respuesta = interactivo.get("button_reply") or interactivo.get("list_reply") or {}
                        texto = respuesta.get("title", "")
                    elif tipo in _TIPOS_SIN_RESPUESTA:
                        continue
                    else:
                        texto = ""
                    mensajes.append(MensajeEntrante(
                        telefono=msg.get("from", ""),
                        texto=texto,
                        mensaje_id=msg.get("id", ""),
                        tipo=tipo or "",
                    ))
        return mensajes

    async def parsear_fallos_entrega(self, request: Request) -> list[str]:
        """
        IDs de mensajes con status 'failed'. Meta responde 200 al enviar y avisa del
        fallo después (p. ej. 131047: fuera de la ventana de 24 h).
        """
        body = await request.json()
        fallidos = []
        for entry in body.get("entry", []):
            for change in entry.get("changes", []):
                for st in change.get("value", {}).get("statuses", []):
                    if st.get("status") == "failed":
                        codigos = [e.get("code") for e in st.get("errors", [])]
                        logger.error(f"Meta no entregó el mensaje {st.get('id')}: códigos {codigos}")
                        fallidos.append(st.get("id", ""))
        return fallidos

    async def enviar_aviso_asesor(self, telefono: str, cliente: str, detalle: str) -> str | None:
        """
        Avisa al asesor. Con META_PLANTILLA_ASESOR usa esa plantilla, que se entrega aunque
        el asesor no haya escrito en 24 h; sin ella manda texto, que solo llega dentro de la ventana.
        La plantilla lleva dos parámetros: {{1}} teléfono del cliente y {{2}} detalle.
        """
        if not self.access_token or not self.phone_number_id:
            logger.warning("META_ACCESS_TOKEN o META_PHONE_NUMBER_ID no configurados")
            return None
        payload = {"messaging_product": "whatsapp", "to": normalizar_numero_mx(telefono)}
        plantilla = os.getenv("META_PLANTILLA_ASESOR", "")
        if plantilla:
            # Los parámetros no admiten saltos de línea ni espacios repetidos (error 131009)
            parametros = [cliente, " ".join(detalle.split())[:900]]
            payload["type"] = "template"
            payload["template"] = {
                "name": plantilla,
                "language": {"code": os.getenv("META_PLANTILLA_IDIOMA") or "es_MX"},
                "components": [{
                    "type": "body",
                    "parameters": [{"type": "text", "text": p} for p in parametros],
                }],
            }
        else:
            payload["type"] = "text"
            payload["text"] = {"body": f"📞 Cliente: {cliente}\n{detalle}"[:_MAX_TEXTO]}
        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, json=payload, headers={"Authorization": f"Bearer {self.access_token}"})
        if r.status_code != 200:
            logger.error(f"Error Meta al avisar al asesor: {r.status_code} — {r.text}")
            return None
        return r.json()["messages"][0]["id"]

    async def enviar_mensaje(self, telefono: str, mensaje: str) -> bool:
        """Envía mensaje via Meta WhatsApp Cloud API."""
        if not self.access_token or not self.phone_number_id:
            logger.warning("META_ACCESS_TOKEN o META_PHONE_NUMBER_ID no configurados")
            return False
        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        destino = normalizar_numero_mx(telefono)
        exito = True
        # timeout explícito: un cuelgue de Meta no debe bloquear el handler del webhook
        async with httpx.AsyncClient(timeout=10) as client:
            for parte in _partir_texto(mensaje):
                payload = {
                    "messaging_product": "whatsapp",
                    "to": destino,
                    "type": "text",
                    "text": {"body": parte},
                }
                r = await client.post(url, json=payload, headers=headers)
                # Un 200 solo significa "aceptado", no "entregado" (ver statuses en el webhook)
                if r.status_code != 200:
                    logger.error(f"Error Meta API: {r.status_code} — {r.text}")
                    exito = False
                    break
        return exito

    async def enviar_documento(self, telefono: str, contenido: bytes, nombre: str, caption: str = "") -> bool:
        """
        Sube el archivo a Meta (POST /<PHONE_ID>/media) y lo envía como documento.
        Subirlo nosotros evita que Meta tenga que descargarlo de SICAS por su cuenta.
        """
        if not self.access_token or not self.phone_number_id:
            logger.warning("META_ACCESS_TOKEN o META_PHONE_NUMBER_ID no configurados")
            return False
        tipo_mime = tipo_mime_documento(nombre)
        if not tipo_mime:
            logger.warning(f"Tipo de archivo no admitido por WhatsApp como documento: {nombre}")
            return False

        base = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}"
        auth = {"Authorization": f"Bearer {self.access_token}"}
        async with httpx.AsyncClient(timeout=60) as client:
            # 1) Subir el archivo; Meta devuelve un media_id válido por 30 días
            r = await client.post(
                f"{base}/media",
                headers=auth,
                data={"messaging_product": "whatsapp", "type": tipo_mime},
                files={"file": (nombre, contenido, tipo_mime)},
            )
            media_id = r.json().get("id") if r.status_code == 200 else None
            if not media_id:
                logger.error(f"Error Meta al subir documento: {r.status_code} — {r.text}")
                return False

            # 2) Enviar el documento al cliente
            documento = {"id": media_id, "filename": nombre}
            if caption:
                documento["caption"] = caption[:1024]
            payload = {
                "messaging_product": "whatsapp",
                "to": normalizar_numero_mx(telefono),
                "type": "document",
                "document": documento,
            }
            r = await client.post(f"{base}/messages", json=payload, headers=auth)
            if r.status_code != 200:
                logger.error(f"Error Meta al enviar documento: {r.status_code} — {r.text}")
                return False
        return True
