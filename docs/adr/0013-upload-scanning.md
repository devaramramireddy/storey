# 0013. Pluggable upload scanning with built-in safety checks

- Status: Accepted
- Date: 2026-11-29
- Requirements: ING-8, §8.1

## Context
ING-8 requires uploaded files to be virus-scanned in an isolated worker. ClamAV, the common open-source scanner, is GPL-2.0, so we cannot ship it (ADR 0011). Customers running private deployments usually have their own scanning in place.

## Decision
- The worker calls a `Scanner` before any parsing. A blocked file ends in status `failed` with the message "This file was blocked by the virus and safety scan: <reason>".
- The default `BuiltinScanner` rejects:
  - the EICAR test signature;
  - macro-enabled Office files (`vbaProject.bin`);
  - encrypted zip entries;
  - zip bombs (uncompressed size over 20 times the file size, or over 2 GB);
  - files whose magic bytes don't match the extension.
- `ClamdScanner` speaks the clamd INSTREAM protocol over TCP to an operator-provided clamd. It is enabled with `STOREY_SCANNER=clamd` and `STOREY_CLAMD_URL`. A compose profile `av` runs ClamAV for local testing; we don't distribute it.
- Parsing itself runs only in the worker, with a job timeout and size limits.

## Consequences
- Out of the box, dev and SaaS block known-dangerous file shapes but don't match malware signatures. **Before the hosted launch, SaaS must enable a signature scanner** (clamd, or a cloud scanning service). This is tracked in the threat model.
- Customers can plug in their own scanner without code changes.
