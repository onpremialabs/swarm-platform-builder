# Tarea #867 — Marca en la cabecera de la app

- **Fecha:** 2026-12-13
- **Rama:** `fix/marca-cabecera`

## Qué se hizo
La cabecera de «Tus proyectos», la barra lateral y el texto alternativo del logotipo dicen «Swarm
Platform Builder». Excepciones de i18n para el nombre.

## Por qué
#863 cambió títulos y textos de los catálogos, pero la marca estaba partida en dos fragmentos
(`Alej<span>andrIA</span>`) y la búsqueda por «AlejandrIA» no la encontró. Lo detectó el usuario.

La revista y la vista de lector conservan «AlejandrIA Magazine».
