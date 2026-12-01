"""Check the reference model against the case tables in the SAS test program.

This runs without SAS. It shows that the backport algorithms and the
expected values agree with each other and with exact arithmetic. Whether
they agree with SAS Viya is checked only by running the SAS test program.
"""

from __future__ import annotations

import math
import random
import re
import string
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reference import MACEPS, MISSING, Missing, compfuzz_miss, expm1

SAS_TEST = Path(__file__).resolve().parents[2] / "sas" / "test_viya_backports.sas"
MISSING_CODES = {".", "_", *string.ascii_uppercase}


def _value(token: str):
    return Missing(token) if token in MISSING_CODES else float(token)


def _cases(dataset: str) -> list[list[str]]:
    text = SAS_TEST.read_text(encoding="utf-8")
    match = re.search(rf"data {dataset};.*?datalines;\n(.*?)\n;\n", text, flags=re.DOTALL)
    assert match, f"no datalines for {dataset} in {SAS_TEST.name}"
    return [line.split() for line in match.group(1).splitlines() if line.strip()]


CFM_CASES = _cases("bp_cfm_cases")
EXPM1_CASES = _cases("bp_expm1_cases")


def test_case_names_are_unique():
    for cases in (CFM_CASES, EXPM1_CASES):
        names = [row[0] for row in cases]
        assert len(names) == len(set(names))


@pytest.mark.parametrize("row", CFM_CASES, ids=[row[0] for row in CFM_CASES])
def test_compfuzz_miss_cases(row):
    _, nargs, *values = row
    v1, v2, fuzz, scale, expected = (_value(t) for t in values)
    args = [v1, v2, fuzz, scale][: int(nargs)]
    assert compfuzz_miss(*args) == expected


def test_missing_order_matches_sas_sort_order():
    order = [Missing("_"), Missing("."), *(Missing(c) for c in string.ascii_uppercase)]
    for i, a in enumerate(order):
        for j, b in enumerate(order):
            assert compfuzz_miss(a, b) == float((i > j) - (i < j))
        assert compfuzz_miss(a, -1e308) == -1.0
        assert compfuzz_miss(-1e308, a) == 1.0


def test_compfuzz_miss_rejects_wrong_arity():
    assert compfuzz_miss(1.0) == MISSING
    assert compfuzz_miss(1.0, 2.0, 0.0, 1.0, 5.0) == MISSING


@pytest.mark.parametrize("row", EXPM1_CASES, ids=[row[0] for row in EXPM1_CASES])
def test_expm1_cases(row):
    _, x, expected = row
    x, expected = _value(x), _value(expected)
    got = expm1(x)
    if isinstance(expected, Missing):
        assert got == MISSING
    elif expected == 0:
        assert got == 0
    else:
        assert abs(got - expected) <= 4 * MACEPS * abs(expected)


def test_expm1_expected_values_are_exact():
    mpmath = pytest.importorskip("mpmath")
    mpmath.mp.prec = 200
    for name, x, expected in EXPM1_CASES:
        if x == ".":
            continue
        assert float(mpmath.expm1(mpmath.mpf(float(x)))) == float(expected), name


def test_expm1_accuracy_on_random_points():
    mpmath = pytest.importorskip("mpmath")
    mpmath.mp.prec = 200
    rng = random.Random(20261130)
    points = [rng.uniform(-0.5, 0.5) * 10.0 ** -rng.randint(0, 15) for _ in range(2000)]
    points += [rng.uniform(-40, 700) for _ in range(500)]
    for x in points:
        exact = float(mpmath.expm1(mpmath.mpf(x)))
        assert abs(expm1(x) - exact) <= 2 * MACEPS * abs(exact), x


def test_expm1_beats_naive_formula_near_zero():
    x = 1e-15
    assert expm1(x) == pytest.approx(1.0000000000000007e-15, rel=MACEPS)
    assert math.exp(x) - 1 == pytest.approx(1.110223024625157e-15)  # the doc's Z value
