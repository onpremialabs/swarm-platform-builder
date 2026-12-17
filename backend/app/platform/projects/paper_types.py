"""Bloque `paper_types:` de `template.yaml` (SPEC-046 / T34.1, AC1).

Declara los tipos de paper que un proyecto sabe producir y cuál se usa cuando no se elige:

    paper_types:
      default: empirical
      types:
        - id: empirical                  # el tipo por defecto: SOLO `id` y `name`
          name: Empírico (IMRaD)
        - id: design_proposal
          name: Propuesta de diseño
          min_sources: 3                 # opcional; sin él, `research.min_sources`
          requires_components: true      # opcional; sin lista de componentes no se ejecuta
          unsourced_figures: true        # opcional; la compuerta bloquea cifras sin origen (AC17)
          sections:                      # en el orden en que van en el manuscrito
            - id: problem
              titles: {es: [Problema], en: [Problem]}
              origin: literature         # literature | author | summary | bibliography
            - id: preliminary_evidence
              titles: {es: [Evidencia preliminar], en: [Preliminary evidence]}
              origin: author
              optional: true             # si está, va en este lugar de la lista
              measurements: true         # opcional; recibe las tablas que el autor marca como mediciones
          forbidden_sections:            # obligatorio; `[]` si el tipo no prohíbe ninguna
            - id: results
              titles: {es: [Resultados], en: [Results]}
          subqueries:                    # al menos una por sección `literature`
            - section: problem
              question: "¿Qué problema abordan las fuentes sobre: {titulo}?"
          writer_instructions: |
            ...
          review_criteria: [...]

Las secciones del tipo por defecto son las de `gate.structure` y todo lo demás es el
comportamiento de siempre; por eso no admite ninguna otra clave, y por eso el bloque exige una
compuerta con sus títulos.

Sin bloque `paper_types:` el proyecto no tiene tipos y nada cambia (AC3). Se valida **al cargar
el proyecto**: un bloque roto es un `TemplateError`, no un fallo a mitad de la ejecución.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from string import Formatter
from typing import Any, Dict, List, Mapping, Optional, Tuple

#: Origen del contenido de una sección (AC20). `bibliography` es la lista de referencias, que
#: no escribe el Redactor.
ORIGIN_LITERATURE = "literature"
ORIGINS = (ORIGIN_LITERATURE, "author", "summary", "bibliography")

#: Idiomas en los que cada sección debe declarar sus títulos.
LANGUAGES = ("es", "en")

#: Marcador que sustituye el título del artículo en una sub-pregunta.
TITLE_FIELD = "titulo"

_ID = re.compile(r"^[a-z][a-z0-9_]{0,49}$")

_KEYS_BLOCK = ("default", "types")
_KEYS_DEFAULT_TYPE = ("id", "name")
_KEYS_TYPE_REQUIRED = (
    "id", "name", "sections", "forbidden_sections", "subqueries",
    "writer_instructions", "review_criteria",
)
_KEYS_TYPE = _KEYS_TYPE_REQUIRED + ("min_sources", "requires_components", "unsourced_figures")
_KEYS_SECTION = ("id", "titles", "origin", "optional", "measurements")
_KEYS_FORBIDDEN = ("id", "titles")
_KEYS_SUBQUERY = ("section", "question")


class PaperTypesConfigError(ValueError):
    """El bloque `paper_types` no es utilizable. El mensaje dice por qué."""


@dataclass(frozen=True)
class PaperSection:
    id: str
    titles: Mapping[str, Tuple[str, ...]]
    origin: str
    optional: bool = False
    #: Recibe las tablas que la persona marcó como «mediciones» (T34.8); solo una por tipo, y
    #: opcional: sin tablas así marcadas la sección no existe (AC18).
    measurements: bool = False


@dataclass(frozen=True)
class ForbiddenSection:
    id: str
    titles: Mapping[str, Tuple[str, ...]]


@dataclass(frozen=True)
class SubQuery:
    section: str
    question: str


@dataclass(frozen=True)
class PaperType:
    """Un tipo de paper. El tipo por defecto solo trae `id` y `name`."""

    id: str
    name: str
    sections: Tuple[PaperSection, ...] = ()
    forbidden_sections: Tuple[ForbiddenSection, ...] = ()
    subqueries: Tuple[SubQuery, ...] = ()
    writer_instructions: str = ""
    review_criteria: Tuple[str, ...] = ()
    #: `None` = el mínimo del proyecto (`research.min_sources`).
    min_sources: Optional[int] = None
    #: sin lista de componentes no se puede ejecutar con este tipo (AC8).
    requires_components: bool = False
    #: la compuerta bloquea cada cifra del cuerpo que no venga del material del autor ni de una
    #: fuente citada (AC17). Apagado por defecto: un tipo que no lo declara no cambia.
    unsourced_figures: bool = False


@dataclass(frozen=True)
class PaperTypes:
    default: str
    types: Tuple[PaperType, ...]

    def get(self, type_id: Optional[str] = None) -> PaperType:
        """El tipo `type_id`, o el de por defecto si es `None`. `KeyError` si no está declarado."""
        wanted = self.default if type_id is None else type_id
        for paper_type in self.types:
            if paper_type.id == wanted:
                return paper_type
        raise KeyError(f"Tipo de paper no declarado: {wanted!r}")


# ── Lectura ─────────────────────────────────────────────────────────────────

def _require(condition: bool, message: str) -> None:
    if not condition:
        raise PaperTypesConfigError(message)


def _keys(raw: Any, where: str, allowed: Tuple[str, ...], required: Tuple[str, ...]) -> None:
    _require(isinstance(raw, dict), f"'{where}' debe ser un mapa")
    unknown = sorted(str(k) for k in set(raw) - set(allowed))
    _require(
        not unknown,
        f"'{where}' tiene claves que no se reconocen: {', '.join(unknown)} "
        f"(se admiten: {', '.join(allowed)})",
    )
    missing = [k for k in required if k not in raw]
    _require(not missing, f"'{where}': falta {', '.join(repr(k) for k in missing)}")


def _text(raw: Any, where: str) -> str:
    _require(isinstance(raw, str) and bool(raw.strip()), f"'{where}' debe ser un texto no vacío")
    return raw.strip()


def _identifier(raw: Any, where: str) -> str:
    _require(
        isinstance(raw, str) and bool(_ID.match(raw)),
        f"'{where}' debe ser un identificador (minúsculas, cifras y '_', máximo 50), no {raw!r}",
    )
    return raw


def _list(raw: Any, where: str, allow_empty: bool = False) -> list:
    _require(
        isinstance(raw, list) and (allow_empty or bool(raw)),
        f"'{where}' debe ser una lista" + ("" if allow_empty else " no vacía"),
    )
    return raw


def _normalized(title: str) -> str:
    """Igual que compara la compuerta los encabezados: sin acentos, mayúsculas ni numeración."""
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"^[\d.\s)\-]+", "", text)
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def _titles(raw: Any, where: str) -> Dict[str, Tuple[str, ...]]:
    _keys(raw, where, LANGUAGES, LANGUAGES)
    titles: Dict[str, Tuple[str, ...]] = {}
    for language in LANGUAGES:
        values = tuple(
            _text(v, f"{where}.{language}") for v in _list(raw[language], f"{where}.{language}")
        )
        for value in values:
            _require(bool(_normalized(value)), f"'{where}.{language}': título no válido {value!r}")
        titles[language] = values
    return titles


def _claim(
    section_id: str, titles: Mapping[str, Tuple[str, ...]],
    ids: set, owners: Dict[str, str], where: str,
) -> None:
    """Ni un identificador ni un título pueden pertenecer a dos secciones del mismo tipo."""
    _require(section_id not in ids, f"'{where}': la sección '{section_id}' está repetida")
    ids.add(section_id)
    for values in titles.values():
        for value in values:
            owner = owners.setdefault(_normalized(value), section_id)
            _require(
                owner == section_id,
                f"'{where}': la sección '{section_id}' está repetida: el título {value!r} "
                f"ya es de '{owner}'",
            )


def _sections(raw: Any, where: str, ids: set, owners: Dict[str, str]) -> Tuple[PaperSection, ...]:
    sections: List[PaperSection] = []
    for index, entry in enumerate(_list(raw, where)):
        here = f"{where}[{index}]"
        _keys(entry, here, _KEYS_SECTION, ("id", "titles", "origin"))
        section_id = _identifier(entry["id"], f"{here}.id")
        titles = _titles(entry["titles"], f"{here}.titles")
        origin = entry["origin"]
        _require(
            origin in ORIGINS,
            f"'{here}.origin' debe ser uno de {', '.join(ORIGINS)}, no {origin!r}",
        )
        optional = entry.get("optional", False)
        _require(isinstance(optional, bool), f"'{here}.optional' debe ser true o false")
        measurements = entry.get("measurements", False)
        _require(isinstance(measurements, bool), f"'{here}.measurements' debe ser true o false")
        _require(
            not measurements or (optional and origin == "author"),
            f"'{here}.measurements' solo puede ir en una sección opcional con origen 'author'",
        )
        _claim(section_id, titles, ids, owners, here)
        sections.append(PaperSection(section_id, titles, origin, optional, measurements))
    _require(
        sum(1 for s in sections if s.measurements) <= 1,
        f"'{where}': solo una sección puede recibir las tablas de mediciones",
    )
    return tuple(sections)


def _forbidden(raw: Any, where: str, ids: set, owners: Dict[str, str]) -> Tuple[ForbiddenSection, ...]:
    forbidden: List[ForbiddenSection] = []
    for index, entry in enumerate(_list(raw, where, allow_empty=True)):
        here = f"{where}[{index}]"
        _keys(entry, here, _KEYS_FORBIDDEN, _KEYS_FORBIDDEN)
        section_id = _identifier(entry["id"], f"{here}.id")
        titles = _titles(entry["titles"], f"{here}.titles")
        _claim(section_id, titles, ids, owners, here)
        forbidden.append(ForbiddenSection(section_id, titles))
    return tuple(forbidden)


def _question(raw: Any, where: str) -> str:
    question = _text(raw, where)
    message = f"'{where}' debe contener {{{TITLE_FIELD}}} y ningún otro campo entre llaves"
    try:
        fields = [(name, spec, conv) for _, name, spec, conv in Formatter().parse(question)
                  if name is not None]
    except ValueError as error:
        raise PaperTypesConfigError(message) from error
    _require(bool(fields) and all(f == (TITLE_FIELD, "", None) for f in fields), message)
    return question


def _subqueries(raw: Any, where: str, sections: Tuple[PaperSection, ...]) -> Tuple[SubQuery, ...]:
    literature = [s.id for s in sections if s.origin == ORIGIN_LITERATURE]
    queries: List[SubQuery] = []
    for index, entry in enumerate(_list(raw, where)):
        here = f"{where}[{index}]"
        _keys(entry, here, _KEYS_SUBQUERY, _KEYS_SUBQUERY)
        section = entry["section"]
        _require(
            section in literature,
            f"'{here}.section' debe ser una sección de origen '{ORIGIN_LITERATURE}' del tipo, "
            f"no {section!r}",
        )
        queries.append(SubQuery(section, _question(entry["question"], f"{here}.question")))
    uncovered = [s for s in literature if s not in {q.section for q in queries}]
    _require(not uncovered, f"'{where}': falta una sub-pregunta para {', '.join(uncovered)}")
    return tuple(queries)


def _min_sources(raw: Any, where: str) -> Optional[int]:
    if raw is None:
        return None
    # `bool` es un `int` en Python: `true` no es un número.
    _require(
        isinstance(raw, int) and not isinstance(raw, bool) and raw >= 1,
        f"'{where}' debe ser un entero >= 1, no {raw!r}",
    )
    return raw


def _full_type(raw: dict, type_id: str, where: str) -> PaperType:
    _keys(raw, where, _KEYS_TYPE, _KEYS_TYPE_REQUIRED)
    ids: set = set()
    owners: Dict[str, str] = {}
    sections = _sections(raw["sections"], f"{where}.sections", ids, owners)
    criteria = _list(raw["review_criteria"], f"{where}.review_criteria")
    requires_components = raw.get("requires_components", False)
    _require(isinstance(requires_components, bool), f"'{where}.requires_components' debe ser true o false")
    unsourced_figures = raw.get("unsourced_figures", False)
    _require(isinstance(unsourced_figures, bool), f"'{where}.unsourced_figures' debe ser true o false")
    return PaperType(
        id=type_id,
        name=_text(raw["name"], f"{where}.name"),
        sections=sections,
        forbidden_sections=_forbidden(
            raw["forbidden_sections"], f"{where}.forbidden_sections", ids, owners,
        ),
        subqueries=_subqueries(raw["subqueries"], f"{where}.subqueries", sections),
        writer_instructions=_text(raw["writer_instructions"], f"{where}.writer_instructions"),
        review_criteria=tuple(_text(c, f"{where}.review_criteria") for c in criteria),
        min_sources=_min_sources(raw.get("min_sources"), f"{where}.min_sources"),
        requires_components=requires_components,
        unsourced_figures=unsourced_figures,
    )


def parse_paper_types(raw: Any, gate: Any) -> Optional[PaperTypes]:
    """Valida `paper_types:`. Sin bloque, `None`: el proyecto no tiene tipos.

    `gate` es la `GateConfig` ya cargada del proyecto (o `None`): de su `structure` salen las
    secciones del tipo por defecto.
    """
    if raw is None:
        return None
    _keys(raw, "paper_types", _KEYS_BLOCK, _KEYS_BLOCK)
    _require(
        gate is not None and bool(gate.titles),
        "'paper_types' necesita 'gate.structure' con sus títulos: son las secciones del tipo "
        "por defecto",
    )
    default = _identifier(raw["default"], "paper_types.default")
    entries = _list(raw["types"], "paper_types.types")

    types: List[PaperType] = []
    seen: set = set()
    for index, entry in enumerate(entries):
        where = f"paper_types.types[{index}]"
        _require(isinstance(entry, dict), f"'{where}' debe ser un mapa")
        type_id = _identifier(entry.get("id"), f"{where}.id")
        _require(type_id not in seen, f"'{where}': el tipo '{type_id}' está declarado dos veces")
        seen.add(type_id)
        if type_id == default:
            extra = sorted(str(k) for k in set(entry) - set(_KEYS_DEFAULT_TYPE))
            _require(
                not extra,
                f"'{where}': el tipo por defecto solo declara 'id' y 'name', no "
                f"{', '.join(extra)} (sus secciones son las de 'gate.structure')",
            )
            _keys(entry, where, _KEYS_DEFAULT_TYPE, _KEYS_DEFAULT_TYPE)
            types.append(PaperType(id=type_id, name=_text(entry["name"], f"{where}.name")))
        else:
            types.append(_full_type(entry, type_id, where))

    _require(default in seen, f"'paper_types.default' nombra un tipo que no existe: '{default}'")
    return PaperTypes(default=default, types=tuple(types))
