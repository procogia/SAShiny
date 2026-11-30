/*---------------------------------------------------------------------------
  test_viya_backports.sas : conformance cases for COMPFUZZ_MISS and EXPM1.

  Include viya_backports.sas first, on either system; both runs must report
  "all N cases passed" for each function:
    SAS 9.4   : tests the FCMP backports.
    SAS Viya  : viya_backports.sas compiles nothing, so this tests the
                expected values below against the real built-in functions.

  Expected values come from the Viya documentation. Cases whose names start
  with "undoc_" cover behaviour the documentation does not state; they are
  guesses until Viya confirms them. Cases whose names start with "obs94_"
  use the value SAS 9.4M9 COMPFUZZ returned where it differs from the
  documented formula: for fuzz >= 1 the threshold is fuzz * |scale| * 2**-53,
  half of the documented fuzz * |scale| * CONSTANT('MACEPS').

  The tables between "datalines;" and the closing ";" are also read by
  ../python/tests/test_reference.py; keep one case per line.
---------------------------------------------------------------------------*/

/*---- COMPFUZZ_MISS ------------------------------------------------------*/
data bp_cfm_cases;
  missing A B C D E F G H I J K L M N O P Q R S T U V W X Y Z _;
  length case $ 40;
  input case $ nargs v1 v2 fuzz scale expected;
  datalines;
equal                       2 1 1 . . 0
less                        2 1 2 . . -1
greater                     2 2 1 . . 1
negatives                   2 -5 -3 . . -1
zeros                       2 0 0 . . 0
within_default_fuzz         2 1 1.000000000000001 . . 0
outside_default_fuzz        2 1 1.000000000001 . . -1
tiny_vs_zero                2 0 1E-300 . . -1
no_overflow                 2 1E308 -1E308 . . 1
relative_fuzz_within        3 100 100.5 0.01 . 0
relative_fuzz_outside       3 100 102 0.01 . -1
relative_fuzz_scale         4 100 100.5 0.01 10 -1
zero_fuzz_equal             3 1 1 0 . 0
zero_fuzz_one_ulp           3 1 1.0000000000000002 0 . -1
obs94_fuzz1_one_ulp         3 1 1.0000000000000002 1 . -1
obs94_fuzz1_5_one_ulp       3 1 1.0000000000000002 1.5 . -1
obs94_fuzz2_one_ulp         3 1 1.0000000000000002 2 . 0
obs94_fuzz2_scale1_one_ulp  4 1 1.0000000000000002 2 1 0
obs94_default_512_ulps      2 1 1.0000000000001137 . . 0
obs94_default_513_ulps      2 1 1.000000000000114 . . -1
relative_fuzz_on_threshold  3 1 2 0.5 . 0
regular_vs_number           2 . 1 . . -1
number_vs_regular           2 1 . . . 1
special_vs_huge_negative    2 A -1E308 . . -1
regular_vs_regular          2 . . . . 0
special_vs_same_special     2 A A . . 0
underscore_vs_regular       2 _ . . . -1
regular_vs_special          2 . A . . -1
special_a_vs_b              2 A B . . -1
special_z_vs_a              2 Z A . . 1
underscore_vs_z             2 _ Z . . -1
z_vs_underscore             2 Z _ . . 1
missing_vs_number_fuzz      3 . 5 0.5 . -1
special_b_vs_a_fuzz_scale   4 B A 0.1 3 1
undoc_missing_fuzz          4 1 2 . . .
undoc_missing_pair_no_fuzz  3 . . . . 0
;

data bp_cfm_results;
  set bp_cfm_cases;
  select (nargs);
    when (2) got = %compfuzz_miss(v1, v2);
    when (3) got = %compfuzz_miss(v1, v2, fuzz);
    otherwise got = %compfuzz_miss(v1, v2, fuzz, scale);
  end;
  pass = (got = expected);
run;

/* The %compfuzz_miss macro itself: arguments with commas, missing literals. */
data bp_cfm_macro;
  length case $ 40;
  case = 'macro_expression_args';
  got = %compfuzz_miss(max(1, 0), min(2, 3)); expected = -1; pass = (got = expected); output;
  case = 'macro_special_literals';
  got = %compfuzz_miss(.A, ._); expected = 1; pass = (got = expected); output;
  case = 'macro_four_literals';
  got = %compfuzz_miss(100, 100.5, 0.01, 10); expected = -1; pass = (got = expected); output;
run;

/*---- EXPM1 --------------------------------------------------------------*/
/* Expected values: exp(x) - 1 computed to 200 bits, rounded to double.
   A result passes within 4 units of MACEPS, relative to the expected value. */
data bp_expm1_cases;
  length case $ 40;
  input case $ x expected;
  datalines;
doc_example                 1E-15 1.0000000000000007E-15
zero                        0 0
tiny                        1E-300 1E-300
small_negative              -1E-10 -9.999999999500001E-11
small_positive              1E-5 1.0000050000166668E-5
small_negative_2            -1E-5 -9.999950000166666E-6
tenth                       0.1 0.10517091807564763
minus_tenth                 -0.1 -0.09516258196404043
just_below_switch           0.49 0.632316219955379
just_below_switch_negative  -0.49 -0.38737360581558394
at_switch                   0.5 0.6487212707001282
one                         1 1.7182818284590453
minus_one                   -1 -0.6321205588285577
ten                         10 22025.465794806718
large_negative              -40 -1
near_overflow               700 1.0142320547350045E304
underflow                   -745 -1
small_odd                   2.5E-8 2.50000003125E-8
missing                     . .
;

data bp_expm1_results;
  set bp_expm1_cases;
  got = expm1(x);
  if missing(expected) then pass = missing(got);
  else if expected = 0 then pass = (got = 0);
  else pass = (abs(got - expected) <= 4 * constant('MACEPS') * abs(expected));
  /* Also check against the documented inverse, LOG1PX, which SAS 9.4 has. */
  if not missing(got) and got > -1 then
    roundtrip_relerr = abs(log1px(got) - x) / max(abs(x), constant('SMALL'));
run;

/*---- Summary ------------------------------------------------------------*/
%macro bp_report(ds, label);
  %local n nfail;
  %let n = 0;
  %let nfail = .;
  proc sql noprint;
    select count(*), sum(pass = 0) into :n trimmed, :nfail trimmed from &ds;
  quit;
  %if &n = 0 %then
    %put ERROR: BACKPORT TEST &label: no results, see the errors above.;
  %else %if &nfail = 0 %then
    %put NOTE: BACKPORT TEST &label: all &n cases passed.;
  %else %do;
    %put WARNING: BACKPORT TEST &label: &nfail of &n cases failed.;
    title "&label: failed cases";
    proc print data=&ds(where=(pass = 0)) noobs; run;
    title;
  %end;
%mend bp_report;

%bp_report(bp_cfm_results, COMPFUZZ_MISS)
%bp_report(bp_cfm_macro, COMPFUZZ_MISS macro)
%bp_report(bp_expm1_results, EXPM1)

title "All results";
proc print data=bp_cfm_results noobs; run;
proc print data=bp_expm1_results noobs; format x expected got best17.; run;
title;
