"""#778: el juez ve el fragmento entero, no solo su inicio."""
import asyncio

from app.models.citation_link import EXCERPT_MAX_CHARS
from app.platform import citations as c
from app.platform.publication_gate import citation_judge as j

RELLENO = "Background text about the project and its history. " * 14  # ~700 caracteres
CLAVE = "NumPy supports vectorized operations on multidimensional arrays."


def _mapa(texto):
    return c.assign_cite_ids([{"doc_id": "d1", "chunk_index": 0, "text": texto}])


def test_el_extracto_conserva_el_final_del_fragmento():
    assert _mapa(RELLENO + CLAVE)["F1"]["extract"].endswith(CLAVE)


def test_el_extracto_no_pasa_del_limite_de_la_columna():
    assert len(_mapa("palabra " * 1000)["F1"]["extract"]) == EXCERPT_MAX_CHARS


def test_el_juez_recibe_el_extracto_completo(monkeypatch):
    prompts = []

    async def falso(prompt, **_):
        prompts.append(prompt)
        return '{"verdict": "supported", "rationale": "ok"}'

    monkeypatch.setattr(j, "resolve_judge", lambda *_: j.JudgeSetup("juez", 0.0, "redactor"))
    mapa = _mapa(RELLENO + CLAVE)
    out = c.extract_citations("NumPy supports vectorized operations [F1].", mapa)
    entrada = c.to_citation_inputs(out["citations"])[0]
    fila = {"claim": entrada.claim, "doc_id": entrada.doc_id, "excerpt": entrada.excerpt}

    assert asyncio.run(j.judge_links([fila], 0.25, call=falso)) == 1
    assert CLAVE in prompts[0]
