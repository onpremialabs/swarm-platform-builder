"""#749: cifras y significación estadística sin respaldo en las fuentes citadas."""
from app.platform.statistical_support import check_statistical_support

MAPA = {
    "F1": {"fragment_id": "f1", "extract": "La HbA1c bajó un 1,1 % en el grupo tratado frente al 0,3 % del control."},
    "F2": {"fragment_id": "f2", "extract": "La media de peso fue 82.4 kg (n = 120)."},
}
FRAGS = [
    {"fragment_id": "f1", "text": MAPA["F1"]["extract"]},
    {"fragment_id": "f2", "text": MAPA["F2"]["extract"]},
]


def _kinds(draft):
    return [(h["kind"], h["value"]) for h in check_statistical_support(draft, MAPA, FRAGS)]


def test_valor_p_sin_respaldo_se_senala():
    draft = ("La HbA1c bajó un 1,1 % [F1]. La diferencia fue estadísticamente significativa "
             "(p < 0.05) [F1].")
    kinds = _kinds(draft)
    assert ("p_value", "p 0.05") in kinds
    assert ("significance_claim", None) in kinds


def test_cifras_respaldadas_no_dan_aviso():
    assert _kinds("La HbA1c bajó un 1.1% frente al 0,3 % del control [F1]. En 2024 pesaban 82,4 kg [F2].") == []


def test_cifra_inventada_se_senala_contra_la_fuente_citada():
    # 82.4 está en F2, pero la frase cita F1: no vale.
    assert ("number", "82.4") in _kinds("El peso medio fue 82.4 kg [F1].")


def test_valor_p_presente_en_la_fuente_no_se_senala():
    mapa = {"F1": {"fragment_id": "f1", "extract": "El efecto fue significativo (p < 0.05)."}}
    assert check_statistical_support("El efecto fue significativo (p < 0.05) [F1].", mapa,
                                     [{"fragment_id": "f1", "text": mapa["F1"]["extract"]}]) == []


def test_numeracion_de_encabezados_y_listas_no_cuenta():
    assert _kinds("## 3. Resultados\n\n1. La HbA1c bajó [F1].") == []


def test_prompt_del_redactor_prohibe_significacion_sin_evidencia():
    from app.modules.agents.adapters import redactor
    assert "p < 0.05" in redactor._DEFAULT_TEMPLATE_ES and "ESTADÍSTICA" in redactor._DEFAULT_TEMPLATE_ES
    assert "STATISTICS" in redactor._DEFAULT_TEMPLATE_EN
