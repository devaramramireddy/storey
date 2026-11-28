# 0010. Our own small tool-calling agent loop

- Status: Accepted
- Date: 2026-11-29
- Requirements: CHT-2, CHT-3, CHT-7

## Context
The assistant answers data questions only, with five fixed tools, strict scope and full provenance. Agent frameworks add dependencies, hidden prompts and behaviour that is hard to audit.

## Decision
`packages/agent` implements a small loop: scope check → model call with the fixed tool schemas → validate tool arguments with Pydantic → execute through the semantic layer → return delimited results → repeat up to a fixed step limit. Prompts are versioned files in the repo. Cell data is always passed as delimited, untrusted data, never as instructions.

## Consequences
- Every prompt, tool call and limit is visible and testable; the golden and adversarial suites test the whole loop.
- We maintain retries, streaming and tool-call parsing ourselves.
