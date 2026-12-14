"""The one labelling rule of the audits of published everyday formulas, and the sentences written from it.

The rule is published with the data (site/published-claims.json, "label_rule"). This module is the rule as code, the
same as the proof script applies it (docs/findings/published-claims/batch-4/prove_published4.py in the engine: label_for,
the per-claim labelling, combine, and the wording of a verdict sentence), written again here so that the site can
recompute every published label and sentence from the numbers an entry stores. Standard library only.

    label_for(q, W, B, unit, measured)   the label of one quoted figure against a proven interval
    label_item(item)                     the label of one judged claim of an entry (digits, exact expression, correction)
    combine(items)                       the entry's label from its judged claims
    explain(item, kind)                  the verdict sentence of one judged claim, numbers rounded outward
    num(x, kind, up)                     a proven number for a sentence: a ceiling rounded up, a lower bound rounded down
    unsafe_numbers(text, lower, upper)   numbers in a sentence that stand on the wrong side of a stored bound
"""
from __future__ import annotations

import math
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

ROUNDING_CAP = 0.10      # 'holds only to rounding' also needs the proven ceiling within 10% of the quoted figure
ORDER = ["claim holds", "holds only to rounding", "as printed (correction case)", "slightly too optimistic",
         "claim too optimistic"]
SHORT = {"claim holds": "holds", "holds only to rounding": "holds only to rounding",
         "as printed (correction case)": "as printed (correction case)",
         "slightly too optimistic": "slightly too optimistic", "claim too optimistic": "too optimistic",
         "proven error supplied": "proven error supplied"}
LABELS = ("holds", "holds only to rounding", "slightly too optimistic", "too optimistic",
          "as printed (correction case)", "proven error supplied")


class Undecided(Exception):
    """The quoted figure, or the limit of agreement, lies inside the proven interval."""


def unit_of(quoted) -> float:
    """One unit in the last quoted digit of a figure: '0.0497%' -> 1e-6, '2.5e-5' -> 1e-6, 0.05 -> 0.01."""
    if isinstance(quoted, (int, float)):
        d = Decimal(f"{float(quoted):.6g}")
        return float(Decimal(1).scaleb(d.normalize().as_tuple().exponent))
    return parse_quoted(quoted)[1]


def parse_quoted(s: str) -> tuple[float, float]:
    """(q, unit) of a quoted figure written as in its source: '0.05%', '2.5e-5', '20.5 ppm', '0.01'."""
    t = str(s).strip().lower().replace(" ", "")
    scale = Decimal(1)
    if t.endswith("%"):
        t, scale = t[:-1], Decimal("0.01")
    elif t.endswith("ppm"):
        t, scale = t[:-3], Decimal("1e-6")
    d = Decimal(t)
    return float(d * scale), float(Decimal(1).scaleb(d.as_tuple().exponent) * scale)


def agrees_at_digits(q: float, B: float, unit: float, measured: bool = False) -> bool:
    """B rounded to the digits quoted gives q (within one unit for a measured or tabulated figure)."""
    return B <= (q + (unit if measured else unit / 2)) * (1 + 1e-12)


def label_for(q: float, W: float, B: float, unit: float, measured: bool = False) -> str:
    """The label of one claim: q the quoted figure, unit one unit in its last quoted digit, [W, B] the proven interval."""
    if not (0 < W <= B):
        raise ValueError(f"not an interval: W = {W}, B = {B}")
    tol = 1 + 1e-12
    if B <= q * tol:
        return "claim holds"
    lim = q + (unit if measured else unit / 2)
    if B <= lim * tol and B <= (1 + ROUNDING_CAP) * q:
        return "holds only to rounding"
    if W <= lim and B > lim * tol:
        raise Undecided(f"the figure {q} (agreement limit {lim:.6g}) lies inside the proven interval [{W}, {B}]")
    return "slightly too optimistic" if W <= 1.10 * q else "claim too optimistic"


def label_item(it: dict) -> str:
    """The label of one judged claim of an entry, from the numbers the entry stores for it."""
    if it.get("q") is None:
        return "proven error supplied"
    if it.get("not_judged"):
        return "not judged"
    if it.get("exact_expression") and it["W"] * (1 - 1e-9) <= it["q"] <= it["B"]:
        lab = "claim holds"
    elif "digits" in it:
        n, dW, dB = it["digits"], -math.log10(it["W"]), -math.log10(it["B"])
        lab = ("claim holds" if dB >= n else "holds only to rounding" if dB >= n - 0.5 else
               "slightly too optimistic" if dW >= n - 1 else "claim too optimistic")
    else:
        lab = label_for(it["q"], it["W"], it["B"], it["unit"], it.get("measured", False))
    if "correction" in it:
        c = it["correction"]
        lab_c = label_for(it["q"], c["W"], c["B"], it["unit"], it.get("measured", False))
        if lab in ("slightly too optimistic", "claim too optimistic") and lab_c in ("claim holds", "holds only to rounding"):
            lab = "as printed (correction case)"
    return lab


def combine(items: list) -> str:
    """The entry's label from its judged claims: the least favourable among those that set it."""
    setting = [i for i in items if i.get("sets_label", True) and i.get("label") in ORDER
               and i.get("status", "proven") == "proven"]
    if not setting:
        return "proven error supplied"
    if any(i.get("origin") == "original" for i in setting):
        setting = [i for i in setting if i.get("origin") == "original"]
    worst = max(setting, key=lambda i: ORDER.index(i["label"]))["label"]
    out = SHORT[worst]
    if worst in ("slightly too optimistic", "claim too optimistic"):
        kinder = [i for i in items if i.get("label") in ("claim holds", "holds only to rounding")
                  and (i in setting or i.get("reading_of"))]
        if any(i.get("status", "proven") == "proven" for i in kinder):
            out += " (one claim or reading; another holds)"
        elif kinder:
            out += " (one reading; another holds on a computed figure, not proven)"
    return out


# ---- numbers and sentences ---------------------------------------------------------------------------------------------

def sig(x, d: int, rounding, scale=1) -> str:
    """scale * x to d significant digits, rounded down (a proven lower bound) or up (a proven ceiling), as a plain
    string. The scaling is done in decimal arithmetic, so 100 * 0.03185 is 3.185 exactly."""
    q = Decimal(repr(float(x))) * scale
    if q == 0:
        return "0"
    q = q.quantize(Decimal(1).scaleb(q.adjusted() - d + 1), rounding=rounding)
    return format(q.normalize(), "f") if -7 < q.adjusted() < 16 else format(q.normalize(), "E").replace("E", "e")


def pct_down(x, d: int = 5) -> str:
    return sig(x, d, ROUND_FLOOR, 100) + "%"


def pct_up(x, d: int = 5) -> str:
    return sig(x, d, ROUND_CEILING, 100) + "%"


def num(x, kind: str, up: bool) -> str:
    """A proven number for a sentence: a ceiling rounded up, a lower bound rounded down."""
    r = ROUND_CEILING if up else ROUND_FLOOR
    if kind == "relative" and x >= 1e-5:
        return sig(x, 5, r, 100) + "%"
    q = Decimal(repr(float(x)))
    q = q.quantize(Decimal(1).scaleb(q.adjusted() - 4), rounding=r)
    if q.adjusted() >= -3:
        return format(q.normalize(), "f")
    return f"{format(q.scaleb(-q.adjusted()).normalize(), 'f')}e{q.adjusted()}"


def plain_quoted(q: float, kind: str) -> str:
    """A quoted figure, as a percentage or in scientific form (no rounding: it is the source's figure)."""
    if kind == "relative" and q >= 1e-5:
        return f"{100 * q:.6g}%"
    return f"{q:.6g}"


def explain(it: dict, kind: str, nearest: bool = False) -> str:
    """The verdict sentence of one judged claim: what was quoted, the proven interval rounded outward, and what the
    label rests on, then the claim's own remark. `nearest` gives the excess over the quoted figure rounded to
    nearest, as the proof script of batch 4 first wrote it (used only to read that script's sentences)."""
    q, W, B, lab = it.get("q"), it.get("W"), it.get("B"), it["label"]
    detail = (it.get("detail") or "").strip()
    detail = detail[:1].upper() + detail[1:]
    if q is None:
        return detail or "No figure is quoted; the proven error is supplied"
    how = "computed (not proven) between" if it.get("status", "proven") != "proven" else "proven between"
    if "digits" in it:
        s = (f"quoted {it['digits']} digits; the error is {how} {num(W, kind, False)} and {num(B, kind, True)}, "
             f"that is between {math.floor(-math.log10(B) * 100) / 100:.2f} and "
             f"{math.ceil(-math.log10(W) * 100) / 100:.2f} correct digits")
        s += {"claim holds": ": at least the digits quoted",
              "holds only to rounding": ": fewer than quoted, but the same number when rounded to a whole digit",
              "slightly too optimistic": ": within one digit of the number quoted",
              "claim too optimistic": ": more than one digit short of the number quoted"}.get(lab, "")
        return s + ((". " + detail) if detail else "")
    quoted = it.get("quoted") or plain_quoted(q, kind)
    s = f"quoted {quoted}; {how} {num(W, kind, False)} and {num(B, kind, True)}"
    # 'at least' is a lower bound too: the excess, and the ratio to the quoted figure, are rounded down
    over = (f"at least {sig(W / q, 3, ROUND_FLOOR)} times the quoted figure" if W >= 2 * q else
            f"above the quoted figure by "
            + (f"{100 * (W / q - 1):.2g}" if nearest else sig(100 * (W / q - 1), 2, ROUND_FLOOR)) + "% of it at least")
    if lab == "claim holds":
        s += (": the exact value quoted lies inside the proven interval" if it.get("exact_expression") and B > q
              else ": the ceiling is at or below the quoted figure")
    elif lab == "holds only to rounding":
        s += (f": {over}, and equal to it at the digits quoted"
              + (" (within one unit of the last quoted digit of a measured or tabulated figure)"
                 if B > (q + it["unit"] / 2) * (1 + 1e-12) else ""))
    elif lab in ("slightly too optimistic", "claim too optimistic"):
        s += (f": {over}. Rounded to the digits quoted it gives the quoted figure, but an overshoot of more than a "
              "tenth is not called rounding" if agrees_at_digits(q, B, it["unit"], it.get("measured", False))
              else f": {over}, and not equal to it at the digits quoted")
    elif lab == "as printed (correction case)":
        c = it["correction"]
        how_c = "proven" if c["status"] == "proven" else "computed, not proven"
        s += (f" for the formula as printed: {over}. With one change ({c['what']}) the error is {how_c} between "
              f"{num(c['W'], kind, False)} and {num(c['B'], kind, True)}, which meets the quoted figure: a "
              "probable misprint or rounded coefficient in the copy read, not an over-claim")
    elif lab == "not judged":
        s = f"quoted {quoted}; the error is {how} {num(W, kind, False)} and {num(B, kind, True)}; not judged"
    return s + ((". " + detail) if detail else "")


def lookup(entry: dict, path: str):
    """The part of an entry that a path names: keys (or list positions) joined by '/'. A key may itself contain a
    slash ('r/l <= 1.5'): at each step the longest run of the path that is a key is taken."""
    parts, o, i = path.split("/"), entry, 0
    while i < len(parts):
        if isinstance(o, list):
            o, i = o[int(parts[i])], i + 1
            continue
        for j in range(len(parts), i, -1):
            key = "/".join(parts[i:j])
            if isinstance(o, dict) and key in o:
                o, i = o[key], j
                break
        else:
            raise KeyError(f"{path!r}: nothing stored at {'/'.join(parts[i:])!r}")
    return o


_PLACE = re.compile(r"\{(W|B)(?::([^{}]+))?\}")


def fill(entry: dict, text):
    """Text with {W}, {B}, {W:path} and {B:path} replaced by the proven numbers of the entry, or of the stored result
    the path names, rounded the right way: a lower bound down, a ceiling up."""
    def sub(m):
        which, path = m.group(1), m.group(2)
        o = lookup(entry, path) if path else entry
        x = o["witness_lower_bound" if which == "W" else "proven_upper_bound"]
        kind = o.get("error_kind") or ("absolute" if path and "absolute" in path.rsplit("/", 1)[-1]
                                       else entry.get("error_kind", "relative"))
        return num(x, kind, which == "B")
    return _PLACE.sub(sub, text) if isinstance(text, str) else text


def unfilled(obj) -> list[str]:
    """Every placeholder left unfilled in the strings of an entry: a sentence must never be published with one."""
    out = []
    if isinstance(obj, str):
        out += [m.group(0) for m in _PLACE.finditer(obj)]
    elif isinstance(obj, dict):
        for v in obj.values():
            out += unfilled(v)
    elif isinstance(obj, list):
        for v in obj:
            out += unfilled(v)
    return out


def fill_all(entry: dict):
    """The entry with every placeholder in every one of its strings filled from the entry's own numbers."""
    def go(obj):
        if isinstance(obj, str):
            return fill(entry, obj)
        if isinstance(obj, dict):
            return {k: go(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [go(v) for v in obj]
        return obj
    return go(entry)


# ---- every printed bound on the safe side ------------------------------------------------------------------------------

def proven_numbers(entry: dict) -> tuple[set, set]:
    """(every lower bound, every ceiling) stored anywhere in an entry."""
    lo, hi = set(), set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, float) and v > 0:
                    if k in ("witness_lower_bound", "error_at_least", "W"):
                        lo.add(v)
                    elif k in ("proven_upper_bound", "box_bound", "bound", "B"):
                        hi.add(v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(entry)
    return lo, hi


_NUMBER = re.compile(r"(?<![\w.])(\d+\.\d+|\d+)(e-?\d+)?(\s?%|\s?ppm)?", re.I)


def unsafe_numbers(text: str, lower: set, upper: set, digits: int = 4) -> list[str]:
    """Numbers printed in a sentence, to four digits or more (or `digits`), that are a stored bound rounded the wrong way: within
    one unit of their last place of a stored lower bound yet above every such bound, or of a stored ceiling yet below
    every such ceiling. A number that is safe for either a lower bound or a ceiling it prints is not reported."""
    bad = []
    for m in _NUMBER.finditer(str(text or "")):
        mant, expo, unit = m.group(1), m.group(2) or "", (m.group(3) or "").strip().lower()
        if len(mant.replace(".", "").lstrip("0")) < digits:
            continue
        scale = Decimal(10) ** int(expo[1:]) if expo else Decimal(1)
        if unit == "%":
            scale *= Decimal("0.01")
        elif unit == "ppm":
            scale *= Decimal("1e-6")
        v = Decimal(mant)
        q = Decimal(1).scaleb(v.as_tuple().exponent)                 # one unit in the last printed place
        lo = [x for x in (Decimal(repr(x)) / scale for x in lower) if abs(v - x) < q]
        hi = [x for x in (Decimal(repr(x)) / scale for x in upper) if abs(v - x) < q]
        if (lo or hi) and not (any(v <= x for x in lo) or any(v >= x for x in hi)):
            bad.append(m.group(0))
    return bad
