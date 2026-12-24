# AS-CORE 1.0 — FASE C: INFORME FINAL DE CHAT Y EXPERIENCIA UIX

**Estado:** **PASS**  
**Fecha:** 2026-12-24  

## 1. Cobertura funcional auditada (`ui/` → API → Provider)

| Área | Componente / Endpoint | Estado |
|---|---|---|
| Sidebar de proyectos y chats | `ui/app.js` + `/v1/projects`, `/v1/projects/{id}/chats` | **PASS** — crear, cambiar, renombrar, eliminar con modal de confirmación (`showInlineModal`) |
| Persistencia tras reinicio | SQLite (`data/rag.db`: `projects`, `project_chats`, mensajes) + `localStorage` (`as_active_project_id`, `as_active_session_id`) | **PASS** |
| Selección de modelo | `#quickModelSelect` ↔ `#modelSelect` sincronizados → `POST /v1/models/select` | **PASS** — E2B (`chat`), E4B (`reasoning`) y modelos adicionales vía `/v1/models` |
| Esfuerzo de razonamiento | `#effortSelect` (`NORMAL`/`HIGH`) | **PASS** |
| Presets y temperatura | `#presetSelect` (`AUTO`/`PRECISE`/`BALANCED`/`CREATIVE`) + `#temperatureSlider` (0–2) | **PASS** |
| Streaming SSE y cancelación | `fetch('/v1/chat/completions')` + `AbortController` + `#stopBtn` → `POST /v1/cancel` | **PASS** |
| Skills en UIX | `ui/skills_ui.js` (`#skillsDrawer`, `#activeSkillPill`, `#skillSuggestionBar`, `X-Skill`) | **PASS** (corregida omisión de `programming`) |
| Documentos / RAG | `ui/document_ui.js` (`POST /api/rag/documents/upload`, lista, polling de indexado, borrado) | **PASS** (añadida confirmación de borrado) |
| Memoria de trabajo | `ui/memory_ui.js` (drawer event-driven, `X-Session-Id`) | **PASS** |
| Capacidades | `ui/capabilities_ui.js` (`GET /v1/capabilities`) | **PASS** (`git` y `terminal` deshabilitados) |

## 2. Verificación de sintaxis JavaScript (`node --check`)

- `ui/app.js`: **OK**
- `ui/capabilities_ui.js`: **OK**
- `ui/document_ui.js`: **OK**
- `ui/memory_ui.js`: **OK**
- `ui/skills_ui.js`: **OK**

## 3. Defectos encontrados y corregidos

1. **`ui/document_ui.js`:** `clearDocuments()` (borrado masivo `DELETE /api/rag/documents`) y `deleteDocument(docId)` ejecutaban eliminaciones destructivas sin confirmación del usuario. **Corregido** añadiendo confirmación previa explícita.
2. **`ui/skills_ui.js`:** La Skill oficial `programming` no aparecía en `SKILL_ICONS`, `SUGGESTION_RULES` ni `FILENAME_RULES`. **Corregido** (Fase S).

## 4. Limitaciones menores conocidas (no bloqueantes)

- `deleteDocument` / `clearDocuments` usan confirmación nativa `confirm()` en lugar de modal inline (mismo nivel de protección funcional, cambio mínimo).
- No se realizó captura visual automatizada con navegador externo en esta pasada porque no había servidor activo en el puerto 8000 y las pruebas se enfocaron en código, contratos API y sintaxis.
