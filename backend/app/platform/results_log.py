"""Log de resultados del autor: parseo, identificadores estables y huella (SPEC-033 / T21.3, AC3).

Formatos: CSV (una tabla), JSON y Markdown (varias tablas y métricas). Cada tabla recibe `T1, T2…`
y cada métrica `M1, M2…` **en orden de aparición**, así que el mismo fichero da siempre los mismos
identificadores y las mismas huellas (`models.results_item.content_sha256`). Subir otro log
sustituye al anterior: los identificadores se reasignan por orden y la huella delata lo que cambió.

Se guarda el contenido extraído, nunca el fichero ni nada que se ejecute. Límites: tamaño del
fichero, número de tablas y métricas, celdas por tabla y en total, y longitud de celda.

JSON admitido: `{"tables": [{"name", "columns", "rows"}], "metrics": [{"name", "value", "unit"}]}`;
un objeto plano de escalares son métricas; una lista de objetos es una tabla.
Markdown: tablas con tuberías (la etiqueta es el encabezado o línea previa) y viñetas
`- nombre: valor [unidad]` con valor numérico como métricas.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any, Dict, List

from app.models.results_item import content_sha256
from app.platform.uploads import sniff_type

ALLOWED_EXTENSIONS = {".csv", ".json", ".md"}
MAX_BYTES = 2 * 1024 * 1024
MAX_TABLES = 50
MAX_METRICS = 200
MAX_CELLS_PER_TABLE = 5_000
MAX_CELLS_TOTAL = 50_000
MAX_CELL_CHARS = 500
MAX_LABEL = 255

LIMITS = {
    "max_bytes": MAX_BYTES, "max_tables": MAX_TABLES, "max_metrics": MAX_METRICS,
    "max_cells_per_table": MAX_CELLS_PER_TABLE, "max_cells_total": MAX_CELLS_TOTAL,
    "max_cell_chars": MAX_CELL_CHARS,
}


class ResultsError(Exception):
    """El log no se puede guardar; `status` es el código HTTP."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    @property
    def detail(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message}


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = str(value) if not isinstance(value, (dict, list)) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\x00", "").strip()
    if len(text) > MAX_CELL_CHARS:
        raise ResultsError(422, "results_cell_too_long", f"Una celda supera {MAX_CELL_CHARS} caracteres")
    return text


def _table(label: str, columns: List[Any], rows: List[List[Any]]) -> Dict[str, Any]:
    columns = [str(_cell(c) if c is not None else "") for c in columns]
    if not columns:
        raise ResultsError(422, "results_table_empty", f"La tabla '{label}' no tiene columnas")
    clean = []
    for row in rows:
        row = [_cell(c) for c in list(row)[:len(columns)]]
        clean.append(row + [""] * (len(columns) - len(row)))
    if len(clean) * len(columns) > MAX_CELLS_PER_TABLE:
        raise ResultsError(422, "results_table_too_large",
                           f"La tabla '{label}' supera {MAX_CELLS_PER_TABLE} celdas")
    return {"kind": "table", "label": label[:MAX_LABEL],
            "content": {"columns": columns, "rows": clean}}


def _metric(name: Any, value: Any, unit: Any = None) -> Dict[str, Any]:
    name = str(name or "").strip()
    if not name:
        raise ResultsError(422, "results_metric_unnamed", "Una métrica no tiene nombre")
    unit = _cell(unit) if unit not in (None, "") else None
    return {"kind": "metric", "label": name[:MAX_LABEL], "content": {"value": _cell(value), "unit": unit}}


def _from_csv(text: str, label: str) -> List[Dict[str, Any]]:
    try:
        sample = text[:4096]
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample.count("\n") else csv.excel
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise ResultsError(422, "results_empty", "El CSV no tiene filas")
    return [_table(label, rows[0], rows[1:])]


def _from_json(text: str, label: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ResultsError(422, "results_unreadable", "El JSON no es válido") from error
    items: List[Dict[str, Any]] = []

    def rows_of(records: list) -> tuple:
        cols: List[str] = []
        for r in records:
            cols.extend(k for k in r if k not in cols)
        return cols, [[r.get(c) for c in cols] for r in records]

    if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
        cols, rows = rows_of(data)
        return [_table(label, cols, rows)]
    if not isinstance(data, dict):
        raise ResultsError(422, "results_unreadable", "El JSON debe ser un objeto o una lista de objetos")
    if "tables" in data or "metrics" in data:
        for i, t in enumerate(data.get("tables") or [], 1):
            if not isinstance(t, dict):
                raise ResultsError(422, "results_unreadable", "Cada tabla debe ser un objeto")
            name = t.get("name") or f"{label} {i}"
            if isinstance(t.get("rows"), list) and t["rows"] and all(isinstance(r, dict) for r in t["rows"]):
                cols, rows = rows_of(t["rows"])
            else:
                cols, rows = t.get("columns") or [], t.get("rows") or []
            if not isinstance(cols, list) or not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
                raise ResultsError(422, "results_unreadable", f"La tabla '{name}' no tiene columnas/filas válidas")
            items.append(_table(str(name), cols, rows))
        metrics = data.get("metrics") or []
        if isinstance(metrics, dict):
            metrics = [{"name": k, "value": v} for k, v in metrics.items()]
        for m in metrics:
            if not isinstance(m, dict):
                raise ResultsError(422, "results_unreadable", "Cada métrica debe ser un objeto")
            items.append(_metric(m.get("name"), m.get("value"), m.get("unit")))
        return items
    for k, v in data.items():
        if isinstance(v, (dict, list)):
            raise ResultsError(422, "results_unreadable",
                               "Usa {\"tables\": [...], \"metrics\": [...]} para datos anidados")
        items.append(_metric(k, v))
    return items


_ROW = re.compile(r"^\s*\|.*\|\s*$")
_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_METRIC = re.compile(r"^\s*[-*+]\s+(?P<n>[^:=|]{1,100}?)\s*[:=]\s*(?P<v>[-+]?\d[\d.,]*(?:[eE][-+]?\d+)?)\s*(?P<u>%|[^\s\d][^\n]{0,30})?\s*$")


def _split_row(line: str) -> List[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _from_markdown(text: str, label: str) -> List[Dict[str, Any]]:
    lines = text.splitlines()
    items: List[Dict[str, Any]] = []
    caption = label
    i = 0
    while i < len(lines):
        line = lines[i]
        if _ROW.match(line) and i + 1 < len(lines) and _SEP.match(lines[i + 1]) and "|" in lines[i + 1]:
            header = _split_row(line)
            rows = []
            i += 2
            while i < len(lines) and _ROW.match(lines[i]):
                rows.append(_split_row(lines[i]))
                i += 1
            items.append(_table(caption, header, rows))
            caption = label
            continue
        heading = line.strip().lstrip("#").strip() if line.strip() else ""
        if heading and not _METRIC.match(line):
            caption = heading.strip("*_ ").rstrip(":")[:MAX_LABEL] or label
        m = _METRIC.match(line)
        if m:
            items.append(_metric(m["n"].strip("*_ "), m["v"], (m["u"] or "").strip() or None))
        i += 1
    return items


def parse(filename: str, raw: bytes) -> List[Dict[str, Any]]:
    """Valida el fichero y devuelve los elementos `{kind, label, content}` en orden de aparición."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ResultsError(415, "results_format_unsupported",
                           "El log de resultados debe ser CSV (.csv), JSON (.json) o Markdown (.md)")
    if len(raw) > MAX_BYTES:
        raise ResultsError(413, "results_too_large", "Archivo demasiado grande (máx. 2 MB)")
    if sniff_type(raw) != "text":
        raise ResultsError(400, "results_unreadable", "El contenido no es texto plano legible")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ResultsError(400, "results_unreadable", "El archivo debe estar en UTF-8") from error
    label = Path(filename).stem[:MAX_LABEL] or "resultados"
    items = {".csv": _from_csv, ".json": _from_json, ".md": _from_markdown}[ext](text, label)
    if not items:
        raise ResultsError(422, "results_empty", "No se encontraron tablas ni métricas en el archivo")
    tables = [i for i in items if i["kind"] == "table"]
    if len(tables) > MAX_TABLES or len(items) - len(tables) > MAX_METRICS:
        raise ResultsError(422, "results_too_many_items",
                           f"Máximo {MAX_TABLES} tablas y {MAX_METRICS} métricas por log")
    cells = sum(len(t["content"]["rows"]) * len(t["content"]["columns"]) for t in tables)
    if cells > MAX_CELLS_TOTAL:
        raise ResultsError(422, "results_too_many_cells", f"Máximo {MAX_CELLS_TOTAL} celdas en total")
    return items


def assign(items: List[Dict[str, Any]], filename: str, raw: bytes) -> List[Dict[str, Any]]:
    """Añade `item_key` (`T1`, `M1`…), `content_sha256` y el origen a cada elemento."""
    source = Path(filename or "resultados").name[:255]
    source_sha = hashlib.sha256(raw).hexdigest()
    counters = {"table": 0, "metric": 0}
    out = []
    for item in items:
        counters[item["kind"]] += 1
        prefix = "T" if item["kind"] == "table" else "M"
        out.append({**item, "item_key": f"{prefix}{counters[item['kind']]}",
                    "content_sha256": content_sha256(item["content"]),
                    "source_filename": source, "source_sha256": source_sha})
    return out


def serialize(row: Any) -> Dict[str, Any]:
    return {
        "item_key": row.item_key, "kind": row.kind, "label": row.label, "content": row.content,
        "content_sha256": row.content_sha256, "source_filename": row.source_filename,
        "source_sha256": row.source_sha256,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
