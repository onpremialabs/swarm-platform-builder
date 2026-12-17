import logging
import re
from typing import Dict, Any, List, Optional

from app.platform import paper_type_rules
from app.core.config import settings
from app.modules.agents.adapters.paper_latex import labels
from app.platform.capabilities.binding import provider
from app.platform.citation_style import EMPTY_VALUES as _EMPTY_VALUES, convert_citation_markers
from app.platform.citations import MARKER_RE
from app.platform.llm import call_llm, resolve_agent_model, resolve_agent_temperature
from app.platform.projects.profiles import with_project_instructions
from app.platform.manuscript import (
    is_lossless,
    split_chunks,
    split_references_section,
    structure_counts,
)
from app.platform.publication_gate.references import (
    check_reference_structure,
    is_author_supplied,
    is_citable,
    missing_fields,
)

logger = logging.getLogger(__name__)

_FORMAT_LABELS = {
    "apa": "APA 7th edition",
    "ieee": "IEEE",
    "vancouver": "Vancouver",
    "chicago": "Chicago 17th edition",
    "nature": "Nature / NLM numbered",
    "acl": "ACL (conference)",
}

_FORMAT_INSTRUCTIONS = {
    "apa": "Use APA 7th edition style for in-text citations: (Author, Year). Do NOT generate the References list.",
    "ieee": "Use IEEE style for in-text citations: bracketed sequential numbers [1], [2]. Do NOT generate the References list.",
    "vancouver": "Use Vancouver style for in-text citations: sequential numbers. Do NOT generate the References list.",
    "chicago": "Use Chicago 17th edition style for in-text citations: (Author Year). Do NOT generate the References list.",
    "nature": "Use Nature numbered style for in-text citations: superscript sequential numbers. Do NOT generate the References list.",
    "acl": "Use ACL conference style for in-text citations: author-year, (Author et al., Year) or Author et al. (Year). Do NOT generate the References list.",
}

# Ventana con la que se llama al modelo y lo que cabe de manuscrito en ella. Con `num_ctx` de
# 4096 tokens, prompt incluido, y una salida del mismo tamaño que la entrada, caben unos 1800
# tokens de texto por llamada: a ~3 caracteres por token son ~5400. Se deja margen. Un trozo
# mayor NO se manda recortado (SPEC-044/AC5): se deja como está.
_NUM_CTX = 4096
_MAX_CHARS_PER_CALL = 4000


def _clean_source_fields(s: dict) -> tuple:
    """Normalise a source dict: blank out placeholder values and resolve a real
    (http/doi) link, ignoring internal pseudo-URLs like local:// or synthesis://."""
    def _val(key: str) -> str:
        v = str(s.get(key, "") or "").strip()
        return "" if v.lower() in _EMPTY_VALUES else v

    title = _val("title") or "Documento sin título"
    authors = _val("authors")
    journal = _val("journal")
    year = _val("year")
    doi = _val("doi")
    url = _val("url")

    if doi:
        link = f"https://doi.org/{doi}"
    elif url.startswith("http://") or url.startswith("https://"):
        link = url
    else:
        link = ""
    return title, authors, journal, year, link


def _finalize(parts: list, link: str) -> str:
    """Join non-empty segments, tidy punctuation, ensure a terminal period, then
    append the link."""
    ref = " ".join(p for p in parts if p).strip()
    ref = ref.rstrip(", ")               # drop a dangling comma (e.g. empty year)
    ref = re.sub(r"\s*,\s*\.", ".", ref)  # ", ." -> "."
    # Already terminated if it ends with a period or a quoted period (e.g. Chicago title).
    if ref and not ref.endswith(".") and not ref.endswith('."'):
        ref += "."
    ref = re.sub(r"\.{2,}", ".", ref)     # collapse duplicate periods
    if link:
        ref += f" {link}"
    return ref


#: Etiqueta de Referencias para un documento «aportado por el autor» (SPEC-032 AC17, ADR-0013).
AUTHOR_SUPPLIED_LABEL = "documento aportado por el autor, sin identificador"


def format_source_deterministic(s: dict, style: str, index: int) -> str:
    """Format a single source, labelling those the author supplied without an identifier."""
    ref = _format_source_base(s, style, index)
    if is_author_supplied(s):
        doc_type = str(s.get("document_type") or "").strip()
        detalle = f"{AUTHOR_SUPPLIED_LABEL}" + (f"; {doc_type}" if doc_type else "")
        ref = f"{ref} [{detalle}]"
    return ref


def _format_source_base(s: dict, style: str, index: int) -> str:
    """Format a single source into a bibliography citation deterministically.

    Missing fields (authors, year, journal) are omitted rather than rendered as
    'N/A', and only real http/doi links are appended.
    """
    title, authors, journal, year, link = _clean_source_fields(s)

    if style == "apa":
        if authors and year:
            lead = f"{authors} ({year})."
        elif authors:
            lead = f"{authors}."
        elif year:
            lead = f"({year})."
        else:
            lead = ""
        return _finalize([lead, f"*{title}*.", (f"{journal}." if journal else "")], link)
    elif style == "ieee":
        parts = [f"[{index}]"]
        if authors:
            parts.append(f"{authors},")
        parts.append(f"\"{title},\"")
        if journal:
            parts.append(f"*{journal}*,")
        if year:
            parts.append(year)
        return _finalize(parts, link)
    elif style == "vancouver":
        parts = [f"{index}."]
        if authors:
            parts.append(f"{authors}.")
        parts.append(f"{title}.")
        if journal:
            parts.append(f"{journal}.")
        if year:
            parts.append(f"{year}.")
        return _finalize(parts, link)
    elif style == "chicago":
        if authors and year:
            lead = f"{authors}. {year}."
        elif authors:
            lead = f"{authors}."
        elif year:
            lead = f"{year}."
        else:
            lead = ""
        return _finalize([lead, f"\"{title}.\"", (f"*{journal}*." if journal else "")], link)
    elif style == "acl":
        # ACL Anthology: autor-año sin numerar ("Autores. Año. *Título*. Journal.").
        # Sin esta rama caía al `else` numerado, contradiciendo su propia
        # instrucción de cita en texto —(Autor et al., Año)— y dejando el paper
        # con citas autor-año y una bibliografía [1], [2].
        parts = []
        if authors:
            parts.append(f"{authors}.")
        if year:
            parts.append(f"{year}.")
        parts.append(f"*{title}*.")
        if journal:
            parts.append(f"In {journal}.")
        return _finalize(parts, link)
    elif style == "nature":
        parts = [f"{index}."]
        if authors:
            parts.append(f"{authors}.")
        parts.append(f"{title}.")
        if journal:
            parts.append(f"*{journal}*")
        if year:
            parts.append(f"({year}).")
        return _finalize(parts, link)
    else:
        parts = [f"[{index}]"]
        if authors:
            parts.append(f"{authors}.")
        parts.append(f"{title}.")
        if year:
            parts.append(f"{year}.")
        return _finalize(parts, link)


def clean_references_section(text: str) -> str:
    """Quita la lista de referencias del texto, y SOLO la lista.

    Elimina el bloque que empieza en la última cabecera «Referencias/Bibliografía» y llega hasta
    la siguiente cabecera de igual o mayor nivel; lo que vaya después (un apéndice, por ejemplo)
    se conserva (SPEC-044/AC6). Los modelos pequeños emiten a veces una línea «Referencias» sin
    `#` con citas inventadas, que también se retiran.
    """
    before, after = split_references_section(text)
    return before + (f"\n\n{after}" if after else "")


_REFUSAL_PATTERNS = (
    "i can't provide",
    "i cannot provide",
    "i'm unable",
    "i am unable",
    "here's how to",
    "here is how to",
    "follow these steps",
    "to format the manuscript",
    "you can follow",
    "you should follow",
)


def _build_references(state: Dict[str, Any], log) -> tuple:
    """Bibliografía determinista y el índice que liga cada documento a su número.

    Devuelve `(fuentes_únicas, refs_por_doc, problemas)`. Una fuente incompleta no se imprime
    y se informa (SPEC-032/AC2). `refs_por_doc[doc_id] = (n, fuente)` es lo que permite escribir
    en el texto el mismo número, o el mismo autor-año, que lleva la bibliografía.
    """
    sources = [s for s in (state.get("sources") or []) if is_citable(s)]
    reference_issues = check_reference_structure(sources).evidence
    incomplete = {id(s) for s in sources if missing_fields(s)}
    if incomplete:
        log(
            f"⚠️ {len(incomplete)} fuente(s) incompleta(s) no se imprimen en la bibliografía: "
            + "; ".join(
                f"{e['title']} (falta: {', '.join(e['missing'])})" for e in reference_issues
            ),
            "warning",
        )
    sources = [s for s in sources if id(s) not in incomplete]

    unique_sources: List[Dict[str, Any]] = []
    refs_by_doc: Dict[str, tuple] = {}
    index_by_url: Dict[str, int] = {}
    for s in sources:
        url = s.get("url")
        if url and url in index_by_url:
            idx = index_by_url[url]
        else:
            unique_sources.append(s)
            idx = len(unique_sources)
            if url:
                index_by_url[url] = idx
        if s.get("doc_id") is not None:
            refs_by_doc[str(s["doc_id"])] = (idx, unique_sources[idx - 1])
    return unique_sources, refs_by_doc, reference_issues


async def _rewrite_with_llm(
    text: str, *, format_label: str, instruction: str, state: Dict[str, Any],
    model: str, temperature: Optional[float], log, report: Dict[str, Any],
) -> str:
    """Respaldo para un texto SIN marcadores `[F#]`: reescribe solo sus citas, trozo a trozo.

    Cada trozo se manda entero y cabe en la ventana (nunca recortado) y su resultado solo se
    acepta si, retiradas las marcas de cita, es idéntico al original (SPEC-044/AC2, AC5). Un trozo
    que el modelo omite, resume o altera, o que es demasiado largo para enviarlo, se deja como
    estaba.
    """
    out: List[str] = []
    for chunk in split_chunks(text, _MAX_CHARS_PER_CALL):
        if not chunk.text.strip():
            out.append(chunk.text)
            continue
        if not chunk.sendable:
            report["chunks_kept_too_long"] += 1
            out.append(chunk.text)
            continue
        prompt = (
            f"You are a scientific manuscript formatter. Rewrite the manuscript section below "
            f"applying {format_label} in-text citation style.\n\n"
            f"MANDATORY RULES:\n"
            f"1. Copy the ENTIRE section verbatim, preserving every paragraph, heading, and sentence. "
            f"Do not summarize, shorten, reorder, translate or rephrase anything.\n"
            f"2. Only modify in-text citations to match {format_label}.\n"
            f"3. Do NOT output a 'References', 'Referencias', 'Bibliography' or 'Bibliografía' section.\n"
            f"4. Do NOT write explanations, steps, guides, or commentary of any kind.\n"
            f"5. Do NOT start with 'I can', 'I will', 'Here is', 'Sure', or any similar phrase.\n"
            f"6. Begin your output directly with the first line of the section.\n\n"
            f"In-text citation rules:\n{instruction}\n\n"
            f"--- SECTION START ---\n{chunk.text.strip()}\n--- SECTION END ---\n\n"
            f"Output the reformatted section now:"
        )
        prompt = with_project_instructions("formateador", prompt)
        try:
            formatear = provider(state, "llm", call_llm)
            result = await formatear(
                prompt, model=model, timeout=300.0, num_ctx=_NUM_CTX, keep_alive=0,
                temperature=temperature,
            )
        except Exception as exc:
            logger.warning("Formateador LLM call failed: %s; keeping the original section.", exc)
            report["llm_errors"] += 1
            out.append(chunk.text)
            continue
        lowered = (result or "").lower()
        if not result or any(p in lowered for p in _REFUSAL_PATTERNS):
            report["llm_chunks_discarded"] += 1
            out.append(chunk.text)
            continue
        check = is_lossless(chunk.text, result)
        if not check.ok:
            logger.warning("Formateador: salida del LLM descartada (%s).", check.reason)
            report["llm_chunks_discarded"] += 1
            out.append(chunk.text)
            continue
        lead = chunk.text[: len(chunk.text) - len(chunk.text.lstrip())]
        trail = chunk.text[len(chunk.text.rstrip()):]
        out.append(lead + result.strip() + trail)
        report["llm_chunks_accepted"] += 1
    return "".join(out)


async def run_formateador(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Formateador Agent.
    Applies a specific scientific citation format (APA, IEEE, Vancouver, Chicago, Nature, ACL)
    to the draft and appends the bibliography, built deterministically from the state's
    'sources' list.

    SPEC-044 (parte A): el Formateador **nunca elimina ni altera texto**. Solo cambia las marcas
    de cita y añade la bibliografía, y lo comprueba en cada ejecución:

    * si el borrador lleva marcadores `[F#]` (el contrato del Redactor), las citas se convierten en
      código, sin modelo;
    * si no los lleva, un modelo puede reescribir las citas trozo a trozo, y su salida solo se
      acepta si, sin las marcas de cita, es idéntica al original.
    """
    draft_text = state.get("draft_text") or ""
    if not draft_text:
        return {"formatted_text": ""}

    # Resolve format: agent_settings → state → default
    agent_cfg = (state.get("agent_settings") or {}).get("formateador", {})
    scientific_format = (
        agent_cfg.get("scientific_format")
        or state.get("scientific_format")
        or "apa"
    ).lower()

    # Resolve model: provider-aware per-agent resolution (SPEC-023/T12.3)
    model = resolve_agent_model("formateador", state.get("agent_settings"))
    # Temperatura del agente (perfil o ajustes de la ejecución). Hasta ahora se
    # guardaba y no llegaba a ningún proveedor: era un control de la interfaz
    # que no hacía nada.
    temperature = resolve_agent_temperature("formateador", state.get("agent_settings"))

    format_label = _FORMAT_LABELS.get(scientific_format, scientific_format.upper())
    instruction = _FORMAT_INSTRUCTIONS.get(
        scientific_format,
        "Format in-text citations in APA 7th edition style.",
    )
    log = state.get("_log") or (lambda msg, level="info": None)

    logger.info(f"Running Formateador — format: {scientific_format}, model: {model}")
    log(f"📄 Aplicando formato bibliográfico determinista ({format_label})...")

    # 1. Separa el cuerpo de la lista de referencias que ya trajera; lo posterior (un apéndice) se
    #    conserva y la bibliografía nueva se coloca entre ambos.
    before, after = split_references_section(draft_text)
    original_body = before + (f"\n\n{after}" if after else "")
    headings_in, paragraphs_in = structure_counts(original_body)

    # 2. Bibliografía determinista y su índice por documento.
    unique_sources, refs_by_doc, reference_issues = _build_references(state, log)

    # 3. Citas del texto.
    report: Dict[str, Any] = {
        "path": "", "headings_in": headings_in, "paragraphs_in": paragraphs_in,
        "citations_converted": 0, "unresolved_markers": [],
        "llm_chunks_accepted": 0, "llm_chunks_discarded": 0, "chunks_kept_too_long": 0,
        "llm_errors": 0, "fell_back_to_original": False,
    }
    if MARKER_RE.search(original_body):
        report["path"] = "deterministic"
        cite_map = state.get("citation_map") or {}
        converted_before = convert_citation_markers(before, cite_map, refs_by_doc, scientific_format)
        converted_after = convert_citation_markers(after, cite_map, refs_by_doc, scientific_format)
        body_before, body_after = converted_before.text, converted_after.text
        report["citations_converted"] = converted_before.converted + converted_after.converted
        report["unresolved_markers"] = list(dict.fromkeys(
            converted_before.unresolved + converted_after.unresolved
        ))
        if report["unresolved_markers"]:
            log(
                "⚠️ Cita(s) sin resolver, se dejan como están en el texto: "
                + ", ".join(report["unresolved_markers"]),
                "warning",
            )
    else:
        report["path"] = "llm"
        common = dict(
            format_label=format_label, instruction=instruction, state=state,
            model=model, temperature=temperature, log=log, report=report,
        )
        body_before = await _rewrite_with_llm(before, **common)
        body_after = await _rewrite_with_llm(after, **common) if after else ""
        if report["llm_chunks_discarded"]:
            log(
                f"⚠️ {report['llm_chunks_discarded']} trozo(s) reescritos por el modelo se "
                "descartaron por no conservar el texto; se mantiene el original.",
                "warning",
            )

    # 4. Red de seguridad (AC1): sea cual sea el camino, el cuerpo tiene que ser el original salvo
    #    las marcas de cita. Si no lo es, se publica el original, no una versión recortada.
    check = is_lossless(original_body, body_before + (f"\n\n{body_after}" if body_after else ""))
    if not check.ok:
        logger.error("Formateador: el resultado no conserva el texto (%s); se usa el original.", check.reason)
        log(f"⚠️ El resultado del formato no conservaba el texto ({check.reason}); se mantiene el original.", "warning")
        body_before, body_after = before, after
        report["fell_back_to_original"] = True
    headings_out, paragraphs_out = structure_counts(
        body_before + (f"\n\n{body_after}" if body_after else "")
    )
    report.update(headings_out=headings_out, paragraphs_out=paragraphs_out)
    log(
        f"🧾 Texto íntegro: {headings_out}/{headings_in} cabecera(s), "
        f"{paragraphs_out}/{paragraphs_in} párrafo(s) (camino: {report['path']})."
    )

    # 5. Bibliografía determinista, entre el cuerpo y lo que fuera tras las referencias.
    formatted_refs = [
        format_source_deterministic(source, scientific_format, idx)
        for idx, source in enumerate(unique_sources, start=1)
    ]
    tail = f"\n\n{body_after}" if body_after.strip() else ""
    if formatted_refs:
        # El titulo sigue el idioma en que escribio el Redactor, no el estilo de cita (#803).
        writer_cfg = (state.get("agent_settings") or {}).get("redactor", {})
        ref_title = labels(writer_cfg.get("output_language"))["references"]
        # Two trailing spaces force a markdown hard line-break so each reference
        # renders on its own line instead of collapsing into one paragraph.
        refs_md = "  \n".join(formatted_refs)
        final_text = f"{body_before}\n\n## {ref_title}\n\n{refs_md}{tail}"
        log(f"✅ Formato bibliográfico determinista aplicado: {len(formatted_refs)} fuentes indexadas.")
    else:
        final_text = f"{body_before}{tail}"
        log("ℹ️ No se encontraron fuentes en el estado del artículo para generar la bibliografía.")

    # SPEC-046/AC6: el manuscrito declara su tipo en la cabecera.
    paper_type = paper_type_rules.type_of_state(state)
    if paper_type is not None:
        final_text = paper_type_rules.declare_type(
            final_text, paper_type, paper_type_rules.output_language(state))

    return {
        "formatted_text": final_text,
        "scientific_format": scientific_format,
        "reference_issues": reference_issues,
        "formatter_report": report,
    }
