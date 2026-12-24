# AS-CORE 1.0 — FASE E: INFORME DE ESTABILIDAD Y HARDWARE

**Estado:** **PASS**  
**Fecha:** 2026-12-24  
**Hardware:** NVIDIA GeForce RTX 2060 (6.144 MiB VRAM), Direct3D 12 WebGPU, LiteRT-LM `0.21.0`, Python `3.14.10` (`.venv_predator`).

## 1. Medición real en GPU (secuencial, SRMP)

| Etapa | Tiempo (ms) | VRAM usada (MiB) | RAM proceso (MiB) | Salida |
|---|---:|---:|---:|---|
| Baseline | — | 0 | 31,2 | — |
| `LOAD E2B cold` (`chat`) | 2.719 | 1.696 | 720,2 | — |
| `E2B gen #1` | 953 | 1.703 | 751,6 | `'Ok'` |
| `E2B gen #2` (caliente) | **147** | 1.704 | 752,6 | `'Listo'` |
| `LOAD E4B swap` (`reasoning`) | 5.412 | 3.534 | 901,5 | — |
| `E4B gen #1` | 623 | 3.546 | 920,8 | `'Ok'` |
| `E4B gen #2` (caliente) | **218** | 3.546 | 925,2 | `'Dos'` |
| `POST-UNLOAD` (`reasoning`) | — | **15** | **279,4** | VRAM liberada 99,6% |

## 2. Verificaciones de estabilidad y SRMP

- **Single Resident Model Policy (SRMP):** Verificado en `tests/test_single_resident_policy_contracts.py` y `tests/test_model_residency.py` (ambos incluidos en la corrida **108 passed, 0 failed**).
- **Streaming y cancelación:** Verificado en `tests/test_litert_stream_api.py`, `tests/test_litert_sampling.py`, `tests/test_litert_structured_messages.py` (todos PASS).
- **Errores / OOM:** **0** durante toda la prueba de carga, generación, swap E2B→E4B y descarga limpia.
- **Reuso de modelo residente:** Las generaciones calientes E2B (`147 ms`) y E4B (`218 ms`) confirman que el modelo no se recarga en cada mensaje.

## 3. Datos previos de carga cognitiva (`core_24_e2b_e4b.json`)

- En `ASCORE_PHASE_2_2_FINAL_REPORT.md`: 96 inferencias GPU continuas (`E2B`/`E4B` × `NORMAL`/`HIGH`) completadas con **0 vacías, 0 errores, 0 OOM**.

## 4. Veredicto

**PASS** — Estabilidad térmica/VRAM, descarga real de GPU, swap limpio y política SRMP verificados en hardware real.
