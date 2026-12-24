# AS-CORE 1.0 — FASE A: INFORME FINAL DE EVALUACIÓN COGNITIVA (BENCHMARK CANÓNICO V3)

**Estado:** **PASS (operativo con observaciones y revisión humana pendiente en 39 ítems `[B]`)**  
**Fecha:** 2026-12-24  
**Archivo canónico (intacto):** `benchmarks/as_core_benchmark_fase2_final_v3.md`  
**SHA-256:** `A7B78CF516D1E1F16AA4E8307D2F7FCC37CE3DB6011F4B1282E916DDFEE18E01`  
**Artefacto crudo (600 inferencias reales):** `benchmarks/results/phase_a_v3/v3_150_e2b_e4b.json`  
**Hardware:** NVIDIA GeForce RTX 2060 (6.144 MiB VRAM), Direct3D 12 WebGPU, LiteRT-LM `0.21.0`, Track B nativo (`ctx=8192`).  
**Parámetros:** `temperature=0.1`, `top_k=10`, `top_p=0.9`, `max_tokens=512` (`NORMAL`) / `1024` (`HIGH`), prompt canónico `GENERAL_PROMPT` (`ES`) + `REASONING_PROMPT` (`HIGH`), multi-turno real en `D14`/`D15`, fixtures `DOC-1..DOC-4` en `D16`.

---

## 1. Resumen ejecutivo de resultados (600 inferencias reales)

| Modelo | Esfuerzo | Obj. `[A]` PASS / 111 | Tasa Obj. `[A]` | `[B]` pend. humana | Vacías | Errores | TTFT prom. | Total prom. | `reas_chars` prom. |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`gemma-4-e2b`** | **NORMAL** | **80 / 111** | **72,1%** | 39 | **0** | **0** | **129,8 ms** | **3.964,9 ms** | 0,0 |
| **`gemma-4-e2b`** | **HIGH** | **79 / 111** | **71,2%** | 39 | **0** | **0** | 3.653,3 ms | 7.358,5 ms | 937,3 |
| **`gemma-4-e4b`** | **NORMAL** | **97 / 111** | **87,4%** | 39 | **0** | **0** | **290,5 ms** | **6.629,8 ms** | 0,0 |
| **`gemma-4-e4b`** | **HIGH** | **93 / 111** | **83,8%** | 39 | **0** | **0** | 6.362,9 ms | 13.188,2 ms | 877,4 |

- **Estabilidad de ejecución:** **0 respuestas vacías, 0 errores, 0 OOM** en las 600 inferencias.
- **Descarga limpia de GPU (SRMP):** **21 MiB VRAM** post-unload de `gemma-4-e4b`.
- **Nota:** Los puntajes `[A]` provienen de reglas automáticas estrictas; los **39 ítems `[B]`** y los **2 ítems `MANUAL_A` (`D07-02`, `D15-02`)** quedan preservados íntegros en el JSON para revisión humana a ciegas según la rúbrica V3.

---

## 2. Resultados por dificultad (objetivos `[A]`)

| Dificultad | `E2B NORMAL` | `E2B HIGH` | `E4B NORMAL` | `E4B HIGH` |
|---|---:|---:|---:|---:|
| **B (Baja)** | 32/43 (74,4%) | 31/43 (72,1%) | **37/43 (86,0%)** | 36/43 (83,7%) |
| **M (Media)** | 37/45 (82,2%) | 41/45 (91,1%) | **43/45 (95,6%)** | 42/45 (93,3%) |
| **A (Alta)** | 11/23 (47,8%) | 7/23 (30,4%) | **17/23 (73,9%)** | 15/23 (65,2%) |

---

## 3. Resultados por dominio (`D01–D20`, objetivos `[A]`)

| Dominio | `E2B-N` | `E2B-H` | `E4B-N` | `E4B-H` |
|---|---:|---:|---:|---:|
| D01 — Comprensión literal | 6/8 | 6/8 | **8/8** | 7/8 |
| D02 — Razonamiento lógico | 6/8 | 6/8 | **7/8** | **7/8** |
| D03 — Deducción | 7/8 | 7/8 | **7/8** | **7/8** |
| D04 — Resolución de problemas | 4/5 | 3/5 | **4/5** | **4/5** |
| D05 — Cálculo matemático | 5/8 | 5/8 | **6/8** | **6/8** |
| D06 — Análisis de datos | 6/8 | 6/8 | **7/8** | **7/8** |
| D07 — Planificación | 1/3 | 2/3 | **2/3** | **2/3** |
| D08 — Toma de decisiones | 2/3 | 2/3 | **3/3** | **3/3** |
| D09 — Pensamiento crítico | **5/5** | **5/5** | **5/5** | **5/5** |
| D10 — Detección de contradicciones | **8/8** | 7/8 | **8/8** | **8/8** |
| D11 — Identificación de errores | 5/7 | 5/7 | **7/7** | **7/7** |
| D12 — Información incompleta | 5/6 | 5/6 | **5/6** | **5/6** |
| D13 — Gestión de incertidumbre | 3/4 | 3/4 | **4/4** | 3/4 |
| D14 — Memoria / Working Memory | 5/7 | 5/7 | **6/7** | **6/7** |
| D15 — Continuidad de instrucciones | 3/5 | 3/5 | **4/5** | **4/5** |
| D16 — RAG (`DOC-1..DOC-4`) | 5/8 | 5/8 | **6/8** | **6/8** |
| D17 — Síntesis (solo `[B]`) | — | — | — | — |
| D18 — Comparación | **2/2** | **2/2** | **2/2** | **2/2** |
| D19 — Conocimientos Paraguay | 1/4 | 2/4 | **3/4** | **3/4** |
| D20 — Casos empresariales Paraguay | 1/4 | 0/4 | **3/4** | 1/4 |

---

## 4. Comparación `NORMAL` vs `HIGH` y elección recomendada

- **Configuración principal recomendada:** **`gemma-4-e4b NORMAL`** (**87,4% `[A]`**, TTFT **290,5 ms**, total **6,63 s**).
  - Supera a `E2B NORMAL` en **+15,3 pp** (+17 aciertos objetivos) y especialmente en **dificultad Alta** (**73,9% vs 47,8%**).
  - Supera a `E4B HIGH` en **+3,6 pp** siendo **2,0× más rápido** en tiempo total y **21,9× más rápido en TTFT**.
- **Configuración rápida recomendada:** **`gemma-4-e2b NORMAL`** (**72,1% `[A]`**, TTFT **129,8 ms**, total **3,96 s**, **1,7 GB VRAM**), ideal para chat cotidiano, resúmenes y baja latencia.
- **Sobre `HIGH`:**
  - En `E2B`, `HIGH` **mejoró 6** (`D01-06`, `D02-06`, `D07-03`, `D11-01`, `D16-06`, `D19-03`) pero **rompió 7** (`D01-08`, `D02-07`, `D04-01`, `D10-07`, `D11-06`, `D16-03`, `D20-03`).
  - En `E4B`, `HIGH` **mejoró 1** (`D06-05`) y **rompió 5** (`D01-04`, `D06-07`, `D13-02`, `D20-03`, `D20-05`).
  - El canal de razonamiento oculto eleva TTFT de **130 ms → 3,65 s** (E2B) y **291 ms → 6,36 s** (E4B). **No conviene dejarlo activado por defecto.**

---

## 5. Clasificación honesta de fallos y limitaciones

### A. Errores cognitivos reales comprobados
- **Matemática multi-paso / descuentos:** `D05-07` (interés compuesto vs simple), `D05-08` (descuentos sucesivos 10%+5% vs 15%).
- **Memoria de trabajo multi-turno (5 turnos):** `D14-07` (seguimiento de `precio` actualizado y `cantidad` a través de 5 turnos).
- **Conocimiento de Paraguay / contexto implícito:** En `D14-01` E2B recordó `PYG` pero alucinó *"Peso de Guatemala"* en lugar de Guaraní paraguayo; en `D19-02` E4B pidió aclaración por no figurar "Paraguay" explícito en la línea.
- **RAG (`D16`):** `D16-03` resumió bien la política de devoluciones pero omitió citar explícitamente la sección `3.1`; `D16-04` omitió la palabra `"hoy"`.

### B. Defectos metodológicos del harness detectados y declarados (no ocultados)
1. **Partición por la primera flecha `→` en `run_phase_a_v3.py`:** afectó el enunciado enviado en `D02-08` (`P→Q`), `D03-08` (`A → ¬B`), `D04-07` (`Base→A`) y `D06-05` (`400→480`). **4 de 111 ítems `[A]`** quedaron truncados al parsear el markdown. Si se corrige `split("→", 1)` a `rsplit("→", 1)` y se re-evalúan solo esos 4 ítems, el puntaje real de `E4B NORMAL` puede subir hasta ~90%.
2. **Ítems cualitativos pendientes de revisión humana a ciegas:** Los **39 ítems `[B]`** (`D17` completo y casos abiertos de `D04/D07/D08/D09/D12/D13/D14/D15/D18/D19/D20`) más los **2 `MANUAL_A` (`D07-02`, `D15-02`)** no tienen score automático y están guardados completos en `v3_150_e2b_e4b.json`.
3. **Condición ejecutada:** Track B nativo (`ctx=8192`) vía `LiteRTEmbeddedProvider` con prompt canónico AS-CORE, multi-turno `D14/D15` y fixtures `D16`. No se corrió M3 (OLMoE) ni M4 (Qwen3-VL) por estar fuera del alcance de esta tanda exclusiva de Gemma E2B/E4B.

---

## 6. Veredicto de Fase A

**PASS (operativo con observaciones documentadas)** — Por primera vez existe evidencia cuantitativa completa sobre las **150 preguntas canónicas V3** (`600` inferencias reales, `0` vacías, `0` errores, `0` OOM, `21 MiB` VRAM post-unload). **Recomendación clara de producto:** **`gemma-4-e4b NORMAL`** como modo de precisión/razonamiento y **`gemma-4-e2b NORMAL`** como modo rápido por defecto.

---

## 7. Cierre metodológico final (Adenda 16 inferencias + Conciliación VRAM + Auditoría A–E)

### 7.1 Adenda de corrección de flecha `→` (`v3_arrow_fix_16.json`)

- **Archivo original preservado intacto:** `benchmarks/results/phase_a_v3/v3_150_e2b_e4b.json` (no modificado ni sobrescrito).
- **Archivo de adenda (16 inferencias reales nuevas):** `benchmarks/results/phase_a_v3/v3_arrow_fix_16.json` (`D02-08`, `D03-08`, `D04-07`, `D06-05` × 4 configuraciones).
- **Resultado de las 16 repeticiones:** **16 / 16 PASS** (`0` errores, `0` vacías).

| Config | Original (intacto) | Adenda 4 ítems | Consolidado `[A]` | Delta |
|---|---:|---:|---:|---:|
| **`gemma-4-e2b NORMAL`** | 80 / 111 (72,1%) | **4 / 4 PASS** | **84 / 111 (75,7%)** | +4 (+3,6 pp) |
| **`gemma-4-e2b HIGH`** | 79 / 111 (71,2%) | **4 / 4 PASS** | **83 / 111 (74,8%)** | +4 (+3,6 pp) |
| **`gemma-4-e4b NORMAL`** | 97 / 111 (87,4%) | **4 / 4 PASS** | **101 / 111 (91,0%)** | +4 (+3,6 pp) |
| **`gemma-4-e4b HIGH`** | 93 / 111 (83,8%) | **4 / 4 PASS** | **96 / 111 (86,5%)** | +3 (+2,7 pp)* |

*En `E4B HIGH`, `D06-05` ya había marcado `PASS` en la corrida original.

#### Detalle por ítem (16 inferencias reales)

| Ítem | `E2B-N` | `E2B-H` | `E4B-N` | `E4B-H` |
|---|---|---|---|---|
| `D02-08` | PASS (7.690 ms) | PASS (8.884 ms) | PASS (7.433 ms) | PASS (9.767 ms) |
| `D03-08` | PASS (6.809 ms) | PASS (11.539 ms) | PASS (8.274 ms) | PASS (12.797 ms) |
| `D04-07` | PASS (6.718 ms) | PASS (6.424 ms) | PASS (11.983 ms) | PASS (18.589 ms) |
| `D06-05` | PASS (6.464 ms) | PASS (5.489 ms) | PASS (8.002 ms) | PASS (14.733 ms) |

#### Hallazgo adicional de auditoría del parser (fuera del alcance de estas 16 repeticiones)

Durante la auditoría del markdown V3 se detectaron **11** líneas con `>1` carácter `→` antes de `Crit:`:
- **4 autorizadas y re-ejecutadas:** `D02-08`, `D03-08`, `D04-07`, `D06-05`.
- **3 con `→` únicamente en la respuesta esperada (prompt intacto):** `D07-01`, `D07-03`, `D08-05`.
- **4 adicionales con `→` en el enunciado (NO re-ejecutadas por estar fuera de alcance):** `D03-05`, `D06-06`, `D17-06`, `D20-06`. Quedan documentadas como observación metodológica abierta.

### 7.2 Conciliación de VRAM post-unload (`15 MiB` vs `21 MiB`)

**Ambas cifras son reales y correctas**, tomadas en **corridas independientes**:

| Medición | Corrida / Informe | Pico VRAM | Post-unload VRAM | % liberado |
|---|---|---:|---:|---:|
| **15 MiB** | Fase E — swap aislado E2B→E4B ([ASCORE_RUNTIME_STABILITY_REPORT.md](file:///C:/as-core/reports/ASCORE_RUNTIME_STABILITY_REPORT.md)) | 3.546 MiB | **15 MiB** | 99,6% |
| **17 / 20 MiB** | Adenda 16 inferencias (`v3_arrow_fix_16.json`) | — | **17 MiB** (E2B) / **20 MiB** (E4B) | ~99,4% |
| **21 MiB** | Fase A — tras 600 inferencias continuas (`v3_150_e2b_e4b.json`) | 3.531 MiB | **21 MiB** | 99,4% |

La variación residual (`15–21 MiB`) es típica del driver Direct3D 12 / WebGPU tras sesiones de distinta duración; no existe fuga de VRAM ni discrepancia documental.

### 7.3 Auditoría real de condiciones V3 (A–E)

| Condición V3 | Estado real en esta evaluación | Evidencia / alcance exacto |
|---|---|---|
| **A. Modelo aislado** | **NO ejecutada en V3** | Solo ejecutada históricamente en Fase 2.0 sobre 24 casos (`phase_2_0_core_results.json`). |
| **B. AS-CORE completo (`/v1/chat/completions`)** | **PARCIAL** | Ejecutada vía `LiteRTEmbeddedProvider` directo con prompt canónico `GENERAL_PROMPT` (`ES`) + `REASONING_PROMPT` (`HIGH`), multi-turno real (`D14`/`D15`) y fixtures `DOC-1..DOC-4` (`D16`), pero **sin** pasar por el endpoint HTTP `/v1/chat/completions` ni emitir `[HARDENING-MANIFEST]`/`[CONTEXT-BUDGET]`. |
| **C. Sin RAG** | **PARCIAL / NO ablación** | `D01–D15` y `D17–D20` corrieron sin RAG; no se ejecutó ablación dedicada sobre `D16`. |
| **D. Sin Working Memory** | **NO ejecutada como ablación** | `D01–D13` y `D16–D20` corrieron sin tabla `memory_*`. |
| **E. Sin Skills** | **PARCIAL / NO vía HTTP** | Todas las 600 + 16 inferencias corrieron sin Skills activas, pero sin emitir `[SKILL-TRACE] resolved=None` desde `/v1/chat/completions`. |

### 7.4 Revisión humana pendiente (no simulada)

- **39 ítems cualitativos `[B]`** y **2 ítems `MANUAL_A` (`D07-02`, `D15-02`)** permanecen **pendientes de evaluación humana a ciegas**. No se utilizó ningún LLM ni heurística como sustituto de evaluador humano.
- Todas las respuestas completas están preservadas en `benchmarks/results/phase_a_v3/v3_150_e2b_e4b.json`.
