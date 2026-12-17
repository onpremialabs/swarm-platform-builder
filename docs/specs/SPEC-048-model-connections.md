# SPEC-048: Conexiones de modelo — pesos abiertos y APIs de terceros por agente

- **Estado:** Draft
- **Autor:** Equipo de la plataforma
- **Fecha:** 2026-12-17
- **Épica:** E36 (GitHub Project)
- **ADR relacionado:** ADR-0009 (motor agéntico, proveedor por configuración); `[NEEDS CLARIFICATION: ¿ADR nuevo para el registro de conexiones?]`
- **Issues de origen:** prueba de extremo a extremo del 2026-12-17. Relacionadas: T25.7 (#556, confirmación al usar un proveedor externo), SPEC-023

## 1. Problema

Hay **un solo proveedor de modelos para toda la instalación**: `LLM_PROVIDER`
(`backend/app/core/config.py:193`, `anthropic` | `ollama` | `openai`). El modelo por agente solo
puede elegirse **dentro** del proveedor activo: un valor de otro proveedor se ignora a propósito
(`backend/app/platform/llm.py:219-260`, `_namespace_matches`). Consecuencias:

- No se puede mezclar un modelo local para el Investigador con una API de pago para el Redactor, ni
  un modelo de pesos abiertos alojado por un tercero con otro local.
- Los pesos abiertos y las APIs de terceros solo se alcanzan por el proveedor `openai` con
  `OPENAI_BASE_URL` (vLLM, LM Studio, Groq…). Funciona, pero está escondido y es una sola conexión.
- **Una instalación nueva falla al primer intento.** En la prueba de extremo a extremo, con Ollama y
  solo `qwen3.5:9b` instalado, la ejecución se negó: «Faltan modelos en Ollama: gemma2:2b
  (investigador); llama3.2:3b (redactor, formateador); llama3.2:1b (revisor)». Arreglarlo costó
  unos 16 clics (Agentes → Editar → Parámetros, en cuatro agentes).
- Por API, `PUT /agents/claude-defs/{id}` con campos sueltos devuelve 200 y **no cambia nada**; solo
  funciona con `{"content": "{\"model\": …}"}`, un formato no documentado.
- La pantalla de configuración (`frontend/src/platform/pages/ConfigPage.jsx`) elige un proveedor y
  muestra solo sus campos.

Enviar el texto de un paper a una API de terceros cambia lo que la plataforma on-prem promete sobre
los datos, así que no puede ser un efecto lateral de rellenar un campo.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  - Un **registro de conexiones de modelo** en la configuración central: cada una con nombre, tipo, URL, modelos disponibles y referencia a su secreto.
  - Que **cada agente elija su modelo entre las conexiones**, mezclando locales, de pesos abiertos alojados y de pago.
  - Que una instalación nueva se pueda dejar en marcha sin editar agente por agente.
  - Que el envío a un tercero sea una decisión explícita y visible, por proyecto.
  - Compatibilidad: una instalación que solo usa `LLM_PROVIDER` sigue funcionando sin cambios.
- **No-objetivos:**
  - Entrenar o afinar modelos.
  - Enrutado automático por coste o latencia, o *fallback* entre proveedores.
  - Cambiar el proveedor de **embeddings** (sigue independiente: `EMBED_PROVIDER`).
  - Gestionar la facturación de las APIs de terceros.

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* una instalación con solo `LLM_PROVIDER` y sus campos actuales *When* arranca *Then* se comporta igual que hoy, y el sistema deriva una conexión «por defecto» sin que la persona configure nada.
- [ ] **AC2** — *Given* la configuración central *When* una persona administradora añade una conexión (tipo `ollama`, `openai_compatible` o `anthropic`, URL, nombre) *Then* queda en el registro, su clave se toma de una variable de entorno (nunca del YAML ni de la interfaz) y no se registra en logs ni en errores.
- [ ] **AC3** — *Given* una conexión *When* se pide su lista de modelos *Then* se consulta a la propia conexión (`/api/tags` en Ollama, `/models` en las compatibles con OpenAI) y se muestran los disponibles, o un error claro si no responde.
- [ ] **AC4** — *Given* un agente *When* se le asigna una conexión y un modelo *Then* la cascada de resolución usa ese par (ajustes de la ejecución → `.agent.md` → conexión por defecto), y dos agentes del mismo flujo pueden usar conexiones distintas.
- [ ] **AC5** — *Given* un perfil cuyo modelo no existe en su conexión *When* se pide ejecutar *Then* el pre-chequeo lista los agentes afectados y ofrece «usar el modelo X para todos» en un solo paso, sin editar agente por agente.
- [ ] **AC6** — *Given* una conexión marcada como externa (no local) *When* un proyecto la usa por primera vez *Then* una persona con permiso confirma de forma explícita que el texto saldrá de la instalación, la confirmación queda registrada con fecha y persona (enlaza con T25.7, #556), y sin ella la ejecución no se lanza.
- [ ] **AC7** — *Given* un modelo de pesos abiertos alojado por un tercero (por ejemplo, vía una API compatible con OpenAI) *When* se registra y se asigna a un agente *Then* el pipeline corre con él con el mismo contrato de streaming y de trazas (modelo, tokens, latencia) que los demás.
- [ ] **AC8** — *Given* `PUT /agents/claude-defs/{id}` con un cuerpo que no se aplicaría *When* se llama *Then* responde 422 con el motivo, no 200; y el formato aceptado queda documentado en `docs/api/endpoints.md`.
- [ ] **AC9** — *Given* una conexión externa *When* se llama al LLM *Then* la temperatura se recorta al rango del proveedor y los errores permanentes (clave ausente, 401) no se reintentan, como hoy en el dispatcher.
- [ ] **AC10** — *Given* la pantalla de configuración *When* hay varias conexiones *Then* se listan con su tipo, si son locales o externas y su estado (responde o no), sin mostrar secretos.

## 4. Diseño propuesto

- **Configuración.** `llm.connections: [{name, kind, base_url, api_key_env, local: bool}]` en `config.yaml`,
  validado al cargar; la conexión por defecto se deriva de `LLM_PROVIDER` y sus campos actuales (AC1). Las
  claves se leen por nombre de variable de entorno (`api_key_env`), como `ANTHROPIC_API_KEY` hoy.
- **Dispatcher.** `platform/llm.py` deja de leer `settings.LLM_PROVIDER` en cada rama y resuelve una conexión
  por agente. `resolve_agent_model` devuelve el par `(conexión, modelo)`. El adaptador de cada tipo
  (Ollama, compatible con OpenAI, Anthropic) se mantiene; no se reescribe.
- **Perfiles.** `.agent.md` admite `models: {<conexión>: <modelo>}` además del mapa por proveedor actual,
  con el mismo orden de cascada. `[NEEDS CLARIFICATION: ¿se migran los `models[<provider>]` existentes o conviven?]`
- **Pre-chequeo.** `platform/model_preflight.py` ya detecta los modelos que faltan; se extiende con la
  acción «usar X para todos» y con la comprobación por conexión.
- **Privacidad.** Registro de confirmaciones por proyecto y conexión (tabla nueva, `data-retention.md`),
  enlazado con la política de datos de T25.7.
- **Interfaz.** `ConfigPage.jsx` pasa de «un proveedor» a una lista de conexiones; la pantalla de Agentes
  elige conexión y modelo con la lista de AC3.
- **Cambio de esquema.** Solo por Alembic.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Un paper sin publicar sale a un tercero sin que la persona lo note | Pérdida de confidencialidad | Confirmación explícita por proyecto, registro y marca visible «externa» (AC6, AC10) |
| Claves en el YAML o en la interfaz | Filtración de secretos | Solo nombre de variable de entorno; nunca se devuelven por la API (AC2) |
| Modelos pequeños o distintos rompen el formato esperado (títulos, JSON del revisor) | Fallos en cadena | Pre-chequeo, evaluación EDD por modelo (SPEC-014) y aviso de modelos no probados |
| Complejidad de la cascada de resolución | Resultados difíciles de predecir | Un único punto de resolución y la traza dice qué conexión y modelo se usó |
| Rotura de instalaciones existentes | Regresión | Conexión derivada de `LLM_PROVIDER` (AC1) y test de paridad con el comportamiento actual |

## 6. Plan de pruebas

- AC1: test de paridad: la misma configuración antigua da el mismo proveedor y modelo por agente.
- AC2, AC9: unitarios de configuración (secretos, validación) y del dispatcher.
- AC3: unitario con servidores simulados de Ollama y de una API compatible.
- AC4, AC5: unitarios de la cascada y del pre-chequeo.
- AC6: integración de la confirmación y del bloqueo sin ella.
- AC7: una ejecución real con un modelo alojado por un tercero (manual, con clave del autor).
- AC8: unitario de la ruta (422).
- AC10: test de frontend y revisión manual.

## 7. Impacto operativo / observabilidad

- Migración Alembic para las confirmaciones; `data-retention.md` se actualiza.
- La traza de cada paso (T9.1) registra conexión y modelo.
- Rollback: la conexión derivada de `LLM_PROVIDER` permite volver al comportamiento anterior sin migrar datos.

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E36
  title: Conexiones de modelo — pesos abiertos y APIs de terceros por agente
  area: area/backend
tasks:
  - id: T36.1
    title: Registro de conexiones en la configuración, con la conexión por defecto derivada de LLM_PROVIDER
    sev: high
    depends_on: []
    acceptance: [AC1, AC2]
  - id: T36.2
    title: Dispatcher y cascada por agente sobre (conexión, modelo), con la lista de modelos de cada conexión
    sev: high
    depends_on: [T36.1]
    acceptance: [AC3, AC4, AC7, AC9]
  - id: T36.3
    title: Pre-chequeo por conexión y «usar este modelo para todos»; 422 en PUT de perfiles
    sev: medium
    depends_on: [T36.2]
    acceptance: [AC5, AC8]
  - id: T36.4
    title: Confirmación por proyecto al usar una conexión externa y su registro
    sev: high
    depends_on: [T36.2]
    acceptance: [AC6]
  - id: T36.5
    title: Pantalla de configuración y de Agentes con conexiones
    sev: medium
    depends_on: [T36.2]
    acceptance: [AC10]
```
