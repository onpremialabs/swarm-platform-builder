# Catálogos del builder (`platform`)

- `es.json` — idioma fuente. Lo registra `main.jsx` con
  `registerMessages('platform', { es: platformEs })`. Las claves se agrupan por
  pantalla o componente (`flows.*`, `agentEditor.*`, `explain.*`, ...) y los plurales
  usan `clave_one` / `clave_other` con la variable `count`.
- `en.json` — inglés (T29.9). Se registra en los dos puntos de entrada (`main.jsx` y
  la revista pública) y se elige con `components/ui/LanguageSelector.jsx`.
- `rich.js` / `Trans` — mensajes con marcas simples (`<strong>`, `<em>`, `<code>`).
  Se traduce la frase entera, no tres trozos.

Al añadir un texto: crea la clave en `es.json` **y** en `en.json`, pídela con
`t('espacio.clave')` y no concatenes frases (usa `{variable}`). Los tests
`backend/tests/test_platform_i18n_keys.py` y `test_i18n_checks.py` comprueban que cada
clave pedida existe, que las variables del mensaje se pasan y que es/en tienen las
mismas claves.

## Glosario es → en

Vale para este catálogo y para los de `projects/`. Usa siempre el mismo término.

| Español | English |
|---|---|
| Investigador / Redactor / Revisor | Researcher / Writer / Reviewer |
| Formateador / Publicador | Formatter / Publisher |
| compuerta (de publicación) | (publication) gate |
| bloqueante | blocker |
| ejecución | run |
| pasada, vuelta (del bucle) | pass, round |
| traza, trazabilidad | trace, traceability |
| abstención, se abstuvo | abstention, abstained |
| revisión humana | human review |
| autor responsable | responsible author |
| borrador | draft |
| maquetación | layout |
| ficha (bibliográfica) | record |
| fuente | source |
| fragmento | fragment |
| imprescindible | must cite |
| enjambre | swarm |
| Configuración | Settings |
| Cerrar sesión | Sign out |
