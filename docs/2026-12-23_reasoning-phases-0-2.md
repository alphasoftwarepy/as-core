# 2026-12-23 — Reasoning & Deliberation Hardening (Phases 0–2)

## Summary

Completed read-only contract probing, pilot baseline scoring, provider parameter propagation, and separated reasoning channel transport across four clean, flag-gated commits on `main`. All flags remain `false` / `"off"` in production defaults.

## Verified Commits

| Phase | SHA | Summary |
|---|---|---|
| **1.3** | `73d5c08` | Replaced deprecated `send_message_async` with `send_message_stream` in `providers/litert_embedded.py` (`tests/test_litert_stream_api.py`). |
| **1.1** | `3200af1` | Gated `top_k` payload forwarding in `providers/llamacpp_provider.py` behind `providers.llamacpp.send_top_k: false` (`tests/test_llamacpp_payload_topk.py`). |
| **1.2** | `e43ba04` | Gated `SamplerConfig(temperature, top_k, top_p)` and `max_output_tokens` in `providers/litert_embedded.py` behind `providers.litert_embedded.apply_sampling: false` (`tests/test_litert_sampling.py`). |
| **2.1/2.2** | `6df80ae` | Added `ThinkingConfig` + `filter_channel_content_from_kv_cache=True` + `Message.channels['thought']` extraction, `DeltaContent.reasoning_content`, and `reasoning_visibility` modes (`off`/`trace`/`stream`) in `api/streaming.py`. |

## Evidence & Test Results

- **Unit suite (`6df80ae`):** `14 passed in 0.62s`.
- **Phase 0.1 dynamic contract probe:**
  - `litert-lm 0.21.0` (WebGPU / Direct3D 12): Gemma 4 E2B (`M1`) and E4B (`M2`) accepted `SamplerConfig` on GPU without errors and returned separated `Message.channels['thought']` when `ThinkingConfig(enable_thinking=True, thinking_token_budget=256)` was passed.
  - `llama-server b10649`: `top_k=10` accepted with 0 HTTP 400 responses on OLMoE (`M3`) and Qwen3-VL 8B Instruct (`M4`); both returned `reasoning_content` of 0 chars under the probed flags.
- **Phase 2 GPU integration (`M1`/`M2`, `thinking=on`, `budget=256`, `max_tokens=512`):**
  - `M1` (`chat`): `off` `6,796 ms` / `trace` `7,090 ms` (`chars=661`) / `stream` `6,852 ms` (`reas_chars=661`, `content_chars=628`).
  - `M2` (`reasoning`): `off` `11,713 ms` / `trace` `12,257 ms` (`chars=685`) / `stream` `11,672 ms` (`reas_chars=685`, `content_chars=644`).
  - VRAM returned cleanly to `5941 / 15 MiB` after unload.

## Decisions & Pending Items

- Production defaults kept strictly at `off` / `false` (`reasoning_visibility: "off"`, `thinking: "off"`, `apply_sampling: false`, `send_top_k: false`).
- **Next planned phases (not started, require authorization):**
  - **Phase 3:** `PROFILE_REASONING` with concise additive prompt + A/B evaluation against baseline with equivalent sampling parameters.
  - **Phase 4:** Observational deterministic constraint validators (`JSON`, bullets, word limits).
  - **Phase 5:** Deliberation integration in `AgentControlRunner` (deferred pending Phase 3–4 evidence).
