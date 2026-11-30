/*---------------------------------------------------------------------------
  viya_backports.sas : SAS Viya functions rebuilt for SAS 9.4 with PROC FCMP.

  EXPERIMENT. Not shipped with SAShiny. Written from the SAS Viya
  documentation only; see ../README.md for what has been verified.

  Functions
    COMPFUZZ_MISS(v1, v2 <, fuzz <, scale>>)   Viya: Mathematical
    EXPM1(x)                                    Viya: Mathematical, new in 2023.11

  Use: include this file, then call
    r = %compfuzz_miss(.A, 1);      (a macro: note the %)
    y = expm1(1e-15);

  The same program runs on both systems:
    SAS 9.4 : compiles the FCMP functions and adds them to CMPLIB.
              %compfuzz_miss calls the FCMP function.
    SAS Viya: compiles nothing (Viya has both functions built in).
              %compfuzz_miss calls the built-in COMPFUZZ_MISS.

  Why a macro for COMPFUZZ_MISS: the built-in takes 2, 3 or 4 arguments, but
  SAS 9.4 cannot call an FCMP VARARGS function from the DATA step with
  separate values (ERROR 707-185: Expecting array for argument 1). The macro
  counts the arguments and passes the count to a fixed-argument function.
---------------------------------------------------------------------------*/

%macro bp_is_viya();
%eval(%qsubstr(&sysvlong, 1, 1) = V)
%mend bp_is_viya;

%macro bp_define_backports();
%if %bp_is_viya() %then %do;
  %put NOTE: viya_backports: SAS Viya detected, using the built-in functions.;
  %return;
%end;

proc fcmp outlib=work.viya_backports.functions;

  /* Rank of a missing value in SAS sort order:
     ._ = 0, . = 1, .A = 2, ..., .Z = 27.
     PUTN prints a special missing value as its letter (or "_"). A regular
     missing value prints as the MISSING= system option character, which is
     "." unless changed; anything that is not "_" or A-Z ranks as ".". */
  function bp_missrank(x);
    length c $ 1;
    c = putn(x, '1.');
    if c = '_' then return(0);
    if 'A' <= c <= 'Z' then return(rank(c) - 63);
    return(1);
  endsub;

  /* COMPFUZZ_MISS with an explicit argument count (2, 3 or 4), so that an
     omitted fuzz or scale is told apart from a missing one. Call it through
     the %compfuzz_miss macro. */
  function bp_compfuzz_miss(nargs, a, b, fuzz, scale);
    if missing(a) or missing(b) then do;
      /* All missing values sort below all nonmissing values. */
      if not missing(a) then return(1);
      if not missing(b) then return(-1);
      ra = bp_missrank(a);
      rb = bp_missrank(b);
      if ra < rb then return(-1);
      if ra > rb then return(1);
      return(0);
    end;
    /* Both nonmissing: the Viya documentation defines the result as COMPFUZZ's. */
    if nargs = 2 then return(compfuzz(a, b));
    if nargs = 3 then return(compfuzz(a, b, fuzz));
    return(compfuzz(a, b, fuzz, scale));
  endsub;

  /* EXPM1: exp(x) - 1, accurate near 0.
     For |x| < 0.5 this uses the method the Viya documentation cites
     (Higham, Accuracy and Stability of Numerical Algorithms, 2nd ed.):
       u = exp(x);  expm1 = x                        if u = 1
                    expm1 = (u - 1) * x / log(u)     otherwise
     The rounding errors of u - 1 and log(u) cancel. Away from 0, exp(x) - 1
     has no cancellation, and the guard keeps (u - 1) * x from overflowing. */
  function expm1(x);
    if missing(x) then return(.);
    if abs(x) >= 0.5 then return(exp(x) - 1);
    u = exp(x);
    if u = 1 then return(x);
    return((u - 1) * x / log(u));
  endsub;

run;

options append=(cmplib=(work.viya_backports));
%mend bp_define_backports;

%bp_define_backports()

/* %compfuzz_miss(v1, v2 <, fuzz <, scale>>): expands to an expression. */
%macro compfuzz_miss(v1, v2, fuzz, scale);
%local nargs;
%if %length(%superq(v1)) = 0 or %length(%superq(v2)) = 0 %then %do;
  %put ERROR: %nrstr(%%)compfuzz_miss needs at least 2 arguments.;
  .
  %return;
%end;
%if %length(%superq(scale)) and %length(%superq(fuzz)) = 0 %then %do;
  %put ERROR: %nrstr(%%)compfuzz_miss: scale needs fuzz, as in the built-in.;
  .
  %return;
%end;
%let nargs = %eval(2 + (%length(%superq(fuzz)) > 0) + (%length(%superq(scale)) > 0));
%if %bp_is_viya() %then %do;
  compfuzz_miss(&v1, &v2 %if &nargs >= 3 %then , &fuzz; %if &nargs = 4 %then , &scale;)
%end;
%else %do;
  bp_compfuzz_miss(&nargs, &v1, &v2,
    %if &nargs >= 3 %then &fuzz; %else .;,
    %if &nargs = 4 %then &scale; %else .;)
%end;
%mend compfuzz_miss;
