# AS-CORE — FASE 2.2: INFORME FINAL CONSOLIDADO
*(Evaluación Cognitiva + Validación Profunda RAG + Limpieza de Caché + Regresión Final)*

---

## A. Resumen ejecutivo

- **Estado final:** **YELLOW** *(Estabilidad de runtime, RAG, aislamiento y limpieza de caché en **GREEN**; el benchmark V2 de 150 preguntas D01–D20 **no existe en el repositorio**, y la categoría RAG `ausente` registró 10/10 falsos positivos de recuperación en el mismo dominio.)*
- **Qué se completó:**
  - **Fase 0:** Inventario de repo, modelos (`M1`–`M4` presentes en disco y `llama-server.exe` disponible) y verificación de que los archivos `as_core_benchmark_fase2.md` / `D01–D20 (150 preguntas)` **no se encuentran en `c:\as-core`** (no se inventaron preguntas sustitutas).
  - **Fase 1 (parcial real):** **96 inferencias GPU reales** sobre el dataset canónico existente [phase_2_core_dataset.json](file:///c:/as-core/benchmarks/phase_2_core_dataset.json) (24 casos × `gemma-4-e2b` / `gemma-4-e4b` × `NORMAL` / `HIGH`, `temp=0.1, top_k=10, top_p=0.9, max_tokens=1024`). **0 respuestas vacías, 0 errores, 0 OOM.**
  - **Fase 2:** Creado [ASCORE_RAG_STRESS_TEST_ES.md](file:///c:/as-core/benchmarks/results/phase_2_2/ASCORE_RAG_STRESS_TEST_ES.md) (20 secciones + 20 anexos semanales), indexado por el pipeline normal en SQLite + FAISS **aislados en directorio temporal**. Ejecutadas **100 consultas RAG** (10 categorías × 10) en **3 modos** (`hybrid`, `semantic`, `keyword` = 300 búsquedas) + **7/7 pruebas de aislamiento**.
  - **Fase 3:** Eliminados los 2 archivos huérfanos de caché de `gemma-3n` tras registrar sus SHA-256 (**1.351,28 MB recuperados**). Modelos activos intactos.
  - **Fase 4:** Suite de regresión del Core (**154 tests**) e integridad de `data/rag.db` (**`ok`, 0 FK violations, 0 huérfanos**).
- **Qué quedó pendiente / no ejecutado:**
  - Las **150 preguntas originales D01–D20** (`as_core_benchmark_fase2.md` / V2) no están en el repositorio; requieren aportarse externamente si se desea ejecutar exactamente ese banco.
  - Las corridas de `M3 (OLMoE)` y `M4 (Qwen3-VL)` sobre las 24 preguntas no se ejecutaron en esta tanda para priorizar `E2B`/`E4B` (`NORMAL`/`HIGH`) sobre el provider activo `litert_embedded`.
  - Evaluación humana ciega de respuestas largas/cualitativas (todas las respuestas crudas están preservadas en [core_24_e2b_e4b.json](file:///c:/as-core/benchmarks/results/phase_2_2/core_24_e2b_e4b.json)).

---

## B. Benchmark cognitivo (24 casos reales `phase_2_core_dataset.json`)

> **Artefacto:** [benchmarks/results/phase_2_2/core_24_e2b_e4b.json](file:///c:/as-core/benchmarks/results/phase_2_2/core_24_e2b_e4b.json)  
> **Condición:** Track B nativo (`ctx=8192`), proveedor aislado + prompt canónico (`GENERAL_PROMPT` + `REASONING_PROMPT` en `HIGH`), `temperature=0.1`, `top_k=10`, `top_p=0.9`, `max_tokens=1024`.

| Modelo | Perfil | Casos | Vacíos | Errores | TTFT prom. | Total prom. | `est_tok_s` | `reas_chars` prom. | `avg_req_ratio` *(auto)* | Traps *(auto)* |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`gemma-4-e2b`** | **NORMAL** | 24 | **0** | **0** | **208,9 ms** | **3.383,1 ms** | **71,21** | 0,0 | **0,472** | 1/3 |
| **`gemma-4-e2b`** | **HIGH** | 24 | **0** | **0** | 3.702,7 ms | 6.219,5 ms | 28,57 | 1.016,7 | 0,431 | 0/3 |
| **`gemma-4-e4b`** | **NORMAL** | 24 | **0** | **0** | **357,9 ms** | **6.232,7 ms** | **39,98** | 0,0 | 0,458 | 1/3 |
| **`gemma-4-e4b`** | **HIGH** | 24 | **0** | **0** | 11.183,6 ms | 16.307,0 ms | 12,53 | 1.689,5 | **0,472** | 0/3 |

*Nota metodológica:* `avg_req_ratio` y `Traps` son verificaciones automáticas estrictas por substring (equivalentes semánticos como paráfrasis de `"no existe"` o listas numeradas pueden no coincidir literalmente). **No sustituyen auditoría humana.**

---

## C. Comparación de modelos (E2B vs E4B × NORMAL vs HIGH)

- **Velocidad y TTFT:** `gemma-4-e2b NORMAL` es **4,8× más rápido** que `gemma-4-e4b HIGH` (3,38 s vs 16,31 s; TTFT 209 ms vs 11,18 s).
- **Estabilidad de salida `HIGH`:** Gracias al clamp aplicado en la estabilización anterior (`thinking_token_budget <= max_output_tokens // 2`), **0 de 48 ejecuciones `HIGH` salieron vacías** (antes: 100% en blanco cuando `max_tokens <= thinking_token_budget`).
- **Cuándo usar `E2B NORMAL`:** Chat general, consultas rápidas, resúmenes, tareas simples (excelente relación calidad/latencia: 71 tok/s, 1,70 GB VRAM).
- **Cuándo usar `E4B` (`NORMAL`/`HIGH`):** Razonamiento multi-paso, programación compleja y verificación matemática donde se justifique mayor VRAM (3,55 GB) y latencia (6–16 s).
- **Advertencia sobre `HIGH`:** El canal oculto añade ~1.017 chars en E2B y ~1.690 chars en E4B, elevando el TTFT entre **17× y 31×**. No conviene activarlo en consultas triviales.

---

## D. Evaluación profunda del RAG

> **Documento:** [ASCORE_RAG_STRESS_TEST_ES.md](file:///c:/as-core/benchmarks/results/phase_2_2/ASCORE_RAG_STRESS_TEST_ES.md)  
> **Consultas:** [rag_stress_100_queries.json](file:///c:/as-core/benchmarks/results/phase_2_2/rag_stress_100_queries.json)  
> **Resultados:** [rag_stress_results.json](file:///c:/as-core/benchmarks/results/phase_2_2/rag_stress_results.json)

- **Métricas de indexación (BD SQLite + FAISS temporal aislada):**
  - Tamaño: **29.490 bytes** (28.648 chars) | SHA-256: `68ac55920acfa8077e521c22d6c3788d2f7de22456df7dd17e661bed018a1eb9`
  - Chunks: **42** | Embedder: `BAAI/bge-small-en-v1.5` | Tiempo de ingesta: **5.267,3 ms**

### Resultados por modo (100 consultas)

| Modo | Aciertos / Total | Tasa global | En 90 casos con respuesta presente | Falsos positivos en `ausente` |
|---|---:|---:|---:|---:|
| **`hybrid`** | **88 / 100** | **88,0%** | **88 / 90 (97,8%)** | 10 / 10 |
| **`semantic` (FAISS)** | **88 / 100** | **88,0%** | **88 / 90 (97,8%)** | 10 / 10 |
| **`keyword` (BM25)** | 86 / 100 | 86,0% | 86 / 90 (95,6%) | 10 / 10 |

### Resultados por categoría (`hybrid` / `semantic` / `keyword`)

| Categoría (n=10) | Hybrid | Semantic | Keyword (BM25) |
|---|---:|---:|---:|
| `literal` | 10/10 | 10/10 | 10/10 |
| `semantic` | 9/10 | 10/10 | 9/10 |
| `multietapa` | 9/10 | 9/10 | 9/10 |
| `numerica` | 10/10 | 10/10 | 10/10 |
| `comparacion` | 10/10 | 10/10 | 10/10 |
| `contradiccion` | 10/10 | 10/10 | 9/10 |
| **`ausente`** | **0/10** | **0/10** | **0/10** |
| `distractor` | 10/10 | 10/10 | 10/10 |
| `distante` | 10/10 | 10/10 | 10/10 |
| `sintesis` | 10/10 | 9/10 | 9/10 |

- **Hallazgo clave sobre el embedder `BAAI/bge-small-en-v1.5`:** Aunque el recall en español sobre secciones presentes fue sorprendentemente alto (**97,8%** en híbrido), **las 10 preguntas sobre información ausente dentro del mismo dominio devolvieron chunks (10/10 falsos positivos)**. Motivo: comparten nombres/entidades con el documento y superan `rag_min_fused_score=0.25`. La abstención requiere combinar calibración de umbral semántico + instrucción estricta de *grounding* al LLM (y evaluar un embedder multilingüe como `bge-m3` / `multilingual-e5-small` en una fase posterior).

### Pruebas de aislamiento (7/7 PASSED)
1. `1_project_retrieves_own`: **PASS**
2. `2_other_project_blocked`: **PASS**
3. `3_different_session_blocked`: **PASS**
4. `4_session_without_project_blocked`: **PASS**
5. `5_session_none_blocked`: **PASS**
6. `6_shared_project_doc_accessible`: **PASS**
7. `7_delete_cleans_links_and_chunks`: **PASS**

- **Integridad BD temporal tras limpieza:** `PRAGMA integrity_check = ok`, `foreign_key_check = 0` violaciones.

---

## E. Limpieza de caché antigua Gemma 3n

> **Registro:** [benchmarks/results/phase_2_2/gemma3n_cache_cleanup.json](file:///c:/as-core/benchmarks/results/phase_2_2/gemma3n_cache_cleanup.json)

| Archivo eliminado | Tamaño (MB) | SHA-256 | Eliminado |
|---|---:|---|---|
| `gemma-3n-E2B-it-int4.litertlm_1786377088_3655827456_mldrift_program_cache.bin` | 14,48 | `FBD93361F366FE3D3119FC89EABC31BC119337E64A2F542280976F8BF89D3100` | Sí |
| `gemma-3n-E2B-it-int4.litertlm_1786377088_3655827456_mldrift_weight_cache.bin` | 1.336,80 | `120B830F69BC07AD9B4E9D57D3B532E6D26AE37732B8C20F495228552BC6CB26` | Sí |

- **Espacio total recuperado:** **1.351,28 MB**.
- **Verificación posterior:** `gemma-4-E2B-it.litertlm` y `gemma-4-E4B-it.litertlm` (junto con sus caches) y `codegemma-2b-Q4_K_M.gguf` permanecen intactos y fueron probados con **96 inferencias reales exitosas** después de la eliminación.

---

## F. Rendimiento del hardware (RTX 2060 6 GB / i7-10750H / 16 GB RAM)

- `gemma-4-e2b`: VRAM pico **1.704 MB**, carga en frío **4,09 s** (caliente **2,00 s**), descarga limpia a **13 MB**.
- `gemma-4-e4b`: VRAM pico **3.550 MB**, carga en frío **5,54 s** (caliente **3,48 s**).
- **OOM / Errores:** **0** en toda la corrida de 96 inferencias.

---

## G. Regresión final e integridad

- **Base de datos de producción `data/rag.db` (solo lectura):** `integrity: ok`, `fk_violations: 0`, `rag_documents: 9`, `project_documents: 2`, `orphans: 0`.
- **Suite de regresión del Core:** **`154 passed, 0 failed` en `12,37 s`** (`54` warnings de deprecación `datetime.utcnow()` en SQLAlchemy).
- **Estado Git:** Rama `main`, **sin commits ni push**. Todos los cambios preexistentes preservados; nuevos artefactos exclusivamente en `benchmarks/results/phase_2_2/` y este informe.

---

## H. Conclusiones y siguientes pasos

- **Validado:** Runtime LiteRT E2B/E4B (`NORMAL` y `HIGH` sin respuestas vacías), VRAM limpia, aislamiento RAG 7/7, recall híbrido 97,8% en categorías con respuesta presente, limpieza segura de 1,35 GB huérfanos.
- **Pendiente / Requiere decisión del usuario:**
  1. Proveer el archivo original `as_core_benchmark_fase2.md` / `V2 (150 preguntas D01–D20)` si se desea correr ese banco exacto.
  2. Calibrar umbral semántico / prompt de *grounding* para reducir falsos positivos en consultas `ausente` dentro del mismo dominio (y evaluar un embedder multilingüe para español).
  3. Decidir si se realiza una revisión humana ciega de las respuestas guardadas en `core_24_e2b_e4b.json`.
