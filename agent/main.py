# agent/main.py — Servidor FastAPI + Webhook de WhatsApp
# Integrado con SICAS CRM via ConversationManager

"""
Servidor principal del agente de WhatsApp de Gonzalez Loredo Asesoría Patrimonial.
Usa la API oficial de WhatsApp (Meta Cloud API) a través de agent/providers/meta.py.
La IA usa tool-use para consultar pólizas en SICAS y escalar a asesores cuando sea necesario.
"""

import os
import hmac
import time
import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv

from agent.brain import generar_respuesta, _cargar_mensaje
from agent.memory import inicializar_db
from agent.conversation_manager import ConversationManager
from agent.providers import obtener_proveedor
from agent.session_monitor import session_monitor_loop

load_dotenv()

# Lista blanca de números autorizados (código de país, sin +)
NUMEROS_AUTORIZADOS = {
    "528111828879",
    "17378889040",
    "5218117403058", # Sofia Lopez
    # "528117403058",
    # "5218117403058",
    # "14253709886",
    "528181764764",
    "5218181764764",
    "5218111828879",
}

# Configuración de logging
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
log_level = logging.DEBUG if ENVIRONMENT == "development" else logging.INFO
logging.basicConfig(level=log_level)
# httpx registra la URL completa de cada petición, y SICAS recibe usuario y
# contraseña en la query string: silenciarlo evita filtrar credenciales a los logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("agentkit")


class _SinQueryString(logging.Filter):
    """
    Quita la query string de las líneas de acceso de uvicorn.
    Meta verifica el webhook con GET /webhook?hub.verify_token=..., y uvicorn
    registraría el token en texto plano (así se filtró a Log Analytics el 26-nov).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn.access usa args = (cliente, método, ruta, versión HTTP, estado)
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = args[:2] + (args[2].split("?", 1)[0] + "?<omitido>",) + args[3:]
        return True


# uvicorn configura sus loggers antes de importar la app, así que el filtro se conserva
logging.getLogger("uvicorn.access").addFilter(_SinQueryString())

# Proveedor de WhatsApp
proveedor = obtener_proveedor()
PORT = int(os.getenv("PORT", 8000))

# Número del asesor para notificaciones de escalación
AGENT_WHATSAPP_NUMBER = os.getenv("AGENT_WHATSAPP_NUMBER", "")

# El origen del webhook se verifica con la firma X-Hub-Signature-256
# (proveedor.webhook_autorizado, usa META_APP_SECRET).
#
# Fail-closed (S1): en producción no se permite arrancar si faltan los secretos
# que autentican el webhook. Sin esto, un despliegue sin la variable quedaría
# con el webhook abierto sin que nadie se diera cuenta.
if ENVIRONMENT == "production":
    _faltantes = [v for v in proveedor.secretos_requeridos() if not os.getenv(v)]
    if _faltantes:
        raise RuntimeError(
            f"Faltan {', '.join(_faltantes)} con ENVIRONMENT=production "
            f"(proveedor {proveedor.__class__.__name__}). Defínelas en las variables "
            "de entorno antes de arrancar (ver S1 en CODE_REVIEW.md)."
        )

# URLs de formularios PDF
# Si PUBLIC_URL está configurado, las rutas /forms/* se convierten en URLs absolutas.
# En desarrollo: http://localhost:8000/forms/...
# En Railway: https://tu-app.up.railway.app/forms/...
_PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000").rstrip("/")
FORM_URLS = {
    "axa": {
        "reembolso":           f"{_PUBLIC_URL}/forms/AXA/solicitud_siniestros.pdf",
        "procedimiento_medico": f"{_PUBLIC_URL}/forms/AXA/solicitud_siniestros.pdf",
        "informe_medico":      f"{_PUBLIC_URL}/forms/AXA/informe_medico.pdf",
    },
    "seguros_monterrey": {
        "reembolso":               f"{_PUBLIC_URL}/forms/seguros_monterrey/solicitud_reembolso.pdf",
        "informe_medico":          f"{_PUBLIC_URL}/forms/seguros_monterrey/informe_medico.pdf",
        "aviso_accidente":         f"{_PUBLIC_URL}/forms/seguros_monterrey/aviso_accidente.pdf",
        "consentimiento_informado": f"{_PUBLIC_URL}/forms/seguros_monterrey/Consentimiento Informado_SMTNYL.pdf",
        "declaracion_veracidad":   f"{_PUBLIC_URL}/forms/seguros_monterrey/fomato-declaracion-de-veracidad.pdf",
    },
    "mapfre": {
        "reembolso":           f"{_PUBLIC_URL}/forms/Mapfre/solicitud_reembolso.pdf",
        "procedimiento_medico": f"{_PUBLIC_URL}/forms/Mapfre/solicitud_programacion.pdf",
        "informe_medico":      f"{_PUBLIC_URL}/forms/Mapfre/informe_medico.pdf",
        "aviso_accidente":     f"{_PUBLIC_URL}/forms/Mapfre/aviso_accidente.pdf",
        "kyc_siniestro":       f"{_PUBLIC_URL}/forms/Mapfre/kyc_siniestro.pdf",
    },
}

# ── Dedup de mensajes entrantes por ID ───────────────────────────────────────
# Meta reintenta el webhook si no respondemos rápido; sin esto, un mismo
# mensaje del cliente podría procesarse (y contestarse) dos veces.
_ids_procesados: dict[str, float] = {}
_IDS_TTL = 3600


def _ya_procesado(mensaje_id: str) -> bool:
    """Retorna True si el mensaje ya se procesó; si no, lo registra."""
    if not mensaje_id:
        return False
    ahora = time.time()
    for k in [k for k, ts in _ids_procesados.items() if ahora - ts > _IDS_TTL]:
        del _ids_procesados[k]
    if mensaje_id in _ids_procesados:
        return True
    _ids_procesados[mensaje_id] = ahora
    return False


# Mensaje cuando el bot está pausado (esperando asesor)
PAUSED_MSG = (
    "Su asesor ha sido notificado y estará con usted en breve. "
    "Si tiene alguna urgencia médica, contacte directamente a su aseguradora."
)

# Respuesta a audios, fotos, archivos, etc.: el bot solo entiende texto
NO_TEXTO_MSG = (
    "Por ahora solo puedo leer mensajes de texto, así que no pude revisar lo que envió. "
    "¿Me podría escribir en qué le puedo ayudar?"
)
# Un álbum llega como varios mensajes: se contesta una sola vez por minuto
_avisos_no_texto: dict[str, float] = {}
_NO_TEXTO_INTERVALO = 60

# Cuando el aviso al asesor no se pudo entregar: no prometer que lo van a contactar
AVISO_FALLIDO_MSG = (
    "Lamento informarle que no pude avisar a su asesor. "
    "Por favor comuníquese directamente con su asesor. "
    "Si tiene una urgencia médica, contacte directamente a su aseguradora."
)
# Avisos enviados al asesor: ID del mensaje → (teléfono del cliente, hora)
_avisos_asesor: dict[str, tuple[str, float]] = {}
_AVISOS_TTL = 86400

# Gestor de conversaciones en memoria (un estado por número de teléfono)
conversation_manager = ConversationManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Inicializa recursos al arrancar el servidor."""
    await inicializar_db()
    logger.info("Base de datos inicializada")
    logger.info(f"Servidor AgentKit corriendo en puerto {PORT}")
    logger.info(f"Proveedor de WhatsApp: {proveedor.__class__.__name__}")
    sicas_url = os.getenv("SICAS_API_URL", "(no configurado)")
    logger.info(f"SICAS API: {sicas_url}")

    # Iniciar monitor de sesiones (timeouts por inactividad)
    warning_msg = _cargar_mensaje(
        "timeout_warning_message",
        "¿Sigue ahí? Esta sesión se cerrará en 2.5 minutos si no recibimos respuesta.",
    )
    close_msg = _cargar_mensaje(
        "timeout_close_message",
        "La sesión ha sido cerrada por inactividad. Si necesita más ayuda, envíenos un mensaje y con gusto le atendemos nuevamente.",
    )
    monitor_task = asyncio.create_task(
        session_monitor_loop(
            manager=conversation_manager,
            send_message=proveedor.enviar_mensaje,
            warning_message=warning_msg,
            close_message=close_msg,
        )
    )
    logger.info("Session monitor iniciado")

    yield

    monitor_task.cancel()
    try:
        await monitor_task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title="Soporte GL Asesoría Patrimonial — WhatsApp AI Agent",
    version="2.0.0",
    lifespan=lifespan
)

# Servir formularios PDF como archivos estáticos en /forms/*
app.mount("/forms", StaticFiles(directory="forms"), name="forms")


@app.get("/")
async def health_check():
    return {"status": "ok", "service": "Soporte GL Asesoría Patrimonial"}


@app.get("/webhook")
async def webhook_verificacion(request: Request):
    """Verificación GET del webhook (hub.challenge de Meta)."""
    resultado = await proveedor.validar_webhook(request)
    if resultado is not None:
        return PlainTextResponse(str(resultado))
    return {"status": "ok"}


async def _enviar_documentos_pendientes(state, telefono: str):
    """
    Descarga de SICAS cada documento en cola y lo envía como adjunto de WhatsApp.
    Si la descarga o el envío fallan, manda el enlace como respaldo para que el
    cliente no se quede sin su documento.
    """
    pendientes, state.documentos_pendientes = state.documentos_pendientes, []
    for doc in pendientes:
        caption = f"Póliza {doc['poliza']}" if doc.get("poliza") else ""
        contenido, enviado = None, False
        try:
            contenido = await state.sicas.descargar_archivo(doc["url"])
            if contenido:
                enviado = await proveedor.enviar_documento(telefono, contenido, doc["nombre"], caption)
        except Exception as e:
            logger.error(f"Error al adjuntar documento: {e}")
        if enviado:
            logger.info(f"Documento enviado a {telefono} ({len(contenido)} bytes)")
        else:
            logger.warning(f"No se pudo adjuntar el documento para {telefono}; se envía el enlace")
            await proveedor.enviar_mensaje(
                telefono, f"📄 {caption or doc['nombre']}: puede descargarlo aquí:\n{doc['url']}"
            )


async def _avisar_asesor(telefono: str, detalle: str) -> bool:
    """Avisa al asesor y recuerda el envío por si Meta reporta después que no lo entregó."""
    if not AGENT_WHATSAPP_NUMBER:
        logger.error("AGENT_WHATSAPP_NUMBER no configurado: no se pudo avisar al asesor")
        return False
    try:
        aviso_id = await proveedor.enviar_aviso_asesor(AGENT_WHATSAPP_NUMBER, telefono, detalle)
    except Exception as e:
        logger.error(f"Error al avisar al asesor: {type(e).__name__}")
        return False
    if not aviso_id:
        return False
    ahora = time.time()
    for k in [k for k, (_, ts) in _avisos_asesor.items() if ahora - ts > _AVISOS_TTL]:
        del _avisos_asesor[k]
    _avisos_asesor[aviso_id] = (telefono, ahora)
    return True


def _reanudar_sin_asesor(state):
    """El asesor no recibió el aviso: el bot sigue atendiendo y Claude lo sabe."""
    state.mode = "ai"
    state.last_activity = time.time()
    state.messages.append({"role": "assistant", "content": AVISO_FALLIDO_MSG})


async def _atender_fallos_entrega(request: Request):
    """Si un aviso al asesor no se entregó, se lo dice al cliente que lo esperaba."""
    for mensaje_id in await proveedor.parsear_fallos_entrega(request):
        telefono, _ = _avisos_asesor.pop(mensaje_id, (None, 0))
        if not telefono:
            continue
        state = conversation_manager.get_or_create(telefono)
        if state.mode == "paused":
            state.chat_id = telefono
            _reanudar_sin_asesor(state)
        await proveedor.enviar_mensaje(telefono, AVISO_FALLIDO_MSG)


async def _responder_no_texto(telefono: str):
    """Avisa que el bot solo entiende texto, sin alterar el modo de la conversación."""
    ahora = time.time()
    state = conversation_manager.get_or_create(telefono)
    state.chat_id = telefono
    state.last_activity = ahora
    state.warning_sent = False
    if ahora - _avisos_no_texto.get(telefono, 0) < _NO_TEXTO_INTERVALO:
        return
    _avisos_no_texto[telefono] = ahora
    await proveedor.enviar_mensaje(telefono, NO_TEXTO_MSG)


@app.post("/webhook")
async def webhook_handler(request: Request):
    """
    Recibe mensajes de WhatsApp via el proveedor configurado.
    Procesa el mensaje con el loop agentic SICAS y envía respuesta.
    """
    # Verificar origen del webhook antes de procesar nada
    if not await proveedor.webhook_autorizado(request):
        logger.warning("Webhook rechazado: firma inválida o ausente")
        raise HTTPException(status_code=401, detail="Unauthorized")

    # El parseo puede fallar con payloads malformados; en ese caso no hay nada
    # que procesar. Devolvemos 200 para que el proveedor NO reintente en bucle.
    try:
        mensajes = await proveedor.parsear_webhook(request)
    except Exception as e:
        logger.error(f"Error al parsear webhook: {e}")
        return {"status": "ignored", "reason": "parse_error"}

    try:
        await _atender_fallos_entrega(request)
    except Exception as e:
        logger.error(f"Error al atender fallos de entrega: {e}")

    for msg in mensajes:
        # Un error en un mensaje no debe abortar el resto del lote ni provocar
        # un 500 que dispare reintentos del proveedor sobre todo el batch.
        try:
            # Reintento del proveedor sobre un mensaje ya atendido
            if _ya_procesado(msg.mensaje_id):
                logger.debug(f"Ignorado (duplicado): {msg.mensaje_id}")
                continue

            # Meta entrega el número solo con dígitos (código de país, sin +)
            numero_limpio = msg.telefono

            # Verificar lista blanca
            if numero_limpio not in NUMEROS_AUTORIZADOS:
                logger.info(f"Número no autorizado ignorado: {msg.telefono}")
                continue

            if not msg.texto:
                logger.info(f"Mensaje tipo '{msg.tipo}' de {msg.telefono} (solo se procesa texto)")
                await _responder_no_texto(numero_limpio)
                continue

            # El texto puede traer datos personales (p. ej. fecha de nacimiento): solo en debug
            logger.info(f"Mensaje de {msg.telefono} ({len(msg.texto)} caracteres)")
            logger.debug(f"Texto de {msg.telefono}: {msg.texto}")

            # Obtener o crear estado de conversación
            state = conversation_manager.get_or_create(numero_limpio)
            state.chat_id = msg.telefono

            # Si la sesión fue cerrada, iniciar una nueva
            if state.mode == "closed":
                conversation_manager.reset(numero_limpio)
                state = conversation_manager.get_or_create(numero_limpio)
                state.chat_id = msg.telefono

            # Si el bot está pausado (esperando asesor):
            # - Primer mensaje: enviar aviso de que el asesor fue notificado
            # - Segundo mensaje en adelante: reiniciar sesión para nueva consulta
            if state.mode == "paused":
                if not state.paused_msg_sent:
                    state.paused_msg_sent = True
                    await proveedor.enviar_mensaje(msg.telefono, PAUSED_MSG)
                    continue
                else:
                    # Reiniciar sesión para permitir nueva consulta
                    conversation_manager.reset(numero_limpio)
                    state = conversation_manager.get_or_create(numero_limpio)
                    state.chat_id = msg.telefono
                    # Sin menú aquí: este mismo mensaje llega a Claude como el primero de
                    # la nueva sesión, y su respuesta ya muestra el menú si hace falta.
                    reopen_msg = (
                        "Su asesor ha sido notificado sobre su consulta anterior. "
                        "Mientras tanto, he iniciado una nueva sesión para que pueda realizar otra consulta."
                    )
                    await proveedor.enviar_mensaje(msg.telefono, reopen_msg)

            # Agregar mensaje del usuario al historial
            state.append_user_message(msg.texto)

            # Generar respuesta con loop agentic SICAS
            respuesta, msg_asesor = await generar_respuesta(state, FORM_URLS)

            # Notificar al asesor si hubo escalación
            if msg_asesor:
                logger.debug(f"Aviso al asesor: {msg_asesor}")
                if await _avisar_asesor(msg.telefono, msg_asesor):
                    logger.info(f"Aviso al asesor aceptado por Meta ({AGENT_WHATSAPP_NUMBER})")
                else:
                    respuesta = AVISO_FALLIDO_MSG
                    _reanudar_sin_asesor(state)

            # Enviar respuesta al cliente
            if await proveedor.enviar_mensaje(msg.telefono, respuesta):
                logger.info(f"Respuesta enviada a {msg.telefono} ({len(respuesta)} caracteres)")
            else:
                logger.error(f"No se pudo enviar la respuesta a {msg.telefono}")
            logger.debug(f"Respuesta a {msg.telefono}: {respuesta}")

            # Carátulas que obtener_documento dejó en cola: van como adjuntos
            await _enviar_documentos_pendientes(state, msg.telefono)

            # Si el agente cerró la sesión (cerrar_sesion tool), limpiar estado
            if state.mode == "closed":
                logger.info(f"Sesión cerrada por el cliente: {numero_limpio}")

        except Exception as e:
            logger.error(f"Error procesando mensaje de {msg.telefono}: {e}")
            continue

    return {"status": "ok"}


# ── Endpoints administrativos ─────────────────────────────────────────────────

def _exigir_admin(x_admin_token: str = Header(default="")):
    """Exige el encabezado X-Admin-Token. Sin ADMIN_TOKEN definido, nadie entra."""
    esperado = os.getenv("ADMIN_TOKEN", "")
    if not esperado or not hmac.compare_digest(x_admin_token.encode(), esperado.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.post("/admin/reset/{phone}", dependencies=[Depends(_exigir_admin)])
async def admin_reset(phone: str):
    """Borra el estado de conversación de un número (reinicio completo)."""
    conversation_manager.reset(phone)
    logger.info(f"Conversación reiniciada para: {phone}")
    return {"status": "ok", "phone": phone, "action": "reset"}


@app.post("/admin/unpause/{phone}", dependencies=[Depends(_exigir_admin)])
async def admin_unpause(phone: str):
    """Reactiva el bot para un número que estaba pausado (post-escalación)."""
    conversation_manager.set_mode(phone, "ai")
    logger.info(f"Bot reactivado para: {phone}")
    return {"status": "ok", "phone": phone, "action": "unpause"}
