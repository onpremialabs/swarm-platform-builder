"""El juez avisa de su avance y no descarga el modelo entre citas (#838)."""
import asyncio

from app.platform.publication_gate import citation_judge as j


def test_progreso_y_descarga_solo_al_final():
    texto = "El proxy de la versión actual registra, bloquea o retiene llamadas."
    filas = [{"doc_id": "d", "claim": texto, "excerpt": texto} for _ in range(3)]
    avance, keep_alive = [], []

    async def juez(_prompt, **kwargs):
        keep_alive.append(kwargs["keep_alive"])
        return '{"verdict": "supported", "rationale": "coincide"}'

    n = asyncio.run(j.judge_links(filas, 0.25, call=juez, progress=lambda a, b: avance.append((a, b))))

    assert n == 3
    assert avance == [(1, 3), (2, 3), (3, 3)]
    assert keep_alive == [j._KEEP_ALIVE_S, j._KEEP_ALIVE_S, 0]
