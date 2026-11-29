# 0011. Licence policy: scope and reviewed exceptions

- Status: Accepted
- Date: 2026-11-29
- Requirements: §6 principle 7, §12

## Context
The policy allows only MIT, Apache 2.0 and BSD "in anything we distribute". M0 review found three cases the wording did not settle:

- **certifi** (MPL-2.0) ships at runtime: httpx depends on it for its CA certificate bundle, and there is no maintained drop-in alternative.
- **lightningcss** (MPL-2.0, via Tailwind) and **caniuse-lite** (CC-BY-4.0) run only at build time. Their output is CSS and data, not their code.
- **axe-core** (MPL-2.0) is used only in tests.

## Decision
1. **Scope.** The policy covers shipped code: Python runtime dependencies (no dev group) and JS production dependencies (no devDependencies), plus container base images. Build-only and test-only tools are out of scope because they are never distributed.
2. **Permissive set.** MIT, MIT-0, Apache-2.0, BSD-2/3-Clause, ISC, 0BSD, PSF-2.0, BlueOak-1.0.0, Unlicense, CC0-1.0, Zlib. SPDX `OR` expressions pass if any option is permissive; `AND` expressions need every part to be permissive.
3. **Reviewed exceptions** are listed by package *and* licence in `scripts/check_licences.py`, each with a reason:
   - `@fontsource/*` / OFL-1.1: the Inter, IBM Plex Sans and Noto Sans Arabic font files, self-hosted so viewers' browsers never contact a third-party font service (privacy). Fonts are not software; the OFL allows bundling them unmodified with any software.
   - `certifi` / MPL-2.0: shipped unmodified. MPL-2.0 is file-level copyleft, so our code is unaffected; the obligation is to keep its licence notice and make its source available, which PyPI already does. Any modification to certifi files is not allowed.
4. **Enforcement.** CI runs `scripts/check_licences.py` (`make licences`) and fails on any shipped package outside the permissive set or the exceptions list. New exceptions need an ADR update.

## Consequences
- The policy is enforced automatically instead of by memory.
- Build tools such as Tailwind can be used without replacing their transitive dependencies.
- Adding an exception is deliberately visible: a code change plus this ADR.
