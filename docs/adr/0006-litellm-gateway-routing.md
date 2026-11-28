# 0006. LiteLLM gateway with routing by data classification

- Status: Accepted
- Date: 2026-11-29
- Requirements: LLM-1..6

## Context
Workspaces want to choose providers, bring their own keys and keep confidential data away from providers that retain data. We also need consistent usage accounting.

## Decision
All model calls go through a self-hosted LiteLLM proxy (MIT core only; enterprise features are not used). The API picks the allowed model per call from the highest classification involved: `public`/`internal` → any approved provider; `confidential` → zero-retention providers or local models; `restricted` → local/on-prem only. BYO keys are envelope-encrypted and never returned to the browser.

## Consequences
- One OpenAI-compatible API for all providers, including Ollama and vLLM.
- Routing policy is enforced in our API, not trusted to the gateway alone.
- LiteLLM is an extra service to run and to keep patched.
