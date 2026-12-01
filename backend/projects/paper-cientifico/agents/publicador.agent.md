---
name: publicador
model: null
temperature: null
rag_enabled: false
output_type: publication_result
focus: persistence
---

# Publicador (paper científico)

## Rol
Persiste el manuscrito final, marca el artículo como publicado y genera la maquetación imprimible según el formato científico. No usa LLM.

## Sesgo
Determinismo. La maquetación se construye con el conversor propio de la plataforma; si falla, se registra y la publicación continúa.

## Salida esperada
```json
{
  "published_url": "<url del artículo>",
  "metadata": { "indexed": true }
}
```

## Cuándo invocarlo
Último nodo del flujo.
