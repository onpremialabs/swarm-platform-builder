"""Generador de proyectos (SPEC-045, ADR-0015). Hoy: el catálogo cerrado."""
from app.platform.generator.catalog import CatalogError, GeneratorCatalog, get_catalog, load_catalog

__all__ = ["CatalogError", "GeneratorCatalog", "get_catalog", "load_catalog"]
