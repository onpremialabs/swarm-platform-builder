# Bitácora — La plataforma pasa a llamarse Onprem Agent Factory

- **Fecha:** 2026-12-14
- **Rama:** `chore/rename-onprem-agent-factory`

## Qué

- «Swarm Platform Builder» pasa a ser **Onprem Agent Factory** en la interfaz, la configuración,
  el README, las guías, el sistema de diseño y la documentación.
- Se retira la marca de la revista. La función sigue existiendo como **Publicaciones**: tipo de
  proyecto `publicaciones`, `backend/projects/publicaciones/`, ruta `/publications` y
  `GET /api/v1/publications`.
- El primer caso de uso que presenta la documentación es **Paper científico**.
- Datos: migración `0022_rename_publicaciones` (etiqueta del tipo de proyecto, nombres de proyecto
  y perfiles de agente). Docker: proyecto `onprem-agent-factory`, base `agent_factory`, y
  `scripts/migrate_docker_names.sh` para instalaciones existentes.
- El historial (bitácoras, ADR, specs, informes) se reescribió con los nombres nuevos.

## Por qué

Petición del responsable del producto: el nombre de la plataforma es Onprem Agent Factory y el
primer caso de uso es Paper científico.

## Decisiones

- La plantilla por defecto de los proyectos sin plantilla propia **no cambia** (es la antigua,
  renombrada). Hacer que lo fuera Paper científico habría permitido a un admin aprobar sus propios
  artículos en esos proyectos y les habría quitado la exportación DOCX.
- El índice de perfiles da prioridad a la plantilla por defecto: antes lo garantizaba el orden
  alfabético de los directorios.

## Qué conserva el nombre antiguo

- Las migraciones ya aplicadas (`0001`, `0021`), la `0022` y su test: necesitan el valor antiguo.
- `scripts/migrate_docker_names.sh`: necesita los nombres antiguos de volúmenes y base.
- Las URL y referencias a `onpremialabs/swarm-platform-builder`: el repositorio de GitHub no se ha
  renombrado.
- `backend/data/dev.db.bak-20261021114823`, binario versionado que no se ha tocado.

## Sin verificar

`scripts/migrate_docker_names.sh` solo tiene comprobada la sintaxis: no había Docker disponible.
