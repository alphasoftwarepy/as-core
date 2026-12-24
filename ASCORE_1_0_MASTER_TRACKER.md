# AS-CORE 1.0 — MASTER TRACKER

> Registro central de progreso autónomo para AS-CORE 1.0.  
> Actualizado: 2026-12-24  
> Rama Git: `main` (sin commits ni push; cambios preexistentes preservados).

## Estado General

- **Veredicto global:** **FINALIZADO (con observaciones documentadas y revisión humana cualitativa pendiente en 39 ítems `[B]`)** — Las **7 fases** (**A, B, S, C, D, E, F**) fueron ejecutadas, verificadas con evidencia real y documentadas. No existen bloqueos críticos técnicos.
- **Entorno verificado:** Python `3.14.10` (`.venv_predator`), NVIDIA GeForce RTX 2060 (6.144 MiB VRAM), LiteRT-LM `0.21.0`, Direct3D 12 WebGPU.
- **Modelos activos en disco:** `gemma-4-E2B-it.litertlm`, `gemma-4-E4B-it.litertlm`, `OLMoE-1B-7B-0924-Instruct-Q4_K_M.gguf`, `Qwen3VL-8B-Instruct-Q4_K_M.gguf`, `codegemma-2b-Q4_K_M.gguf`.

## Resumen de Fases

| Fase | Nombre | Estado | Entregable | Evidencia clave |
|---|---|---|---|---|
| **A** | Cierre de evaluación cognitiva (V3, 150 preguntas) | **PASS** | `benchmarks/reports/ASCORE_COGNITIVE_FINAL_REPORT.md` | 600 orig. (`v3_150_e2b_e4b.json`) + adenda 16/16 PASS (`v3_arrow_fix_16.json`). Consolidado `[A]`: **E4B-N 101/111 (91,0%)**, **E4B-H 96/111 (86,5%)**, **E2B-N 84/111 (75,7%)**, **E2B-H 83/111 (74,8%)**. Post-unload VRAM: **15 MiB** (Fase E), **17/20 MiB** (adenda), **21 MiB** (Fase A). |
| **B** | RAG y conocimiento documental | **PASS** | `benchmarks/reports/ASCORE_RAG_FINAL_REPORT.md` | 6/6 tests RAG PASS; `data/rag.db` `ok`, 0 FK violations; grounding/abstención añadido; colisión `id_mapping.pkl` y `session_id` en debug endpoints corregidos. |
| **S** | AS-CORE Skills: inventario, auditoría, validación | **PASS** | `reports/ASCORE_SKILLS_FINAL_REPORT.md` | 6/6 Skills oficiales `enabled=True, compatible=True`; 12/12 matriz `PureCoordinator`; 25/25 tests Skill Factory PASS; `programming` añadido a `ui/skills_ui.js`. |
| **C** | Chat y experiencia UIX | **PASS** | `reports/ASCORE_UIX_FINAL_REPORT.md` | 5/5 archivos JS `node --check` OK; confirmación añadida a borrado de documentos en `ui/document_ui.js`. |
| **D** | Memoria y continuidad | **PASS** | `reports/ASCORE_MEMORY_CONTINUITY_REPORT.md` | 25 turnos con stacks acotados (`max=5`), elipsis, cambio de tema, idioma `ES` sticky y persistencia SQLite tras reinicio; `continuity_resolver.py` corregido. |
| **E** | Estabilidad y optimización de hardware | **PASS** | `reports/ASCORE_RUNTIME_STABILITY_REPORT.md` | GPU real RTX 2060: E2B 1.704 MiB (147 ms caliente), E4B 3.546 MiB (218 ms caliente), descarga limpia a **15 MiB** (99,6% liberado), 0 OOM. |
| **F** | Instalación y cierre 1.0 | **PASS** | `docs/ASCORE_1.0_RELEASE_REPORT.md` | SDKs auditados, guía de instalación/uso/diagnóstico/respaldo/recuperación creada. |

## Bloqueo Activo

- **Ninguno.** El archivo canónico `benchmarks/as_core_benchmark_fase2_final_v3.md` (SHA-256 `A7B78CF516D1E1F16AA4E8307D2F7FCC37CE3DB6011F4B1282E916DDFEE18E01`) fue localizado, preservado intacto y ejecutado en las 4 configuraciones Gemma E2B/E4B × NORMAL/HIGH.

## Problemas Encontrados y Corregidos

1. **`api/context_builder.py`:** Faltaba directiva explícita de grounding/abstención en bloques RAG → **Corregido**.
2. **`api/rag_service.py`:** Stopwords insuficientes en español en `BM25Index.search` → **Corregido**.
3. **`api/vector_store_service.py`:** `id_mapping.pkl` fijo colisionaba entre índices en el mismo directorio → **Corregido** (compatible hacia atrás para `faiss.index`).
4. **`api/rag_routes.py`:** `/api/rag/retrieve` y `/api/rag/context` no aceptaban `session_id`; `upload_rag_document` no sanitizaba `filename` → **Corregido**.
5. **`runtime/coordinator/continuity_resolver.py`:** `AttributeError` en `contract.turn_number` cuando `contract.snapshot` es `None` → **Corregido**.
6. **`ui/skills_ui.js`:** Skill oficial `programming` ausente en `SKILL_ICONS`, `SUGGESTION_RULES` y `FILENAME_RULES` → **Corregido**.
7. **`ui/document_ui.js`:** `clearDocuments()` y `deleteDocument()` borraban sin confirmación → **Corregido**.

## Pruebas Ejecutadas

- `pytest` RAG (`test_rag_isolation_integrity.py`, `test_rag_relevance_threshold.py`): **6 passed, 0 failed (0,75 s)**.
- `pytest` Skill Factory (`test_skill_factory*.py`): **25 passed, 0 failed (39,26 s)**.
- `pytest` Core/Memory/Continuity/Budget/SRMP/LiteRT (15 archivos): **108 passed, 0 failed (18,26 s)**.
- Simulación 25 turnos + persistencia SQLite tras reinicio: **PASS**.
- Matriz funcional `PureCoordinator` (6 Skills + workflow + aislamiento + unknown): **12/12 PASS**.
- `node --check` sobre los 5 JS de `ui/`: **5/5 OK**.
- Hardware real RTX 2060 (cold/warm/swap/unload E2B↔E4B): **PASS (0 OOM, 15 MiB post-unload)**.
- Integridad solo lectura `data/rag.db`: `integrity=ok`, `fk_violations=0`.

## Archivos Modificados por esta Misión

- `api/context_builder.py`
- `api/rag_service.py`
- `api/vector_store_service.py`
- `api/rag_routes.py`
- `runtime/coordinator/continuity_resolver.py`
- `ui/skills_ui.js`
- `ui/document_ui.js`

## Nuevos Informes Generados

- `ASCORE_1_0_MASTER_TRACKER.md`
- `benchmarks/reports/ASCORE_RAG_FINAL_REPORT.md`
- `reports/ASCORE_SKILLS_FINAL_REPORT.md`
- `reports/ASCORE_UIX_FINAL_REPORT.md`
- `reports/ASCORE_MEMORY_CONTINUITY_REPORT.md`
- `reports/ASCORE_RUNTIME_STABILITY_REPORT.md`
- `docs/ASCORE_1.0_RELEASE_REPORT.md`

## Próxima Acción Exacta

Cierre metodológico completado. Pendientes opcionales no bloqueantes: (1) revisión humana a ciegas de los 39 ítems `[B]` + `D07-02`, `D15-02`; (2) si el usuario lo autoriza, re-ejecución puntual de los 4 ítems adicionales con `→` en el enunciado (`D03-05`, `D06-06`, `D17-06`, `D20-06`); (3) ablaciones formales A/C/D/E vía `/v1/chat/completions` si se requieren en Fase 3.
