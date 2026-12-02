# tests/test_documentos.py — Envío de carátulas como adjunto de WhatsApp
# Ejecutar: python tests/test_documentos.py  (sin red: todo el HTTP está simulado)

import os
import sys
import asyncio
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

from agent.conversation_manager import ConversationState
from agent.tools import dispatch_tool
from agent.providers import meta as meta_mod
from agent.providers.meta import ProveedorMeta, tipo_mime_documento


class _SicasFalso:
    async def get_policy_document_link(self, id_docto):
        return [{"FileName": "Caratula_9319AM01", "Ext": "pdf", "PathWWW": "https://sicas.test/a.pdf"}]


def test_obtener_documento_encola_y_no_devuelve_url():
    state = ConversationState(phone="5218100000000", sicas=_SicasFalso())
    resultado = asyncio.run(dispatch_tool(
        "obtener_documento", {"id_docto": 1, "numero_poliza": "9319AM01"}, state, {}
    ))
    assert "https://" not in json.dumps(resultado)          # Claude no recibe la URL
    assert resultado["archivos"] == ["Caratula_9319AM01.pdf"]
    assert state.documentos_pendientes == [
        {"nombre": "Caratula_9319AM01.pdf", "url": "https://sicas.test/a.pdf", "poliza": "9319AM01"}
    ]
    # Pedirlo otra vez en el mismo turno no lo duplica
    asyncio.run(dispatch_tool("obtener_documento", {"id_docto": 1, "numero_poliza": "9319AM01"}, state, {}))
    assert len(state.documentos_pendientes) == 1


def test_tipo_mime():
    assert tipo_mime_documento("x.PDF") == "application/pdf"
    assert tipo_mime_documento("x.exe") is None
    assert tipo_mime_documento("sin_extension") is None


def test_meta_sube_y_envia_documento():
    peticiones = []

    def responder(request: httpx.Request):
        peticiones.append(request)
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "MEDIA123"})
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})

    cliente_real = httpx.AsyncClient
    meta_mod.httpx.AsyncClient = lambda **kw: cliente_real(transport=httpx.MockTransport(responder))
    try:
        os.environ.update(META_ACCESS_TOKEN="t", META_PHONE_NUMBER_ID="999")
        ok = asyncio.run(ProveedorMeta().enviar_documento("5218112345678", b"%PDF-1.4", "c.pdf", "Póliza 1"))
    finally:
        meta_mod.httpx.AsyncClient = cliente_real

    assert ok is True
    assert peticiones[0].url.path.endswith("/999/media")
    assert b"application/pdf" in peticiones[0].content
    envio = json.loads(peticiones[1].content)
    assert envio["type"] == "document"
    assert envio["to"] == "528112345678"                    # sin el "1" legado
    assert envio["document"] == {"id": "MEDIA123", "filename": "c.pdf", "caption": "Póliza 1"}


def test_meta_rechaza_tipo_no_admitido():
    os.environ.update(META_ACCESS_TOKEN="t", META_PHONE_NUMBER_ID="999")
    assert asyncio.run(ProveedorMeta().enviar_documento("52811", b"x", "virus.exe")) is False


if __name__ == "__main__":
    pruebas = [f for n, f in list(globals().items()) if n.startswith("test_")]
    for prueba in pruebas:
        prueba()
        print(f"OK  {prueba.__name__}")
    print(f"\n{len(pruebas)} pruebas pasaron")
