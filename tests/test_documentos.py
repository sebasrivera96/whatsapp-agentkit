# tests/test_documentos.py — Envío de carátulas como adjunto de WhatsApp
# Ejecutar: python tests/test_documentos.py  (sin red: todo el HTTP está simulado)

import os
import sys
import asyncio
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

from agent.conversation_manager import ConversationState
from agent.tools import dispatch_tool, elegir_caratula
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


# ── Selección de carátula entre todos los archivos de la póliza ──────────────
# Nombres reales de SICAS (IDCli=212, 3-dic-2026): GetFilesAdv solo regresaba
# el archivo llamado igual que la póliza; GetFiles regresa la carpeta completa.

def _arch(*nombres):
    return [
        {"FileName": n.rsplit(".", 1)[0], "Ext": n.rsplit(".", 1)[1], "PathWWW": f"https://sicas.test/{n}"}
        for n in nombres
    ]


def _nombre(f):
    return f"{f['FileName']}.{f['Ext']}"


def test_caratula_nombre_igual_a_poliza():
    archivos = _arch("9085AD02.pdf", "Credencial GMM Alejandra Rivera 2026.pdf")
    assert _nombre(elegir_caratula(archivos, "9085AD02")) == "9085AD02.pdf"


def test_caratula_por_palabra_caratula():
    archivos = _arch("B7645711.xml", "Caratula.pdf", "Comprobante de pago.pdf", "Pago en linea.jpeg")
    assert _nombre(elegir_caratula(archivos, "RCGE419")) == "Caratula.pdf"


def test_caratula_numero_con_anio_y_palabra_poliza():
    archivos = _arch(
        "Duplicado de poliza.pdf", "endoso cambio en forma de pago Ale.pdf",
        "Endoso correccion de beneficiario.pdf", "Poliza 1012767H Ale 2021.pdf",
        "Tabla de Valores Garantizados (1).pdf",
    )
    assert _nombre(elegir_caratula(archivos, "1012767H/2026")) == "Poliza 1012767H Ale 2021.pdf"


def test_caratula_solo_zip_no_se_elige():
    assert elegir_caratula(_arch("VI0002935835 (2).zip"), "VI0002935835") is None


def test_caratula_sin_pista_no_se_adivina():
    assert elegir_caratula(_arch("Comprobante de pago.pdf", "scan001.pdf"), "ABC123") is None


class _SicasCarpeta:
    async def get_policy_document_link(self, id_docto):
        return _arch("B7645711.xml", "Caratula.pdf", "Comprobante de pago.pdf", "Pago en linea.jpeg")


def test_obtener_documento_envia_caratula_y_lista_los_demas():
    state = ConversationState(phone="5218100000000", sicas=_SicasCarpeta())
    r = asyncio.run(dispatch_tool("obtener_documento", {"id_docto": 6504, "numero_poliza": "RCGE419"}, state, {}))
    assert r["archivos"] == ["Caratula.pdf"]
    assert "Comprobante de pago.pdf" in r["otros_archivos"]
    assert "B7645711.xml" not in r["otros_archivos"]          # no se puede enviar por WhatsApp
    assert [d["nombre"] for d in state.documentos_pendientes] == ["Caratula.pdf"]


def test_obtener_documento_archivo_especifico():
    state = ConversationState(phone="5218100000000", sicas=_SicasCarpeta())
    r = asyncio.run(dispatch_tool(
        "obtener_documento",
        {"id_docto": 6504, "numero_poliza": "RCGE419", "archivo": "comprobante de pago.pdf"}, state, {},
    ))
    assert r["archivos"] == ["Comprobante de pago.pdf"]
    assert [d["nombre"] for d in state.documentos_pendientes] == ["Comprobante de pago.pdf"]


class _SicasSinCaratula:
    async def get_policy_document_link(self, id_docto):
        return _arch("scan001.pdf", "VI0002935835 (2).zip")


def test_obtener_documento_sin_caratula_no_envia_nada():
    state = ConversationState(phone="5218100000000", sicas=_SicasSinCaratula())
    r = asyncio.run(dispatch_tool("obtener_documento", {"id_docto": 1, "numero_poliza": "VI0002935835"}, state, {}))
    assert r["archivos"] == []
    assert r["otros_archivos"] == ["scan001.pdf"]
    assert r["no_enviables"] == ["VI0002935835 (2).zip"]
    assert state.documentos_pendientes == []


if __name__ == "__main__":
    pruebas = [f for n, f in list(globals().items()) if n.startswith("test_")]
    for prueba in pruebas:
        prueba()
        print(f"OK  {prueba.__name__}")
    print(f"\n{len(pruebas)} pruebas pasaron")
