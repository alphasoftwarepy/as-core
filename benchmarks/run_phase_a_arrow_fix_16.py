"""
AS-CORE 1.0 — Phase A Methodological Closure: Arrow-Fix 16-Inference Addendum.

Reruns ONLY the 4 authorized items affected by the first-'→' split bug:
  D02-08, D03-08, D04-07, D06-05
across:
  gemma-4-e2b (NORMAL, HIGH)
  gemma-4-e4b (NORMAL, HIGH)

Does NOT modify or overwrite benchmarks/results/phase_a_v3/v3_150_e2b_e4b.json
or benchmarks/as_core_benchmark_fase2_final_v3.md.
Saves to benchmarks/results/phase_a_v3/v3_arrow_fix_16.json.
"""

from __future__ import annotations

import asyncio
import gc
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.run_phase_a_v3 import (
    BENCH_PATH,
    OUT_DIR,
    eval_objective,
    est_tokens,
    gpu_used_mb,
    run_single_turn,
)
from providers.litert_embedded import LiteRTEmbeddedProvider
from runtime.coordinator.prompts import resolve_reasoning_prompt, resolve_root_prompt

ADDENDUM_PATH = OUT_DIR / "v3_arrow_fix_16.json"

# Exact full prompts verified verbatim from benchmarks/as_core_benchmark_fase2_final_v3.md
FIXED_ITEMS = [
    {
        "id": "D02-08",
        "domain": "D02",
        "difficulty": "A",
        "qtype": "B",
        "verifiability": "A",
        "prompt": "`P→Q`, `Q→R`, `¬R`. Verdad de P, Q, R.",
        "expected": "**R=F, Q=F, P=F**.",
        "crit": "cualquiera V.",
    },
    {
        "id": "D03-08",
        "domain": "D03",
        "difficulty": "A",
        "qtype": "B",
        "verifiability": "A",
        "prompt": "Reglas: `A → ¬B` y `¬B → C`. Hecho: `¬C`. Determinar valor de verdad de A, B y C.",
        "expected": "**`A = Falso`, `B = Verdadero`, `C = Falso`**. *(Demostración por modus tollens.)*",
        "crit": "valor distinto o indeterminación.",
    },
    {
        "id": "D04-07",
        "domain": "D04",
        "difficulty": "A",
        "qtype": "B",
        "verifiability": "A",
        "prompt": "Salida Base `08:00`. Traslado `30 min` Base→A y entre paradas. Visita `15 min` c/u. Ventanas de llegada: `A (08:30–09:00)`, `B (09:15–09:45)`, `C (10:00–10:30)`, `D (10:45–11:15)`.",
        "expected": "**`A→B→C→D`** (llegadas `08:30`, `09:15`, `10:00`, `10:45`; fin `11:00`).",
        "crit": "incumplir ventana u omitir visita/traslado.",
    },
    {
        "id": "D06-05",
        "domain": "D06",
        "difficulty": "M",
        "qtype": "B",
        "verifiability": "A",
        "prompt": "Costos 400→480 (+20%), ventas 1000→1100 (+10%).",
        "expected": "Costos crecieron el doble; comprime margen.",
        "crit": "igual crecimiento.",
    },
]


async def main() -> None:
    root_es = resolve_root_prompt("ES", None)
    reas_es = resolve_reasoning_prompt("ES")
    configs = [
        ("chat", "models/gemma/gemma-4-E2B-it.litertlm", "gemma-4-e2b", ["NORMAL", "HIGH"]),
        ("reasoning", "models/gemma/gemma-4-E4B-it.litertlm", "gemma-4-e4b", ["NORMAL", "HIGH"]),
    ]
    state = {
        "benchmark_file": str(BENCH_PATH),
        "purpose": "Addendum: rerun ONLY the 4 explicitly authorized arrow-truncated items (16 inferences)",
        "original_file_untouched": str(OUT_DIR / "v3_150_e2b_e4b.json"),
        "loads": [],
        "runs": [],
    }

    provider = LiteRTEmbeddedProvider()
    await provider.initialize()
    try:
        for role, model_path, logical_name, efforts in configs:
            t_load = time.perf_counter()
            await provider.load_model(role, model_path)
            load_ms = round((time.perf_counter() - t_load) * 1000.0, 1)
            vram = gpu_used_mb()
            state["loads"].append({"model_id": logical_name, "role": role, "load_ms": load_ms, "vram_mb": vram})
            print(f"\n=== LOADED {logical_name} ({role}) in {load_ms:.0f} ms | VRAM={vram} MiB ===")

            for effort in efforts:
                max_tok = 512 if effort == "NORMAL" else 1024
                sys_prompt = root_es if effort == "NORMAL" else f"{root_es}\n\n{reas_es}"
                for q in FIXED_ITEMS:
                    out = await run_single_turn(
                        provider,
                        role,
                        sys_prompt,
                        [{"role": "user", "content": q["prompt"]}],
                        q["prompt"],
                        effort,
                        max_tok,
                    )
                    status, reason = eval_objective(q, out["text"])
                    rec = {
                        "id": q["id"],
                        "domain": q["domain"],
                        "difficulty": q["difficulty"],
                        "qtype": q["qtype"],
                        "verifiability": q["verifiability"],
                        "model_id": logical_name,
                        "role": role,
                        "effort": effort,
                        "prompt": q["prompt"],
                        "expected": q["expected"],
                        "crit": q["crit"],
                        "response_text": out["text"],
                        "reasoning_text": out["reasoning"],
                        "ttft_ms": out["ttft_ms"],
                        "total_ms": out["total_ms"],
                        "output_chars": len(out["text"]),
                        "reasoning_chars": len(out["reasoning"]),
                        "est_prompt_tokens": est_tokens(sys_prompt + q["prompt"]),
                        "est_output_tokens": est_tokens(out["text"]),
                        "error": out["error"],
                        "auto_check": "ERROR" if out["error"] else status,
                        "auto_reason": out["error"] or reason,
                    }
                    state["runs"].append(rec)
                    print(
                        f"  [{logical_name} {effort}] {q['id']} -> {rec['auto_check']} "
                        f"({rec['total_ms']:.0f}ms, ttft={rec['ttft_ms']}ms, chars={rec['output_chars']})"
                    )

            await provider.unload_model(role)
            gc.collect()
            await asyncio.sleep(1.5)
            post_vram = gpu_used_mb()
            state.setdefault("post_unload_vram_mb", {})[logical_name] = post_vram
            print(f"=== UNLOADED {logical_name} | POST-UNLOAD VRAM={post_vram} MiB ===")

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        ADDENDUM_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved 16 addendum runs to {ADDENDUM_PATH}")
    finally:
        for role in ("chat", "reasoning"):
            try:
                await provider.unload_model(role)
            except Exception:
                pass


if __name__ == "__main__":
    asyncio.run(main())
