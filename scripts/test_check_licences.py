import pytest
from check_licences import Verdict, classify


@pytest.mark.parametrize(
    "licence",
    [
        "MIT",
        "Apache-2.0",
        "BSD-3-Clause",
        "BSD-2-Clause",
        "ISC",
        "0BSD",
        "MIT-0",
        "PSF-2.0",
        "MIT License",
        "BSD License",
        "Apache Software License",
        "Apache-2.0 OR BSD-3-Clause",
        "MIT AND PSF-2.0",
        "BlueOak-1.0.0",
    ],
)
def test_permissive_licences_pass(licence: str) -> None:
    assert classify("somepkg", licence) is Verdict.OK


@pytest.mark.parametrize(
    "licence",
    [
        "GPL-3.0",
        "LGPL-3.0-or-later",
        "AGPL-3.0",
        "SSPL-1.0",
        "MPL-2.0",
        "RSALv2",
        "",
        "UNKNOWN",
        "MIT AND GPL-2.0",
    ],
)
def test_copyleft_or_unknown_licences_fail(licence: str) -> None:
    assert classify("somepkg", licence) is Verdict.VIOLATION


def test_or_expression_passes_if_any_option_is_permissive() -> None:
    assert classify("somepkg", "GPL-2.0 OR MIT") is Verdict.OK


def test_documented_exception_is_allowed() -> None:
    assert classify("certifi", "MPL-2.0") is Verdict.EXCEPTION


def test_exception_is_tied_to_package_and_licence() -> None:
    assert classify("other", "MPL-2.0") is Verdict.VIOLATION
    assert classify("certifi", "GPL-3.0") is Verdict.VIOLATION


def test_short_spdx_licence_field_preferred_over_classifiers() -> None:
    from check_licences import python_licence

    assert python_licence("certifi") == "MPL-2.0"  # classifier says "Mozilla Public License 2.0"


def test_self_hosted_fonts_are_a_documented_exception() -> None:
    assert classify("@fontsource/inter", "OFL-1.1") is Verdict.EXCEPTION
    assert classify("some-lib", "OFL-1.1") is Verdict.VIOLATION
