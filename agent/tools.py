# agent/tools.py — Herramientas SICAS para el agente de WhatsApp
# Portado de SICAS_AI/ai_agent.py

"""
Define las 5 herramientas que Claude puede invocar y el dispatcher async
que ejecuta cada llamada contra el CRM SICAS.
"""

import logging
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from agent.conversation_manager import ConversationState
from agent.providers.meta import tipo_mime_documento

logger = logging.getLogger("agentkit")

# Monterrey está en UTC-6 todo el año (México eliminó el horario de verano en 2022).
# Se usa un offset fijo para no depender del paquete tzdata en el contenedor.
_ZONA_MONTERREY = timezone(timedelta(hours=-6))


# ── Vigencia de pólizas ──────────────────────────────────────────────────────

def hoy_monterrey() -> date:
    """Fecha de hoy en hora de Monterrey."""
    return datetime.now(_ZONA_MONTERREY).date()


def parsear_fecha_sicas(valor) -> date | None:
    """
    Convierte una fecha de SICAS a date. Acepta dd/mm/aaaa (con o sin hora),
    ISO (aaaa-mm-dd, con o sin hora) y el formato JSON de .NET /Date(ms)/.
    Retorna None si no la reconoce.
    """
    if not valor:
        return None
    texto = str(valor).strip()

    m = re.fullmatch(r"/Date\((-?\d+)[^)]*\)/", texto)
    if m:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date()

    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto)
    if m:
        dia, mes, anio = (int(g) for g in m.groups())
        try:
            return date(anio, mes, dia)
        except ValueError:
            return None

    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", texto)
    if m:
        anio, mes, dia = (int(g) for g in m.groups())
        try:
            return date(anio, mes, dia)
        except ValueError:
            return None

    return None


def poliza_vigente(fhasta, hoy: date | None = None) -> bool | None:
    """
    True si la póliza sigue vigente (el último día de vigencia cuenta como vigente),
    False si ya venció, None si no se pudo leer la fecha de fin.
    """
    fin = parsear_fecha_sicas(fhasta)
    if fin is None:
        return None
    return fin >= (hoy or hoy_monterrey())

# ── Selección de la carátula entre los archivos de la póliza ─────────────────

# Palabras que indican que el archivo NO es la carátula (salvo que diga "caratula")
_NO_CARATULA = ("endoso", "comprobante", "pago", "recibo", "factura", "credencial", "tabla", "valores")


def _compactar(texto: str) -> str:
    """Minúsculas, sin acentos y solo letras/números: 'Póliza 1012767H' → 'poliza1012767h'."""
    sin_acentos = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sin_acentos.lower())


def nombre_archivo(f: dict) -> str:
    """Nombre completo 'archivo.ext' de un registro de SICAS."""
    return f"{f.get('FileName', 'documento')}.{(f.get('Ext') or 'pdf').lstrip('.')}"


def _puntaje_caratula(nombre: str, numero_poliza: str) -> int:
    """Qué tan probable es que el archivo sea la carátula (0 = no lo es)."""
    base_nombre = _compactar(nombre.rsplit(".", 1)[0])
    poliza = _compactar(numero_poliza)
    # Sin el sufijo de año: "1012767H/2026" → "1012767h"
    poliza_base = _compactar(numero_poliza.split("/")[0])

    if base_nombre and base_nombre in (poliza, poliza_base):
        return 100
    if "caratula" in base_nombre:
        return 90
    if any(p in base_nombre for p in _NO_CARATULA):
        return 0
    contiene_numero = len(poliza_base) >= 4 and poliza_base in base_nombre
    if contiene_numero and "poliza" in base_nombre:
        return 80
    if contiene_numero:
        return 70
    if "poliza" in base_nombre:
        return 50
    return 0


def elegir_caratula(archivos: list[dict], numero_poliza: str) -> dict | None:
    """
    Elige la carátula entre todos los archivos de la carpeta de la póliza.
    Solo considera PDFs. Retorna None si ningún nombre da una pista clara
    (en ese caso se le ofrece la lista al cliente en vez de adivinar).
    """
    mejor, mejor_puntaje = None, 0
    for f in archivos:
        nombre = nombre_archivo(f)
        if not nombre.lower().endswith(".pdf") or not f.get("PathWWW"):
            continue
        puntaje = _puntaje_caratula(nombre, numero_poliza)
        if puntaje > mejor_puntaje:
            mejor, mejor_puntaje = f, puntaje
    return mejor


# ── Definiciones de herramientas para la Claude API ──────────────────────────

TOOLS = [
    {
        "name": "buscar_cliente",
        "description": (
            "Busca clientes en el sistema SICAS por nombre o apellido. "
            "Úsala cuando el cliente mencione su nombre o pida información de sus pólizas. "
            "Devuelve una lista de clientes con IDCli y NombreCompleto."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "nombre": {
                    "type": "string",
                    "description": "Nombre o apellido a buscar. Ej: 'Olavarrieta' o 'Jorge Olavarrieta'.",
                }
            },
            "required": ["nombre"],
        },
    },
    {
        "name": "obtener_polizas",
        "description": (
            "Obtiene todas las pólizas de un cliente dado su IDCli, vigentes y vencidas. "
            "Cada póliza trae el campo 'vigente' (true = vigente, false = vencida, null = sin fecha de fin) "
            "calculado contra 'fecha_hoy'; úsalo en vez de Status_TXT para saber si está vigente. "
            "Usar después de confirmar la identidad del cliente con buscar_cliente."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "id_cli": {
                    "type": "integer",
                    "description": "ID del cliente en SICAS, obtenido de buscar_cliente.",
                }
            },
            "required": ["id_cli"],
        },
    },
    {
        "name": "obtener_documento",
        "description": (
            "Envía al cliente, como adjunto de WhatsApp, la carátula de una póliza "
            "(o un archivo específico de la póliza si se indica `archivo`). Usar cuando el "
            "cliente pida su póliza, carátula, comprobante o documento. El archivo se envía "
            "automáticamente después de tu respuesta. Devuelve también `otros_archivos`: los "
            "demás documentos de esa póliza (endosos, comprobantes, credenciales...) que se "
            "pueden enviar si el cliente los pide."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "id_docto": {
                    "type": "integer",
                    "description": "ID del documento en SICAS, obtenido de obtener_polizas.",
                },
                "numero_poliza": {
                    "type": "string",
                    "description": "Número de póliza legible (campo Documento), para mostrarlo al cliente.",
                },
                "archivo": {
                    "type": "string",
                    "description": (
                        "Opcional. Nombre exacto de un archivo de `otros_archivos` (de una llamada "
                        "anterior) cuando el cliente pide un documento distinto a la carátula."
                    ),
                },
            },
            "required": ["id_docto", "numero_poliza"],
        },
    },
    {
        "name": "obtener_formulario",
        "description": (
            "Devuelve el enlace al formulario PDF de la aseguradora correcta. "
            "SIEMPRE especificar la compañía del cliente. "
            "Para programación de cirugía (AXA), llamar DOS veces: 'procedimiento_medico' e 'informe_medico'. "
            "Si no sabes la compañía, pregunta al cliente antes de llamar este tool."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tipo_formulario": {
                    "type": "string",
                    "enum": [
                        "reembolso",
                        "procedimiento_medico",
                        "informe_medico",
                        "aviso_accidente",
                        "consentimiento_informado",
                        "declaracion_veracidad",
                        "kyc_siniestro",
                    ],
                    "description": (
                        "'reembolso': cliente YA pagó y quiere que la aseguradora le reembolse. "
                        "'procedimiento_medico': cliente VA A operarse, necesita autorización previa (AXA y Mapfre). "
                        "'informe_medico': el médico tratante llena un informe clínico (AXA, Seguros Monterrey y Mapfre). "
                        "'aviso_accidente': notificación de accidente (Seguros Monterrey y Mapfre). "
                        "'consentimiento_informado': consentimiento informado del paciente antes de un procedimiento médico (solo Seguros Monterrey). "
                        "'declaracion_veracidad': declaración de veracidad que acompaña solicitudes de reembolso (solo Seguros Monterrey). "
                        "'kyc_siniestro': formulario KYC (Know Your Customer) para verificación de identidad en siniestros (solo Mapfre)."
                    ),
                },
                "compania": {
                    "type": "string",
                    "enum": ["axa", "seguros_monterrey", "mapfre"],
                    "description": (
                        "Aseguradora del cliente. Determinada por el campo CiaNombre de la póliza "
                        "o por lo que el cliente mencione. "
                        "'axa' para AXA Seguros. "
                        "'seguros_monterrey' para Seguros Monterrey New York Life (SMNYL). "
                        "'mapfre' para Mapfre Seguros."
                    ),
                },
            },
            "required": ["tipo_formulario", "compania"],
        },
    },
    {
        "name": "notificar_agente",
        "description": (
            "Notifica a un asesor humano y pausa el bot para esa conversación. "
            "Usar cuando: el cliente está molesto, menciona siniestro/accidente/urgente, "
            "pide hablar con una persona, solicita cancelación o modificación de póliza, "
            "o no se puede encontrar al cliente después de 2 intentos."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "razon": {
                    "type": "string",
                    "description": "Motivo breve de la escalación para informar al asesor.",
                },
                "urgencia": {
                    "type": "string",
                    "enum": ["normal", "urgente"],
                    "description": "Nivel de urgencia.",
                },
            },
            "required": ["razon", "urgencia"],
        },
    },
    {
        "name": "cerrar_sesion",
        "description": (
            "Cierra la sesión de conversación con el cliente. "
            "Usar ÚNICAMENTE cuando el cliente indique explícitamente que no necesita más ayuda, "
            "por ejemplo: 'eso es todo', 'no gracias', 'ya no necesito nada', 'muchas gracias, eso sería todo'. "
            "IMPORTANTE: Despídete del cliente en tu mensaje de texto ANTES de llamar esta herramienta."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "motivo": {
                    "type": "string",
                    "description": "Breve descripción de por qué se cierra (ej: 'cliente indicó que no necesita más ayuda').",
                },
            },
            "required": ["motivo"],
        },
    },
]


# ── Dispatcher async ──────────────────────────────────────────────────────────

async def dispatch_tool(name: str, inputs: dict, state: ConversationState, form_urls: dict) -> dict:
    """Ejecuta una herramienta y retorna el resultado como dict."""

    if name == "buscar_cliente":
        nombre = inputs.get("nombre", "")
        try:
            clientes = await state.sicas.search_customers(nombre)
        except Exception as e:
            logger.error("buscar_cliente error: %s", e)
            return {"error": "No se pudo conectar con el sistema. Intenta más tarde."}

        if not clientes:
            return {"clientes": [], "total": 0, "mensaje": f"No se encontraron clientes con el nombre '{nombre}'."}

        resumen = [
            {
                "IDCli": c.get("IDCli"),
                "NombreCompleto": c.get("NombreCompleto", ""),
                "RFC": c.get("RFC", ""),
                "FechaNac": c.get("FechaNac", ""),  # Para verificación de identidad — no mostrar al cliente
            }
            for c in clientes[:5]
        ]
        return {"clientes": resumen, "total": len(resumen)}

    if name == "obtener_polizas":
        id_cli = inputs.get("id_cli")
        logger.info(f"🔍 [obtener_polizas] Buscando pólizas para IDCli={id_cli}")
        try:
            polizas = await state.sicas.get_policies(id_cli)
        except Exception as e:
            logger.error(f"❌ [obtener_polizas] Error: {e}")
            return {"error": "No se pudo obtener las pólizas. Intenta más tarde."}

        if not polizas:
            logger.warning(f"⚠️ [obtener_polizas] IDCli={id_cli} no tiene pólizas registradas")
            return {"polizas": [], "total": 0, "mensaje": "Este cliente no tiene pólizas registradas."}

        logger.info(f"✅ [obtener_polizas] Se encontraron {len(polizas)} póliza(s) para IDCli={id_cli}")
        for idx, p in enumerate(polizas, 1):
            logger.debug(
                f"  [{idx}] IDDocto={p.get('IDDocto')} | "
                f"Documento={p.get('Documento', 'N/A')} | "
                f"Compañía={p.get('CiaNombre', 'N/A')} | "
                f"Ramo={p.get('SRamoNombre', 'N/A')} | "
                f"Vigencia={p.get('FDesde', 'N/A')} a {p.get('FHasta', 'N/A')} | "
                f"Status={p.get('Status_TXT', 'N/A')}"
            )

        # La vigencia se calcula aquí y no la decide Claude: Claude no sabe la fecha de hoy
        # y el Status_TXT de SICAS puede seguir diciendo "Vigente" después de FHasta.
        hoy = hoy_monterrey()
        resumen = [
            {
                "IDDocto": p.get("IDDocto"),
                "Documento": p.get("Documento", ""),
                "CiaNombre": p.get("CiaNombre", ""),
                "SRamoNombre": p.get("SRamoNombre", ""),
                "FDesde": p.get("FDesde", ""),
                "FHasta": p.get("FHasta", ""),
                "Status_TXT": p.get("Status_TXT", ""),
                "vigente": poliza_vigente(p.get("FHasta"), hoy),
            }
            for p in polizas
        ]
        vigentes = sum(1 for r in resumen if r["vigente"] is True)
        logger.debug(f"📋 [obtener_polizas] Retornando resumen de {len(resumen)} póliza(s), {vigentes} vigente(s)")
        return {
            "polizas": resumen,
            "total": len(resumen),
            "total_vigentes": vigentes,
            "fecha_hoy": hoy.strftime("%d/%m/%Y"),
        }

    if name == "obtener_documento":
        id_docto = inputs.get("id_docto")
        numero_poliza = inputs.get("numero_poliza", "")
        logger.debug(f"📄 [obtener_documento] Buscando documentos: IDDocto={id_docto} | Póliza={numero_poliza}")
        try:
            archivos = await state.sicas.get_policy_document_link(id_docto)
        except Exception as e:
            logger.error(f"❌ [obtener_documento] Error al buscar IDDocto={id_docto}: {e}")
            return {"error": "No se pudo obtener el documento. Intenta más tarde."}

        if not archivos:
            logger.warning(
                f"⚠️ [obtener_documento] Sin documentos para IDDocto={id_docto} | "
                f"Póliza={numero_poliza} | La API retornó lista vacía"
            )
            return {
                "archivos": [],
                "mensaje": (
                    f"La póliza {numero_poliza} no tiene documentos digitales disponibles. "
                    "Es posible que el documento aún no haya sido subido al sistema."
                ),
            }

        logger.debug(
            f"✅ [obtener_documento] {len(archivos)} archivo(s) en la carpeta de "
            f"IDDocto={id_docto} | Póliza={numero_poliza}"
        )

        # WhatsApp solo acepta ciertos tipos como documento (PDF, Office, txt)
        enviables = [f for f in archivos if f.get("PathWWW") and tipo_mime_documento(nombre_archivo(f))]
        no_enviables = [nombre_archivo(f) for f in archivos if f not in enviables]

        archivo_pedido = (inputs.get("archivo") or "").strip()
        if archivo_pedido:
            elegido = next(
                (f for f in enviables if nombre_archivo(f).lower() == archivo_pedido.lower()), None
            )
            if elegido is None:
                return {
                    "poliza": numero_poliza,
                    "archivos": [],
                    "otros_archivos": [nombre_archivo(f) for f in enviables],
                    "mensaje": f"No existe un archivo '{archivo_pedido}' en esta póliza.",
                }
        else:
            elegido = elegir_caratula(enviables, numero_poliza)

        otros = [nombre_archivo(f) for f in enviables if f is not elegido]

        if elegido is None:
            logger.info(f"[obtener_documento] Sin carátula identificable para IDDocto={id_docto}")
            mensaje = (
                f"No se identificó cuál archivo es la carátula de la póliza {numero_poliza}. "
                "Si hay `otros_archivos`, ofrézcaselos al cliente por su nombre y envíe el que elija "
                "llamando de nuevo con `archivo`. Si no hay ninguno, recomiende contactar a su asesor."
            )
            if no_enviables:
                mensaje += (
                    " Los archivos en `no_enviables` existen en el sistema pero no se pueden "
                    "mandar por WhatsApp (por ejemplo .zip o imágenes); el asesor puede hacérselos llegar."
                )
            return {
                "poliza": numero_poliza,
                "archivos": [],
                "otros_archivos": otros,
                "no_enviables": no_enviables,
                "mensaje": mensaje,
            }

        # El archivo NO se entrega a Claude como URL: queda en cola y main.py lo
        # envía como adjunto de WhatsApp después de la respuesta de texto.
        nombre = nombre_archivo(elegido)
        ruta = elegido["PathWWW"]
        # Evitar duplicados si Claude pide el mismo documento dos veces en el turno
        if not any(d["url"] == ruta for d in state.documentos_pendientes):
            state.documentos_pendientes.append({"nombre": nombre, "url": ruta, "poliza": numero_poliza})
        logger.debug("📦 [obtener_documento] 1 archivo en cola para enviar como adjunto")
        return {
            "poliza": numero_poliza,
            "archivos": [nombre],
            "otros_archivos": otros,
            "entrega": (
                "El archivo se enviará automáticamente como adjunto de WhatsApp "
                "justo después de tu mensaje. No incluyas enlaces; solo avisa al cliente "
                "que a continuación recibirá el documento. Menciona `otros_archivos` solo si "
                "el cliente pidió algo distinto a la carátula."
            ),
        }

    if name == "obtener_formulario":
        tipo = inputs.get("tipo_formulario")
        compania_input = inputs.get("compania", "").lower()

        # Normalizar nombre de compañía a clave interna
        if "monterrey" in compania_input or "smnyl" in compania_input:
            compania_key = "seguros_monterrey"
        elif "axa" in compania_input:
            compania_key = "axa"
        elif "mapfre" in compania_input:
            compania_key = "mapfre"
        else:
            compania_key = compania_input

        urls_compania = form_urls.get(compania_key, {})
        url = urls_compania.get(tipo)

        if not url:
            compania_nombre = {
                "axa": "AXA",
                "seguros_monterrey": "Seguros Monterrey New York Life",
                "mapfre": "Mapfre Seguros",
            }.get(compania_key, compania_key)
            return {"error": f"El formulario '{tipo}' no está disponible para {compania_nombre}. Contacte a su asesor."}

        nombres = {
            "reembolso":               "Formulario de Reembolso de Gastos Médicos",
            "procedimiento_medico":    "Formulario de Solicitud de Programación / Procedimiento Médico",
            "informe_medico":          "Informe Médico",
            "aviso_accidente":         "Aviso de Accidente",
            "consentimiento_informado": "Consentimiento Informado",
            "declaracion_veracidad":   "Formato de Declaración de Veracidad",
            "kyc_siniestro":           "Formulario KYC — Siniestro General",
        }
        compania_display = {
            "axa": "AXA",
            "seguros_monterrey": "Seguros Monterrey New York Life",
            "mapfre": "Mapfre Seguros",
        }.get(compania_key, compania_key)
        return {"tipo": tipo, "compania": compania_display, "nombre": nombres.get(tipo, tipo), "url": url}

    if name == "notificar_agente":
        razon = inputs.get("razon", "")
        urgencia = inputs.get("urgencia", "normal")
        return {
            "razon": razon,
            "urgencia": urgencia,
            "mensaje_cliente": (
                "Entendido. Voy a conectarle con uno de nuestros asesores para que le ayude. "
                "En breve se pondrán en contacto con usted. 🙏"
            ),
            "mensaje_agente": (
                f"{'🚨 URGENTE' if urgencia == 'urgente' else '🔔 Atención requerida'}\n"
                f"Motivo: {razon}"
            ),
        }

    if name == "cerrar_sesion":
        motivo = inputs.get("motivo", "")
        logger.info("Sesión cerrada por herramienta")
        logger.debug(f"Motivo del cierre: {motivo}")
        return {
            "cerrar": True,
            "motivo": motivo,
            "mensaje_cliente": (
                "Gracias por comunicarse con Gonzalez Loredo Asesoría Patrimonial. "
                "¡Que tenga excelente día! Si necesita algo más en el futuro, no dude en escribirnos."
            ),
        }

    return {"error": f"Herramienta desconocida: {name}"}
