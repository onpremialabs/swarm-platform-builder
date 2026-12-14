#!/usr/bin/env bash
# Migra una instalación Docker anterior al cambio de nombre de la plataforma.
#
# Copia los volúmenes del proyecto de Compose antiguo a los del nuevo y renombra la base
# PostgreSQL. No borra nada: los volúmenes antiguos quedan como copia de seguridad.
#
#   bash scripts/migrate_docker_names.sh            # muestra lo que haría
#   bash scripts/migrate_docker_names.sh --apply    # lo hace
#
# Antes: detener el stack antiguo (`docker compose -p alejandria-magazine down`, sin -v).
set -euo pipefail

VIEJO=alejandria-magazine
NUEVO=onprem-agent-factory
DB_VIEJA=alejandria
DB_NUEVA=agent_factory
VOLUMENES=(postgres_data qdrant_data ollama_data rag_local_data assets_data backend_logs)

APLICAR=0
[[ "${1:-}" == "--apply" ]] && APLICAR=1

if [[ -n "$(docker ps -q --filter "label=com.docker.compose.project=$VIEJO")" ]]; then
  echo "El stack '$VIEJO' sigue en marcha. Deténlo antes (docker compose -p $VIEJO down)." >&2
  exit 1
fi

for v in "${VOLUMENES[@]}"; do
  origen="${VIEJO}_$v"
  destino="${NUEVO}_$v"
  docker volume inspect "$origen" >/dev/null 2>&1 || { echo "- $origen no existe: se omite"; continue; }
  if docker volume inspect "$destino" >/dev/null 2>&1; then
    echo "! $destino ya existe: no se sobrescribe" >&2
    continue
  fi
  echo "+ $origen -> $destino"
  (( APLICAR )) || continue
  # Las etiquetas hacen que Compose reconozca el volumen como suyo.
  docker volume create --label "com.docker.compose.project=$NUEVO" \
    --label "com.docker.compose.volume=$v" "$destino" >/dev/null
  MSYS_NO_PATHCONV=1 docker run --rm -v "$origen:/origen:ro" -v "$destino:/destino" \
    alpine sh -c 'cp -a /origen/. /destino/'
done

echo "+ base de datos $DB_VIEJA -> $DB_NUEVA"
if (( APLICAR )) && docker volume inspect "${NUEVO}_postgres_data" >/dev/null 2>&1; then
  tmp=oaf-migracion-postgres
  trap 'docker rm -f "$tmp" >/dev/null 2>&1 || true' EXIT
  MSYS_NO_PATHCONV=1 docker run -d --name "$tmp" \
    -v "${NUEVO}_postgres_data:/var/lib/postgresql/data" postgres:16-alpine >/dev/null
  until docker exec "$tmp" pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
  if docker exec "$tmp" psql -U postgres -tAc \
      "SELECT 1 FROM pg_database WHERE datname='$DB_VIEJA'" | grep -q 1; then
    docker exec "$tmp" psql -U postgres -v ON_ERROR_STOP=1 -c \
      "ALTER DATABASE $DB_VIEJA RENAME TO $DB_NUEVA"
  else
    echo "  la base $DB_VIEJA no existe: nada que renombrar"
  fi
fi

if (( APLICAR )); then
  echo "Hecho. Revisa POSTGRES_DB y DATABASE_URL en tu .env antes de arrancar."
else
  echo "Simulación: repite con --apply para aplicar."
fi
