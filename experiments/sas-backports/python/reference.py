"""Python reference model of the FCMP backports in ../sas/viya_backports.sas.

It mirrors the FCMP code step by step, so the algorithms and the expected
values in ../sas/test_viya_backports.sas can be checked without SAS. It is a
model of the backport, not of SAS: matching it proves nothing about Viya.
"""

from __future__ import annotations

import math
import string
import sys
from dataclasses import dataclass

MACEPS = sys.float_info.epsilon  # CONSTANT('MACEPS') = 2.220446E-16
UNIT_ROUNDOFF = MACEPS / 2  # 2**-53, what SAS 9.4 COMPFUZZ actually uses
MIN_ARGS, MAX_ARGS = 2, 4  # COMPFUZZ_MISS(v1, v2 <, fuzz <, scale>>)
EXPM1_SWITCH = 0.5  # |x| below this uses the Higham formula


@dataclass(frozen=True)
class Missing:
    """A SAS missing value: "." regular, "_" or "A"-"Z" special."""

    code: str = "."

    def __post_init__(self) -> None:
        """Reject codes that are not SAS missing values."""
        if self.code not in {".", "_", *string.ascii_uppercase}:
            raise ValueError(f"not a SAS missing value: {self.code!r}")

    @property
    def rank(self) -> int:
        """SAS sort order: ._ = 0, . = 1, .A = 2, ..., .Z = 27."""
        if self.code == "_":
            return 0
        if self.code == ".":
            return 1
        return ord(self.code) - 63


Value = float | Missing  # evaluated at runtime: needs Python 3.10+
MISSING = Missing()


def compfuzz(a: Value, b: Value, fuzz: Value = 1024.0, scale: Value | None = None) -> Value:
    """COMPFUZZ as the SAS documentation defines it, corrected to SAS 9.4 behaviour."""
    if isinstance(a, Missing) or isinstance(b, Missing) or isinstance(fuzz, Missing):
        return MISSING
    if scale is None:
        scale = max(abs(a), abs(b))
    if isinstance(scale, Missing):
        return MISSING
    if 0 <= fuzz < 1:
        threshold = fuzz * abs(scale)
    elif 1 <= fuzz < 1 / MACEPS:
        # The documentation says fuzz * |scale| * MACEPS, but SAS 9.4M9 behaves as if
        # it were MACEPS / 2 (2**-53); probed on SAS ODA on 2026-11-30.
        # fuzz * UNIT_ROUNDOFF first: fuzz * scale alone can overflow (1024 * 1E308).
        threshold = (fuzz * UNIT_ROUNDOFF) * abs(scale)
    else:
        raise ValueError(f"fuzz={fuzz} is outside the documented range")
    # Compare the difference, as the documentation states the rule
    # (ABS(v1 - v2) <= threshold): b - threshold can round back to b.
    # An overflowing difference becomes +-inf, which still has the right sign.
    diff = a - b
    if diff < -threshold:
        return -1.0
    if diff > threshold:
        return 1.0
    return 0.0


def compfuzz_miss(*args: Value) -> Value:
    """Mirror of the FCMP COMPFUZZ_MISS."""
    if not MIN_ARGS <= len(args) <= MAX_ARGS:
        return MISSING
    a, b = args[0], args[1]
    if isinstance(a, Missing) or isinstance(b, Missing):
        if not isinstance(a, Missing):
            return 1.0
        if not isinstance(b, Missing):
            return -1.0
        return float((a.rank > b.rank) - (a.rank < b.rank))
    return compfuzz(*args)


def expm1(x: Value) -> Value:
    """Mirror of the FCMP EXPM1."""
    if isinstance(x, Missing):
        return MISSING
    if abs(x) >= EXPM1_SWITCH:
        return math.exp(x) - 1
    u = math.exp(x)
    if u == 1:
        return x
    return (u - 1) * x / math.log(u)
