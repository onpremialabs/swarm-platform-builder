# Tarea #810 — Vista previa en PDF real y compuerta traducida

- **Fecha:** 2026-12-10
- **Issue:** [#810](https://github.com/onpremialabs/swarm-platform-builder/issues/810)
- **Rama:** `feat/vista-previa-pdf` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/811

## Qué se hizo

- `POST /articles/{id}/preview.pdf` compila lo que se está editando, sin guardarlo. Exige
  poder editar (admin, redactor o autoría).
- La pantalla «Vista previa» muestra ese PDF, con la maqueta HTML como «Vista rápida». El panel
  izquierdo se reorganizó en «Diseño» y «Texto».
- Tipografía, columnas y color de acento llegan al LaTeX (solo plantilla `generic`; cada valor
  sale de una tabla cerrada). Sin columnas elegidas se usan las del formato de cita, así que
  IEEE y ACL salen ahora a dos columnas también en las descargas.
- Iconos de «Acciones» alineados.
- Textos de la compuerta en el catálogo (es/en). `citation_support` ya tiene nombre.
- Autores separados por comas (datos anteriores al contrato de #759): se reparten, y se quitan
  las marcas de afiliación. Antes BibTeX no compilaba.

## Por qué

Pedido de la persona que usa la plataforma: la vista previa no mostraba el PDF generado.

## La compilación solo en desarrollo

`pdf` sigue sin activarse en `template.yaml` porque el aislamiento del motor TeX está sin
verificar (#708). La vista previa se habilita con `PDF_PREVIEW_ENABLED`, que con `DEBUG=false`
vale siempre `false`. `dev-local.cmd` lo enciende.

## Verificación

- `npm run build` y `npm run build:public` pasan; `scripts/check_i18n.py` en verde.
- Tests nuevos: `test_pdf_preview.py` y `test_autores_antiguos_con_comas.py`, con compilación
  real (MiKTeX).
- En la aplicación local: el PDF se ve en el navegador y cambia con columnas, tipografía y color;
  los 12 artículos con texto compilan; la compuerta sale en inglés.
- En Linux con TeX Live **no se ha comprobado**.

## Pendiente

- Textos que llegan del backend (por ejemplo «Fase 4» en los criterios sin comprobar) y algunos
  mensajes de error siguen en español.
