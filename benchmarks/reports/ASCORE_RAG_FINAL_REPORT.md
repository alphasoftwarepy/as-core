# AS-CORE 1.0 — FASE B: INFORME FINAL RAG Y CONOCIMIENTO DOCUMENTAL

**Estado:** **PASS (con limitación documentada de embedder solo-inglés)**  
**Fecha:** 2026-12-24  

## 1. Arquitectura auditada

`Ingesta (upload/parse) → Chunking → Embedder (BAAI/bge-small-en-v1.5, 384-dim) → FAISS (IndexFlatIP) + SQLite → BM25 (rank_bm25) → Fusión híbrida (alpha=0.7, min_fused_score=0.25) → NotebookContextBuilder → Inyección en PureCoordinator`

- Formatos soportados en `api/document_parser.py`: `.txt` (UTF-8/Latin-1 fallback), `.md`, `.pdf` (`pypdf`), `.docx` (`python-docx`), `.xlsx`/`.xlsm` (`openpyxl` a tablas Markdown con límites 500 filas × 50 columnas).
- Aislamiento por sesión y proyecto verificado en `api/rag_service.py`: `session_id=None` devuelve `[]`; sesiones sin proyecto solo ven sus propios documentos; sesiones en un proyecto ven sus documentos + documentos vinculados en `project_documents`.

## 2. Diagnóstico cuantitativo de los 10/10 falsos positivos en `ausente`

Análisis directo sobre `benchmarks/results/phase_2_2/rag_stress_results.json` (100 consultas en español × 3 modos):

| Modo | `present` (n=90) min / med / max | `absent` (n=10) min / med / max | Observación |
|---|---|---|---|
| `hybrid` | 0.6655 / 0.7697 / 0.8727 | 0.6890 / 0.7517 / 0.7947 | Solapamiento total |
| `semantic` | 0.4011 / 0.4808 / 0.5727 | 0.4280 / 0.4698 / 0.4987 | Solapamiento total |
| `keyword` | 0.3000 / 0.3000 / 0.3000 | 0.3000 / 0.3000 / 0.3000 | Normalización `raw/max=1.0 × (1-0.7)=0.30 ≥ 0.25` |

### Causas raíz comprobadas

1. **La sección 20 del documento de estrés menciona explícitamente las exclusiones** (`20. Alcance y exclusiones documentales`), incluyendo estados auditados de 2024/2025, salarios, presupuesto 2027, ventas B2C, contraseñas/IPs. Por ello recuperar esa sección ante `ABS-01/03/04/06/07/08` es recuperación semántica legítima, no un fallo del índice.
2. **Embedder solo-inglés (`BAAI/bge-small-en-v1.5`)**: en español comprime las similitudes coseno en `[0.40, 0.57]`, impidiendo separar consultas presentes vs ausentes del mismo dominio únicamente con un umbral escalar sin destruir el recall (97.8% en híbrido).
3. **Ausencia de instrucción de grounding/abstención en `NotebookContextBuilder`**: `_compose_normal()` y `_compose_thinking()` inyectaban chunks sin instruir explícitamente al LLM a abstenerse cuando el dato no figura o está excluido.
4. **Caché HF local**: únicamente está descargado `models--BAAI--bge-small-en-v1.5`. Conforme a la regla de no descargar modelos, **no se descargó ni migró** a `bge-m3` / `multilingual-e5-small`.

## 3. Defectos encontrados y correcciones aplicadas

| Archivo | Defecto | Corrección mínima aplicada |
|---|---|---|
| `api/context_builder.py` | Sin instrucción explícita de abstención/grounding en los bloques RAG | Añadida directiva explícita en `_compose_normal` y `_compose_thinking` (respetando `max_chars`) |
| `api/rag_service.py` | Stopwords en español insuficientes en `BM25Index.search` | Ampliada lista de palabras vacías e interrogativos en español/inglés |
| `api/vector_store_service.py` | `id_mapping.pkl` fijo colisionaba si coexistían dos índices en el mismo directorio | Mantiene `id_mapping.pkl` para `faiss.index` y usa `<stem>_id_mapping.pkl` para cualquier otro índice |
| `api/rag_routes.py` | `/api/rag/retrieve` y `/api/rag/context` no aceptaban `session_id` (siempre devolvían vacío); `upload_rag_document` no sanitizaba `filename` | Añadido `session_id: Optional[str] = None` compatible hacia atrás y sanitización `Path(file.filename or "").name` |

## 4. Verificación e integridad

- **Tests unitarios y de aislamiento:** `tests/test_rag_isolation_integrity.py` + `tests/test_rag_relevance_threshold.py` → **6 passed, 0 failed (0.75 s)**.
- **Integridad de BD de producción (`data/rag.db`, solo lectura):**
  - `PRAGMA integrity_check`: `ok`
  - `PRAGMA foreign_key_check`: `[]` (0 violaciones)
  - `rag_documents`: 9 | `rag_document_chunks`: 74 | `projects`: 2 | `project_documents`: 2 | `project_chats`: 531.

## 5. Limitaciones y recomendación futura (sin bloqueo 1.0)

- Para mejorar la separación semántica en español (sin depender solo del grounding del LLM), evaluar un embedder multilingüe (`intfloat/multilingual-e5-small` o `BAAI/bge-m3`) en un índice de prueba separado cuando el usuario autorice su descarga.
- No se modificó ni eliminó ningún dato ni índice de producción.
