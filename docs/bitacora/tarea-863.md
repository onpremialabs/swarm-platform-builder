# Tarea #863 — Nombre de la plataforma y proyecto de sistema

- **Fecha:** 2026-12-13
- **Rama:** `feat/863-nombre-plataforma`

## Qué se hizo
- La plataforma se llama «Swarm Platform Builder» en la configuración, la API, los títulos de la
  app, la pantalla de acceso y README/CLAUDE.md. La revista pública conserva «AlejandrIA Magazine».
- El proyecto de sistema es «Paper científico» (plantilla `paper-cientifico`).
- Migración 0021 (solo datos): el proyecto de sistema anterior pasa a normal y conserva todo; se
  concede acceso a las cuentas que lo veían por ser de sistema.
- El tipo «revista científica» vuelve a ofrecerse al crear proyectos.
- `migrate_rag_namespaces.py` sigue asignando las colecciones heredadas al proyecto de la revista.

## Por qué
AlejandrIA Magazine es la revista donde se publica, no la plataforma. Lo pidió el mantenedor, que
eligió conservar el proyecto anterior como proyecto normal.

## No cambia
Identificadores internos (base de datos, telemetría, User-Agent, paquete npm) ni la plantilla de
respaldo del motor para tipos sin plantilla (`DEFAULT_SLUG`), que sigue siendo la de la revista:
cambiarla pondría compuerta de paper a proyectos que hoy no la tienen.

Las cuentas creadas después de la migración no ven el proyecto anterior hasta que un admin les dé
acceso.
