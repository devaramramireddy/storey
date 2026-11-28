# 0004. Formulas compile through Lark and SQLGlot

- Status: Accepted
- Date: 2026-11-29
- Requirements: FRM-1..5

## Context
Users write Excel-like formulas. Evaluating user input as code is an injection risk, and running formulas in the browser would bypass access controls and could disagree with the server.

## Decision
`packages/formula` parses formulas with a Lark grammar into an AST, type-checks against the semantic model (deciding calculated column versus measure), and compiles to a SQLGlot expression handed to the semantic compiler. Never Python `eval`, never browser execution.

## Consequences
- Whitelisted functions only; unknown identifiers fail with plain-English errors.
- Every function needs grammar, type rule, compiler rule and tests.
- Live preview requires a server round-trip.
