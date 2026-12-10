"""#771 — con Ollama, `system_prompt` llega al modelo.

`call_llm` y `call_llm_stream` lo aceptaban y no lo pasaban: el juez de citas
respondía en prosa y toda cita quedaba sin verificar.
"""
import pytest

import app.platform.llm as llm
from test_ollama_thinking import _cliente, _ollama_sin_esperas  # noqa: F401  (fixture autouse)


@pytest.mark.asyncio
@pytest.mark.parametrize("sistema", ["Responde solo JSON.", None])
async def test_call_llm_envia_system_solo_si_lo_hay(monkeypatch, sistema):
    capturado = {}
    monkeypatch.setattr(llm.httpx, "AsyncClient", _cliente(capturado, datos={"response": "ok"}))

    await llm.call_llm("hola", model="m", system_prompt=sistema)

    payload = capturado["payloads"][0]
    assert payload.get("system") == sistema
    assert ("system" in payload) is bool(sistema)
    assert payload["prompt"] == "hola"


@pytest.mark.asyncio
@pytest.mark.parametrize("sistema", ["Responde solo JSON.", None])
async def test_call_llm_stream_envia_system_solo_si_lo_hay(monkeypatch, sistema):
    capturado = {}
    chunks = [{"response": "ok"}, {"done": True, "done_reason": "stop"}]
    monkeypatch.setattr(llm.httpx, "AsyncClient", _cliente(capturado, chunks=chunks))

    [t async for t in llm.call_llm_stream("hola", model="m", system_prompt=sistema)]

    payload = capturado["payloads"][0]
    assert payload.get("system") == sistema
    assert ("system" in payload) is bool(sistema)
    assert payload["prompt"] == "hola"
