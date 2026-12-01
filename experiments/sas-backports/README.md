# sas-backports (experiment)

**Not shipped** with the SAShiny R package or the `sashiny` Python package. **Verified on SAS 9.4M9
(SAS ODA); not yet run on SAS Viya.**

Two SAS Viya functions that SAS 9.4 does not have, rebuilt for SAS 9.4 with PROC FCMP from the
Viya documentation alone:

| Function | Viya | What it does |
|---|---|---|
| `COMPFUZZ_MISS(v1, v2 <, fuzz <, scale>>)` | Mathematical | Fuzzy comparison like 9.4's `COMPFUZZ`, but missing values are ordered (`._ < . < .A < … < .Z`, all below any number) instead of giving a missing result |
| `EXPM1(x)` | Mathematical, new in 2023.11 | `exp(x) − 1`, accurate near 0 |

The backports are SAS code that runs on your own licensed SAS 9.4. Nothing here imitates SAS
without SAS: the goal is that the same program runs on 9.4 and on Viya and gives the same results.

## Use

```sas
%include "/path/to/viya_backports.sas";

data want;
  set have;
  cmp = %compfuzz_miss(x, y);          /* a macro: note the % */
  cmp_rel = %compfuzz_miss(x, y, 0.01);
  growth = expm1(rate);
run;
```

The same program runs unchanged on both systems. `viya_backports.sas` checks `&SYSVLONG`:

- **SAS 9.4:** compiles the FCMP functions and adds `work.viya_backports` to `CMPLIB`.
  `%compfuzz_miss` calls the FCMP function.
- **SAS Viya:** compiles nothing. `%compfuzz_miss` expands to the built-in `COMPFUZZ_MISS`, and
  `expm1` is the built-in.

`COMPFUZZ_MISS` is called through a macro because SAS 9.4 cannot call an FCMP `VARARGS` function
from the DATA step with separate values (`ERROR 707-185: Expecting array for argument 1`), and
the built-in takes 2, 3 or 4 arguments. The macro counts the arguments and passes the count to a
fixed-argument FCMP function, so an omitted `fuzz` is still told apart from a missing one.

## Files

| File | Contents |
|---|---|
| [`sas/viya_backports.sas`](sas/viya_backports.sas) | The FCMP functions and the `%compfuzz_miss` macro |
| [`sas/test_viya_backports.sas`](sas/test_viya_backports.sas) | The conformance cases (one table per function) and a pass/fail summary |
| [`python/reference.py`](python/reference.py) | A Python model of the FCMP code, step by step |
| [`python/tests/test_reference.py`](python/tests/test_reference.py) | Checks the model and the expected values without SAS |
| [`runs/`](runs) | Logs and listings of the live SAS runs |

The case tables live only in the SAS test program; the Python test reads them from there. Case
names show where the expected value comes from: no prefix means the Viya documentation,
`obs94_` means observed SAS 9.4 behaviour (see below) and `undoc_` means a guess for something
the documentation does not state.

## How it is verified

| Check | Shows | Status |
|---|---|---|
| Python tests | The algorithms and the expected values agree. Every EXPM1 expected value equals `exp(x) − 1` computed to 200 bits; the model is within 2 ulps on 2,500 random points | **passes** (61 checks) |
| Test program on **SAS 9.4** | The backports give the expected values | **passes** on SAS 9.4M9 (ODA), 2026-11-30: COMPFUZZ_MISS 36/36, macro forms 3/3, EXPM1 19/19, no ERROR or WARNING lines ([run](runs/2026-11-30-oda-9.4M9)) |
| Test program on **SAS Viya** | The expected values match the real built-in functions | **not run** (no Viya access) |

Only the Viya run can show that the backport behaves like Viya. Until then, what is proven is
that the backports behave as documented, adjusted to how SAS 9.4's own `COMPFUZZ` works.

```sh
# Python (from the repository root)
cd experiments/sas-backports/python
uv run --no-project --python 3.12 --with pytest --with mpmath pytest tests
```

```sas
/* SAS 9.4, ODA or Viya: both files, in this order */
%include "/path/to/viya_backports.sas";
%include "/path/to/test_viya_backports.sas";
```

Each function must report `NOTE: BACKPORT TEST …: all N cases passed.`

## Findings from the SAS 9.4 run

1. **`COMPFUZZ` does not match its documentation when `fuzz ≥ 1`.** The documented threshold is
   `fuzz * |scale| * CONSTANT('MACEPS')`. SAS 9.4M9 behaves as if it were
   `fuzz * |scale| * 2**-53`, half of that. For example, `compfuzz(1, 1 + MACEPS, 1.5)` returns
   `-1`, where the documented formula gives `0`, and the default `fuzz=1024` acts like 512
   ulps (`obs94_default_512_ulps` is `0`, `obs94_default_513_ulps` is `-1`). Relative fuzz
   (`fuzz < 1`) matches the documentation exactly, including a difference equal to the threshold.
   The backport calls `COMPFUZZ`, so it inherits this behaviour. The Viya documentation defines
   `COMPFUZZ_MISS` through `COMPFUZZ`, so the `obs94_` cases are expected to hold on Viya too,
   but that is unconfirmed.
2. **Special missing values pass into FCMP intact**, and `PUTN(x, '1.')` gives their letters, so
   the full missing-value order (`._`, `.`, `.A` to `.Z`) is right. The ordering assumes the
   `MISSING=` system option is `.` (the default); if it is set to a letter, regular missing
   values rank as that letter.
3. **`COMPFUZZ` can be called from FCMP.**

## Still open (needs Viya)

1. The `obs94_` cases: does Viya's `COMPFUZZ_MISS` use the same threshold as 9.4's `COMPFUZZ`?
2. The `undoc_` cases: a missing `fuzz` with nonmissing values (guessed: missing, as `COMPFUZZ`
   gives on 9.4) and two missing values with a missing `fuzz` (guessed: compared as missing
   values, ignoring `fuzz`).
3. The Viya branch of `%compfuzz_miss` and the `&SYSVLONG` check, which have not run anywhere.
4. Log messages. The built-in fails to compile with the wrong number of arguments; the macro
   writes an `ERROR:` line and returns a missing value. The built-in `EXPM1` of a missing value
   may write a note; the backport returns a missing value quietly.

## Errors found in the documentation

- Viya, `EXPM1` Example 1: the program runs `put y= E16.;` but the log shows `x=1.000000000E-15`.
- Viya, `COMPFUZZ_MISS`: two equal missing values return "`-0`". Here that is taken to be `0`
  (in SAS `-0 = 0` is true, so the test passes either way).
- SAS 9.4 (and Viya), `COMPFUZZ`: the threshold for `fuzz ≥ 1`, as above.

## Sources

- [SAS Viya Functions and CALL Routines: Reference](https://documentation.sas.com/api/collections/pgmsascdc/v_038/docsets/lefunctionsref/content/lefunctionsref.pdf?locale=en):
  `COMPFUZZ_MISS`, `EXPM1`
- [SAS 9.4 Functions and CALL Routines: Reference, Fifth Edition](https://documentation.sas.com/api/docsets/lefunctionsref/9.4/content/lefunctionsref.pdf):
  neither function is listed; `COMPFUZZ` and `LOG1PX` are
- [What's New in Programming on the SAS Viya Platform](https://documentation.sas.com/api/collections/pgmsascdc/v_038/docsets/pgmsaswn/content/pgmsaswn.pdf?locale=en)
- N. J. Higham, *Accuracy and Stability of Numerical Algorithms*, 2nd ed. (SIAM, 2002): the
  EXPM1 method cited by the Viya documentation
