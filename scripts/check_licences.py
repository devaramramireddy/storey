"""Fails if any shipped (runtime) dependency has a non-permissive licence.

Policy: PROJECT_PLAN §6.7 and ADR 0011. Checks Python runtime packages (from
uv.lock, no dev group) and production JS packages (pnpm, no devDependencies).
Build-only and dev-only tools are out of scope because they are never shipped.

Usage: uv run python scripts/check_licences.py
"""

import json
import re
import subprocess
import sys
from enum import Enum
from importlib.metadata import PackageNotFoundError, distribution

PERMISSIVE = {
    "MIT",
    "MIT-0",
    "APACHE-2.0",
    "BSD-2-CLAUSE",
    "BSD-3-CLAUSE",
    "ISC",
    "0BSD",
    "PSF-2.0",
    "PYTHON-2.0",
    "BLUEOAK-1.0.0",
    "UNLICENSE",
    "CC0-1.0",
    "ZLIB",
    # Trove classifier spellings
    "MIT LICENSE",
    "BSD LICENSE",
    "APACHE SOFTWARE LICENSE",
    "ISC LICENSE (ISCL)",
    "PYTHON SOFTWARE FOUNDATION LICENSE",
}

# Reviewed exceptions: (package, licence) -> reason. Keep in sync with ADR 0011.
EXCEPTIONS = {
    ("certifi", "MPL-2.0"): "CA bundle required by httpx; shipped unmodified (ADR 0011)",
}


# Font files are not software; OFL-1.1 permits bundling and self-hosting (ADR 0011).
PREFIX_EXCEPTIONS = {
    ("@fontsource/", "OFL-1.1"): "self-hosted UI fonts, shipped unmodified (ADR 0011)",
}


class Verdict(Enum):
    OK = "ok"
    EXCEPTION = "exception"
    VIOLATION = "violation"


def _term_ok(term: str) -> bool:
    return term.strip().strip("()").upper() in PERMISSIVE


def _expression_ok(licence: str) -> bool:
    """SPDX-ish: OR needs one permissive option; AND needs all parts permissive."""
    options = re.split(r"\s+OR\s+", licence, flags=re.IGNORECASE)
    return any(
        all(_term_ok(part) for part in re.split(r"\s+AND\s+", option, flags=re.IGNORECASE))
        for option in options
    )


def classify(package: str, licence: str) -> Verdict:
    if (package.lower(), licence) in EXCEPTIONS:
        return Verdict.EXCEPTION
    if any(package.startswith(prefix) and licence == lic for prefix, lic in PREFIX_EXCEPTIONS):
        return Verdict.EXCEPTION
    if licence and _expression_ok(licence):
        return Verdict.OK
    return Verdict.VIOLATION


def python_licence(package: str) -> str:
    meta = distribution(package).metadata
    if expr := meta.get("License-Expression"):
        return expr
    field = (meta.get("License") or "").strip()
    if field and "\n" not in field and len(field) <= 40:  # short SPDX-style value
        return field
    classifiers = [
        c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")
    ]
    if classifiers:
        return " OR ".join(classifiers)
    return field.splitlines()[0] if field else ""


def python_runtime_packages() -> list[str]:
    out = subprocess.run(
        ["uv", "export", "--no-dev", "--no-hashes", "--no-emit-workspace", "--frozen"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted(
        {
            line.split("==")[0].split("[")[0].strip()
            for line in out.splitlines()
            if line and not line.startswith(("#", " ", "-"))
        }
    )


def js_production_packages() -> list[tuple[str, str]]:
    out = subprocess.run(
        ["pnpm", "licenses", "list", "--prod", "--json"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    data: dict[str, list[dict[str, str]]] = json.loads(out) if out.strip() else {}
    return [(pkg["name"], licence) for licence, pkgs in data.items() for pkg in pkgs]


def main() -> int:
    results: list[tuple[str, str, str, Verdict]] = []
    for name in python_runtime_packages():
        try:
            licence = python_licence(name)
        except PackageNotFoundError:
            licence = ""  # not installed for this platform; fails loudly below
        results.append(("python", name, licence, classify(name, licence)))
    for name, licence in js_production_packages():
        results.append(("js", name, licence, classify(name, licence)))

    for ecosystem, name, licence, verdict in results:
        if verdict is not Verdict.OK:
            print(f"{verdict.value.upper():9} {ecosystem:6} {name} ({licence or 'unknown'})")
    violations = [r for r in results if r[3] is Verdict.VIOLATION]
    print(f"Checked {len(results)} shipped packages: {len(violations)} violation(s).")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
