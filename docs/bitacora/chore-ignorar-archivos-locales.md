# Bitácora — chore: ignorar archivos locales de desarrollo

- **Fecha:** 2026-12-11
- **Rama:** `chore/ignorar-archivos-locales`

## Qué se hizo

Se añadieron dos reglas a `.gitignore`:

- `*.db.bak-*`: copias de seguridad fechadas de las bases SQLite locales.
- `backend/data/paper-ejemplo/`: paper de ejemplo y sus exportaciones, generados en local.

## Por qué

Aparecían 47 archivos sin seguimiento en el control de versiones. Son datos locales:
la regla `*.db` no cubría las copias con sufijo `.bak-<fecha>`.

## Dónde

`.gitignore`.

## Verificación

`git status --short` deja de listar esos archivos; siguen en disco. No hay cambios de
código, así que no se ejecutaron tests.
