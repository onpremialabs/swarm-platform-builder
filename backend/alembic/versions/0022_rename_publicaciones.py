"""La revista pierde su marca: el tipo de proyecto pasa a ser «Publicaciones».

Renombra la etiqueta del tipo de proyecto y limpia el nombre antiguo de los datos que sembró la
propia aplicación (nombres y descripciones de proyecto, perfiles de agente). Los artículos ya
publicados no se tocan: su contenido y sus metadatos son de quien los publicó.

Este fichero es, junto a las migraciones anteriores, el único sitio que conserva el nombre antiguo:
lo necesita para encontrar lo que hay que cambiar.

Revision ID: 0022_rename_publicaciones
Revises: 0021_system_project_paper
"""
import sqlalchemy as sa
from alembic import op

revision = "0022_rename_publicaciones"
down_revision = "0021_system_project_paper"
branch_labels = None
depends_on = None

VIEJO = "ALEJANDRIA_MAGAZINE"
NUEVO = "PUBLICACIONES"

#: Del más largo al más corto: el nombre suelto no debe partir el completo.
MARCAS = ("AlejandrIA Magazine", "Alejandría Magazine", "Alejandria Magazine", "AlejandrIA", "Alejandría")

TEXTOS = {"projects": ("name", "description"), "agent_profiles": ("content", "prompt_template")}


def _renombrar_tipo(origen: str, destino: str) -> None:
    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        op.execute(f"ALTER TYPE projectusecasetype RENAME VALUE '{origen}' TO '{destino}'")
        return
    conn.execute(
        sa.text("UPDATE projects SET use_case_type = :destino WHERE use_case_type = :origen"),
        {"origen": origen, "destino": destino},
    )


def upgrade() -> None:
    _renombrar_tipo(VIEJO, NUEVO)
    conn = op.get_bind()
    for tabla, columnas in TEXTOS.items():
        for columna in columnas:
            for marca in MARCAS:
                conn.execute(
                    sa.text(f"UPDATE {tabla} SET {columna} = REPLACE({columna}, :marca, 'Publicaciones')"),
                    {"marca": marca},
                )


def downgrade() -> None:
    # Los textos no se restauran: no se distinguen de los que ya decían «Publicaciones».
    _renombrar_tipo(NUEVO, VIEJO)
