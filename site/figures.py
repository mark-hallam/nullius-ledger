"""How the site writes numbers, and when a page may call an error bound proven. One definition, shared by every
page builder (build.py, library.py, stoodfast.py, map_page.py), so the pages cannot drift apart.

  pct(x)                   a measured relative error as a percentage, for reading
  pct_up(x)                a PROVEN bound as a percentage, rounded UP to two significant figures
  has_proven_bound(v)      a formula entry whose most exact formula carries a proven, non-zero bound
  certificate_matches(c, fp)  a certificate (library/certified/<id>.json) proves the formula with this fingerprint
"""
from __future__ import annotations

import decimal
import math


def pct(x):
    """A measured relative error as a percentage: 0.000538 -> '0.054%'. None -> ''. A non-zero error never reads
    as '0%': below what the digits can show it reads 'under 0.0000001%'."""
    if x is None:
        return ""
    if not math.isfinite(x):
        return "no value in part of the range"
    p = 100 * x
    if p >= 100:
        return f"{p:,.0f}%"
    d = 2 if p >= 1 else 3 if p >= 0.01 else 4 if p >= 0.001 else 5 if p >= 1e-4 else 7
    s = f"{p:.{d}f}".rstrip("0").rstrip(".")
    if s == "0" and p > 0:
        return "under 0.0000001%"
    return s + "%"


def pct_up(x):
    """A PROVEN bound as a percentage, rounded UP to two significant figures: a page must never print a bound tighter
    than its certificate. 5.5e-05 -> '0.0055%', 0.1 -> '10%', 1.23 -> '130%'."""
    if x is None or not math.isfinite(x):
        return ""
    p = decimal.Decimal(repr(x)) * 100           # exact: 100 * x in floating point can add a stray last digit
    if p == 0:
        return "0%"
    q = decimal.Decimal(1).scaleb(p.adjusted() - 1)
    s = f"{(p / q).to_integral_value(rounding=decimal.ROUND_CEILING) * q:f}"
    if "." in s:                                 # only zeros after a decimal point are padding; 130 stays 130
        s = s.rstrip("0").rstrip(".")
    return s + "%"


def has_proven_bound(v: dict) -> bool:
    """A formula entry (formulas/<id>.json) whose most exact formula has a proven, non-zero error bound: the one rule
    for every page, filter, count and JSON summary that says 'proven'."""
    best, pb = v.get("most_exact_formula") or {}, v.get("proven_error_bound") or {}
    return (best.get("largest_error") is not None and pb.get("proven") is True
            and isinstance(pb.get("bound"), (int, float)) and pb["bound"] > 0)


def certificate_matches(cert: dict, fingerprint) -> bool:
    """A certificate proves the formula it names by fingerprint (the formula, however it is written), never by id:
    ids are chosen by contributors, can repeat, and stay the same when a formula is rewritten."""
    fp = (cert.get("formula") or {}).get("fingerprint")
    return isinstance(fp, str) and bool(fp) and fp == fingerprint
