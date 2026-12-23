# tests/test_piloto.py — Arreglos previos al piloto con clientes reales
# Ejecutar: python tests/test_piloto.py  (sin red: Meta y Claude están simulados)

import hashlib
import hmac
import json
import os
import sys
from types import SimpleNamespace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)

# Valores falsos ANTES de importar la app: load_dotenv no sobreescribe lo ya definido,
# así las pruebas nunca usan los secretos reales del .env.
os.environ.update({
    "ENVIRONMENT": "test", "ANTHROPIC_API_KEY": "falsa", "META_ACCESS_TOKEN": "falso",
    "META_PHONE_NUMBER_ID": "1", "META_VERIFY_TOKEN": "falso", "META_APP_SECRET": "secreto-prueba",
    "AGENT_WHATSAPP_NUMBER": "5218100000001", "META_PLANTILLA_ASESOR": "", "ADMIN_TOKEN": "",
})

import httpx
from fastapi.testclient import TestClient

from agent import brain, main
from agent.conversation_manager import ConversationState
from agent.providers import meta as meta_mod

CLIENTE = "17378889040"  # está en la lista blanca
ASESOR = "528100000001"  # ya normalizado (sin el "1")
_HTTPX_REAL = httpx.AsyncClient
_GENERAR_REAL = main.generar_respuesta
_CREATE_REAL = brain.client
_contador = iter(range(1, 10_000))


class Escenario:
    """App con la red de Meta simulada: guarda lo enviado y puede rechazar destinos."""

    def __init__(self, rechazar=()):
        self.enviados = []
        self.rechazar = set(rechazar)

    def _meta(self, request):
        cuerpo = json.loads(request.content)
        if cuerpo["to"] in self.rechazar:
            return httpx.Response(400, json={"error": {"code": 131047}})
        wamid = f"wamid.salida{len(self.enviados)}"
        self.enviados.append(cuerpo)
        return httpx.Response(200, json={"messages": [{"id": wamid}]})

    def __enter__(self):
        meta_mod.httpx = SimpleNamespace(
            AsyncClient=lambda **k: _HTTPX_REAL(transport=httpx.MockTransport(self._meta), **k)
        )
        main.conversation_manager._states.clear()
        for nombre in ("_avisos_no_texto", "_avisos_asesor"):
            getattr(main, nombre, {}).clear()
        self.http = TestClient(main.app)
        return self

    def __exit__(self, *_):
        meta_mod.httpx = httpx
        main.generar_respuesta = _GENERAR_REAL
        brain.client = _CREATE_REAL
        for var in ("META_PLANTILLA_ASESOR", "ADMIN_TOKEN"):
            os.environ[var] = ""

    def textos(self, a):
        return [e["text"]["body"] for e in self.enviados if e["to"] == a and e["type"] == "text"]

    def _post(self, value):
        cuerpo = json.dumps({"entry": [{"changes": [{"value": value}]}]}).encode()
        firma = "sha256=" + hmac.new(b"secreto-prueba", cuerpo, hashlib.sha256).hexdigest()
        r = self.http.post("/webhook", content=cuerpo, headers={"X-Hub-Signature-256": firma})
        assert r.status_code == 200

    def recibir(self, tipo="text", de=CLIENTE, **contenido):
        if tipo == "text" and not contenido:
            contenido = {"text": {"body": "hola"}}
        self._post({"messages": [{"from": de, "id": f"wamid.e{next(_contador)}", "type": tipo, **contenido}]})

    def estado(self, wamid, status):
        self._post({"statuses": [{"id": wamid, "status": status, "errors": [{"code": 131047}]}]})

    def claude(self, *respuestas):
        """Claude simulado: devuelve las respuestas dadas y guarda el historial de cada llamada."""
        cola, self.historiales = list(respuestas), []

        async def create(**k):
            self.historiales.append(list(k["messages"]))
            return cola.pop(0)

        brain.client = SimpleNamespace(messages=SimpleNamespace(create=create))


def _texto(t):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=t)])


def _tool(nombre, /, **inputs):
    return SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="tool_use", id=f"tu{next(_contador)}", name=nombre, input=inputs)])


def _escalar():
    return _tool("notificar_agente", razon="quiere\ncancelar", urgencia="normal")


def _herramientas_completas(mensajes):
    """Cada tool_use tiene su tool_result y viceversa (si no, Claude rechaza el historial)."""
    usos, resultados = set(), set()
    for m in mensajes:
        if isinstance(m["content"], list):
            for b in m["content"]:
                if isinstance(b, dict):
                    resultados.add(b["tool_use_id"])
                elif b.type == "tool_use":
                    usos.add(b.id)
    return usos == resultados


# ── 1. Endpoints administrativos ─────────────────────────────────────────────

def test_admin_sin_token_configurado_se_rechaza():
    with Escenario() as e:
        assert e.http.post("/admin/reset/1").status_code == 401
        assert e.http.post("/admin/unpause/1", headers={"X-Admin-Token": ""}).status_code == 401


def test_admin_con_token_incorrecto_se_rechaza():
    with Escenario() as e:
        os.environ["ADMIN_TOKEN"] = "bueno"
        main.conversation_manager.get_or_create("1")
        assert e.http.post("/admin/reset/1", headers={"X-Admin-Token": "malo"}).status_code == 401
        assert "1" in main.conversation_manager._states


def test_admin_con_token_correcto_funciona():
    with Escenario() as e:
        os.environ["ADMIN_TOKEN"] = "bueno"
        main.conversation_manager.get_or_create("1")
        assert e.http.post("/admin/reset/1", headers={"X-Admin-Token": "bueno"}).status_code == 200
        assert "1" not in main.conversation_manager._states


# ── 2. Audios, fotos y archivos ──────────────────────────────────────────────

def test_audio_recibe_aviso():
    with Escenario() as e:
        e.recibir("audio", audio={"id": "1"})
        assert e.textos(CLIENTE) == [main.NO_TEXTO_MSG]


def test_album_de_fotos_recibe_un_solo_aviso():
    with Escenario() as e:
        for _ in range(4):
            e.recibir("image", image={"id": "1"})
        assert len(e.textos(CLIENTE)) == 1


def test_reaccion_no_recibe_respuesta():
    with Escenario() as e:
        e.recibir("reaction", reaction={"emoji": "👍"})
        assert e.enviados == []


def test_audio_de_numero_no_autorizado_se_ignora():
    with Escenario() as e:
        e.recibir("audio", de="15550000000", audio={"id": "1"})
        assert e.enviados == []


def test_audio_cuenta_como_actividad():
    with Escenario() as e:
        state = main.conversation_manager.get_or_create(CLIENTE)
        state.last_activity, state.warning_sent = 0, True
        e.recibir("audio", audio={"id": "1"})
        assert state.last_activity > 0 and not state.warning_sent


# ── 3. Aviso al asesor ───────────────────────────────────────────────────────

def test_aviso_aceptado_confirma_al_cliente():
    with Escenario() as e:
        e.claude(_escalar())
        e.recibir()
        assert CLIENTE in e.textos(ASESOR)[0]
        assert "conectarle" in e.textos(CLIENTE)[0]
        assert main.conversation_manager.get_or_create(CLIENTE).mode == "paused"


def test_aviso_rechazado_no_promete_contacto():
    with Escenario(rechazar=[ASESOR]) as e:
        e.claude(_escalar())
        e.recibir()
        assert e.textos(CLIENTE) == [main.AVISO_FALLIDO_MSG]
        assert main.conversation_manager.get_or_create(CLIENTE).mode == "ai"


def test_sin_numero_de_asesor_no_promete_contacto():
    with Escenario() as e:
        original, main.AGENT_WHATSAPP_NUMBER = main.AGENT_WHATSAPP_NUMBER, ""
        try:
            e.claude(_escalar())
            e.recibir()
            assert e.textos(CLIENTE) == [main.AVISO_FALLIDO_MSG]
        finally:
            main.AGENT_WHATSAPP_NUMBER = original


def test_aviso_no_entregado_despues_avisa_al_cliente():
    # Fuera de la ventana de 24 h Meta responde 200 y el fallo llega luego como status
    with Escenario() as e:
        e.claude(_escalar())
        e.recibir()
        e.estado("wamid.salida0", "failed")
        e.estado("wamid.salida0", "failed")  # reintento de Meta: no se repite
        assert e.textos(CLIENTE)[1:] == [main.AVISO_FALLIDO_MSG]
        assert main.conversation_manager.get_or_create(CLIENTE).mode == "ai"


def test_aviso_entregado_no_manda_nada_mas():
    with Escenario() as e:
        e.claude(_escalar())
        e.recibir()
        antes = len(e.enviados)
        e.estado("wamid.salida0", "delivered")
        assert len(e.enviados) == antes


def test_aviso_usa_plantilla_sin_saltos_de_linea():
    with Escenario() as e:
        os.environ["META_PLANTILLA_ASESOR"] = "aviso_asesor"
        e.claude(_escalar())
        e.recibir()
        aviso = next(x for x in e.enviados if x["to"] == ASESOR)
        assert aviso["type"] == "template"
        assert aviso["template"]["name"] == "aviso_asesor"
        assert aviso["template"]["language"] == {"code": "es_MX"}
        params = [p["text"] for p in aviso["template"]["components"][0]["parameters"]]
        assert params[0] == CLIENTE
        assert "quiere cancelar" in params[1] and "\n" not in params[1]


# ── 4. Historial válido para Claude ──────────────────────────────────────────

def test_escalacion_fallida_deja_historial_valido():
    with Escenario(rechazar=[ASESOR]) as e:
        e.claude(_escalar(), _texto("ok"))
        e.recibir()
        e.recibir()
        assert _herramientas_completas(e.historiales[-1])


def test_recorte_no_separa_herramienta_de_su_resultado():
    # Se prueba en cada longitud para cubrir todos los puntos de corte posibles
    state = ConversationState(phone="1")
    for i in range(15):
        uso = _tool("buscar_cliente", nombre="x")
        for m in (
            {"role": "user", "content": f"pregunta {i}"},
            {"role": "assistant", "content": uso.content},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": uso.content[0].id, "content": "{}"}]},
            {"role": "assistant", "content": _texto("r").content},
        ):
            state.messages.append(m)
            if m["role"] == "assistant":
                state.trim_to_window()
                assert isinstance(state.messages[0]["content"], str)
                assert len(state.messages) <= 20
    assert _herramientas_completas(state.messages)
    assert state.messages[-4]["content"] == "pregunta 14"


def test_recorte_conserva_turno_con_muchas_herramientas():
    state = ConversationState(phone="1")
    state.messages.append({"role": "user", "content": "vieja"})
    state.messages.append({"role": "assistant", "content": _texto("r").content})
    state.messages.append({"role": "user", "content": "actual"})
    for _ in range(12):
        uso = _tool("buscar_cliente", nombre="x")
        state.messages.append({"role": "assistant", "content": uso.content})
        state.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uso.content[0].id, "content": "{}"}]})
    state.trim_to_window()
    assert state.messages[0]["content"] == "actual"
    assert _herramientas_completas(state.messages)


if __name__ == "__main__":
    fallos = 0
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"OK     {nombre}")
            except Exception as ex:
                fallos += 1
                print(f"FALLA  {nombre}: {type(ex).__name__}: {ex}")
    print(f"\n{fallos} fallaron")
    sys.exit(1 if fallos else 0)
