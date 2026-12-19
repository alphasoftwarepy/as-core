# AS-CORE — `PREDATOR_GREEN_FINAL` Baseline Técnico

> **Estado:** `GREEN` / **FREEZE**  
> **Fecha:** 2026-12-18  
> **Repositorio:** `alphasoftwarepy/as-core` (`main`)

---

## 1. Hardware y Entorno Operativo

| Componente | Especificación Real Medida |
| :--- | :--- |
| **Equipo** | Acer Predator Helios 300 |
| **CPU** | Intel Core i7-10750H (6 cores / 12 threads @ 2.60 GHz) |
| **GPU** | NVIDIA GeForce RTX 2060 (6 GB VRAM / 6144 MiB total, 5955 MiB libres) |
| **RAM** | 16 GB (15.84 GB instalada) |
| **Sistema Operativo** | Windows 10 Home (`10.0.19045`, Build `19045`, 64 bits) |
| **Driver NVIDIA** | `621.47` (CUDA UMD `13.5`) |
| **Python / Entorno** | Python `3.14.10` en `C:\as-core\.venv_predator` |
| **Runtime LiteRT-LM** | `litert-lm 0.21.0` (`litert-lm-api 0.21.0`, WebGPU / Direct3D 12) |
| **Runtime llama.cpp** | `llama-server.exe` build `10649` (`0.3.0-dev`, commit `2bb9bddaf`, CUDA 12) |
| **Espacio libre en `C:`** | `409.94 GB` |

---

## 2. Inventario Definitivo de Modelos Activos (5 Modelos, 2 Runtimes)

### A. LiteRT-LM (`litert_embedded` — WebGPU / Direct3D 12)

| Rol | Modelo | Archivo | Tamaño | SHA-256 | VRAM | Load | Warm TTFT | Velocidad |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| `chat` (y alias `code`) | **Gemma 4 E2B** | `models/gemma/gemma-4-E2B-it.litertlm` | 2366.86 MB | `3BBD6AF6E175FEC302CF1A0EBBBF13A0DD15A446215E20ABEC980042D9F27415` | 1320 MB (post-close: 14 MB) | 7.07 s | 124–160 ms | ~76.3–81.6 tok/s |
| `reasoning` | **Gemma 4 E4B** | `models/gemma/gemma-4-E4B-it.litertlm` | 3490.00 MB | `0B2A8980CE155FD97673D8E820B4D29D9C7D99B8FA6806F425D969B145BD52E0` | 3048 MB (post-close: 15 MB) | 15.84 s | 218–244 ms | ~46.1–47.7 tok/s |

### B. llama.cpp — CUDA 12 (`llamacpp`)

| Rol | Modelo | Archivo | `ngl` | Tamaño | SHA-256 | VRAM | Warm TTFT | Velocidad |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: |
| `olmoe` | **OLMoE 1B-7B** | `models/moe_poc/models/OLMoE-1B-7B-0924-Instruct-Q4_K_M.gguf` | 99 | 4018.32 MB | `3BD9EC48045F526508956EF663C5C11DBB3EF791A06F4E10A6BE88379C40E1FE` | 4388 MB | 49.5–65.4 ms | 161.5–176.6 tok/s |
| `qwen3vl` *(solo texto)* | **Qwen3VL 8B** | `models/Dense/Qwen3VL-8B-Instruct-Q4_K_M.gguf` | 36 | 4794.87 MB | `67D1659BFE71B89D50B45A4AD1A9E5B997E5BB16CE5DA66A6A6167ABD569E9E2` | 4838 MB | 95.2–169.4 ms | 32.4–33.9 tok/s |
| `codegemma` *(código/FIM)* | **CodeGemma 2B** | `models/gemma/codegemma-2b-Q4_K_M.gguf` | 99 | 1554.74 MB | `4747CAAF4DC51A6E7AD6DF5FE26F4C485D847998BD58933EAF011F76E5273C14` | 1784–1788 MB | 26.0–54.7 ms | 97.5–100.5 tok/s |

> **Alcance de modelos:**
> - **Qwen3VL 8B** funciona exclusivamente en **modo texto** (no dispone de archivo `mmproj`). La visión queda fuera de alcance actual por decisión de producto, no como defecto del runtime.
> - **CodeGemma 2B** es un especialista en **code completion y FIM nativo**. No se utiliza como modelo general de chat ni agente autónomo.

---

## 3. Modelos Retirados y Espacio Recuperado

Estos tres modelos fueron retirados por decisión de inventario y optimización (no eran duplicados binarios exactos):

| Modelo Retirado | Archivo | Tamaño Recuperado | SHA-256 |
| :--- | :--- | :---: | :--- |
| Gemma 4 E4B GGUF | `models/gemma/gemma-4-E4B-it-Q4_0.gguf` | 4378.14 MB | `A555B900214B477D8880E7832E0B8925E139B0159640036B09FE472B6F2097F2` |
| Qwen1.5 MoE | `models/moe_poc/models/qwen1.5-moe-a2.7b-q4_k_m.gguf` | 9056.22 MB | `EA7AD4AB600E2F2E912E577C5EDE1E96530F98D432704717F7DA8682266BE050` |
| Gemma 3n E2B LiteRT | `models/gemma/gemma-3n-E2B-it-int4.litertlm` | 3486.47 MB | `2ED7BC3A0026C93D5B8A4544B352D9D00CD66FF0BAC3EF6A20AC3D2CBA4010D6` |
| **Total** | | **16920.83 MB (~16.52 GB)** | |

---

## 4. Validación y Regresión Obligatoria

| Suite | Resultado | Tiempo |
| :--- | :---: | :---: |
| Core (`lifecycle`, `residency` GPU, `transitions`, `SRMP`, `phase_2_1s`, `phase_2_1t`, `uix_profile_preset`, `deterministic_continuity`) | **74 / 74 PASSED** | 24.89 s |
| Providers / Swap / UIX / Cross-provider (`test_llamacpp_provider.py`, `test_model_swapping.py`, `test_p2_ui_model_validation.py`, `test_cross_provider_physical.py`) | **12 / 12 PASSED** | 96.35 s |
| **Total Obligatorio** | **86 / 86 PASSED** | **121.24 s** |

- Pruebas históricas de investigación MoE (`tests/test_moe_b*.py`) quedan separadas del inventario activo (requieren paquete opcional `gguf`).

---

## 5. Invariantes y Componentes Preservados

- **SRMP (Single Resident Model Policy):** Preservado y verificado.
- **Selección manual del modelo físico:** Preservada en `config.yaml` y `ui/index.html` (sin swaps automáticos).
- **Perfiles de hardware:** Perfiles ASUS (`ultra_light`, `balanced`, `performance`) intactos; perfil independiente `PREDATOR_RTX2060_6GB` agregado en `config.yaml`.
- **Subsistema cognitivo congelado:** Phase 0, Phase 1, `RuntimeCoordinator`, RAG, Graph, Memory y Skills sin modificaciones.

---

## 6. Limitaciones Conocidas

1. **Visión fuera de alcance:** `Qwen3VL 8B` opera solo en modo texto (sin `mmproj`).
2. **CodeGemma 2B:** Limitado a code completion y FIM (sin chat template).
3. **`DeprecationWarning` menor:** `providers/litert_embedded.py` utiliza `litert_lm.Backend.GPU` (funcional en `0.21.0`).
4. **Tests MoE históricos:** `tests/test_moe_b*.py` requieren el paquete opcional `gguf`.
