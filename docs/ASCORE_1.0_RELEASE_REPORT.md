# AS-CORE 1.0 — INFORME DE INSTALACIÓN Y CIERRE

**Estado:** **PASS (empaquetado e instalación auditados)**  
**Fecha:** 2026-12-24  

## 1. Versiones de SDK verificadas (`.venv_predator`, Python `3.14.10`)

| Paquete | Versión instalada |
|---|---|
| `fastapi` | `0.168.3` |
| `uvicorn` | `0.58.0` |
| `pydantic` | `2.14.4` |
| `pydantic-settings` | `2.16.4` |
| `SQLAlchemy` | `2.1.10` |
| `faiss-cpu` | `1.16.1` |
| `sentence-transformers` | `6.3.0` |
| `rank-bm25` | `0.2.2` |
| `litert-lm` | `0.21.0` |
| `pypdf` | `4.0.1` |
| `python-docx` | `0.8.11` |
| `openpyxl` | `3.1.5` |

## 2. Modelos soportados (no incluidos en el instalador)

| Rol lógico (`config.yaml`) | ID | Archivo | Provider | VRAM pico medida |
|---|---|---|---|---:|
| `chat` / `code` | `gemma-4-e2b` | `models/gemma/gemma-4-E2B-it.litertlm` | `litert_embedded` | 1.704 MiB |
| `reasoning` | `gemma-4-e4b` | `models/gemma/gemma-4-E4B-it.litertlm` | `litert_embedded` | 3.546 MiB |
| `olmoe` (opcional) | `olmoe` | `models/moe_poc/models/OLMoE-1B-7B-0924-Instruct-Q4_K_M.gguf` | `llamacpp` | — |
| `qwen3vl` (opcional) | `qwen3vl-8b` | `models/Dense/Qwen3VL-8B-Instruct-Q4_K_M.gguf` | `llamacpp` | — |
| `codegemma` (opcional) | `codegemma-2b` | `models/gemma/codegemma-2b-Q4_K_M.gguf` | `llamacpp` | — |

## 3. Guía de instalación (entorno limpio)

1. Crear entorno virtual:
   ```powershell
   python -m venv .venv_predator
   .\.venv_predator\Scripts\Activate.ps1
   ```
2. Instalar dependencias:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copiar `.env.example` a `.env` (`HOST=127.0.0.1`, `PORT=8000`, `ASCODE_ENABLE_RAG_MODE=true`).
4. Colocar los archivos `.litertlm` de Gemma E2B y E4B en `models/gemma/`.
5. Crear directorios requeridos si no existen: `data/uploads`, `data/embeddings`, `logs`, `cache`.

*(Nota: `scripts/install.ps1` usa `venv` por defecto y hace check del CLI `litert-lm`; `scripts/run.ps1` ya prioriza `.venv_predator > .venv > venv`.)*

## 4. Guía de inicio y uso

- Ejecutar `scripts\Start-AS-Core.bat` (o `powershell -File scripts\run.ps1`).
- Espera `/health` en `http://127.0.0.1:8000/health` y abre automáticamente `http://localhost:8000`.
- En la UIX:
  - Crear/renombrar/eliminar proyectos y chats desde el sidebar izquierdo.
  - Elegir **Gemma 4 E2B** (rápido) o **Gemma 4 E4B** (razonamiento) y esfuerzo `NORMAL`/`HIGH`.
  - Adjuntar documentos (`.txt`, `.md`, `.pdf`, `.docx`, `.xlsx`) para RAG por sesión/proyecto.
  - Activar cualquiera de las 6 Skills oficiales desde el panel ✨ **Skills**.

## 5. Diagnóstico rápido

- Estado del servidor: `GET http://127.0.0.1:8000/health` y `GET http://127.0.0.1:8000/v1/status`.
- Integridad SQLite: `PRAGMA integrity_check;` y `PRAGMA foreign_key_check;` sobre `data/rag.db`.
- Depuración RAG: `POST /api/rag/retrieve?query=...&session_id=...` y `POST /api/rag/context?query=...&session_id=...`.
- VRAM en uso: `nvidia-smi --query-gpu=memory.used,memory.free --format=csv`.

## 6. Respaldo y recuperación

- **Respaldo:** Con el servidor detenido, copiar:
  - `data/rag.db` (proyectos, chats, mensajes, memoria de trabajo, metadatos RAG)
  - `data/embeddings/faiss.index` y `data/embeddings/id_mapping.pkl`
  - `data/uploads/` (archivos originales)
  - `config.yaml` y `.env`
- **Recuperación:** Restaurar los mismos archivos en sus rutas originales con el servidor detenido y verificar `PRAGMA integrity_check = ok`.

## 7. Hallazgos pendientes de higiene (no bloqueantes para 1.0)

- 12 archivos de tests heredados `tests/test_moe_*.py` fallan al recolectarse porque `gguf` no está instalado en `.venv_predator`. Ejecutar la suite core con lista explícita de tests o instalar `gguf` solo si se retoma desarrollo MoE.
- `scripts/install.ps1` aún crea `venv` en lugar de `.venv_predator` y verifica `litert-lm` CLI (histórico) en vez del paquete Python `litert_lm`.
- No se realizó prueba de instalación descargando paquetes en un venv separado para respetar la regla de no alterar/descargar dependencias externas en esta corrida.
