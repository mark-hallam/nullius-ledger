#!/usr/bin/env python3
"""Give the audits of the earlier batches (1, 2a, 2b, 3) the structured fields of the later ones, and label them by the
one rule. Standard library only.

    python3 tools/earlier_audits.py            (rewrites site/published-claims.json in place; safe to run again)

For each earlier entry this file holds only what a person has to read out of its sources: a title, its area, the
range and the claim in a few words, and for each quoted figure the figure as its source writes it, whether it was
read in the original source or in a later one, and which stored result of the entry it is about. Every number comes
from the entry itself (never from here): the proven interval of each claim, the label (tools/audit_rule.py:
label_item, combine), and the verdict sentence (explain: lower bounds rounded down, ceilings up). No proven number is
changed. The three certified constants quote and bound no error; they get a title and an area and no label.

"same_formula_as" names the library record whose own exact definition is the audited formula itself (the same
expression with the same constants, as tools/check_site.py compares them): the record then lists this audit as an
audit of itself, and the audit's page links the record. "same_formula_variant" does the same for a stored result of
the audit that is not its headline: it names the record, says in what the variant differs from the audited formula,
and copies each stored result with its range (numbers from the entry, printed with safe rounding).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_rule as R  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "site" / "published-claims.json"

AREAS = {"spectroscopy": "Spectroscopy", "groundwater": "Groundwater", "heat-transfer": "Heat transfer",
         "fluids": "Fluids", "structures": "Structures", "field-emission": "Field emission",
         "electronics": "Electronics", "magnetism": "Magnetism", "bearings": "Bearings and gears",
         "coastal": "Coastal engineering", "astronomy": "Astronomy", "colloids": "Colloids",
         "heat-exchangers": "Heat exchangers", "gravitational-waves": "Gravitational waves",
         "biophysics": "Biophysics", "epidemiology": "Epidemiology", "constants": "Certified constants"}
DEFAULT_RELATION = None      # the usual case: an everyday formula for the quantity, audited against the library entry

O, L = "original", "later source"

EARLIER = {
    "voigt-olivero-longbothum": {
        "title": "Voigt line width (Olivero and Longbothum)", "area": "spectroscopy",
        "range_text": "every width ratio f_L/f_G",
        "claim_text": "0.02% (Wikipedia, attributing it to the 1977 paper); also quoted as under 0.01%",
        "library_formula": "voigt-line-profile",
        "judged": [
            {"claim": "an accuracy of 0.02% (Wikipedia, 'Voigt profile', which attributes the figure to the 1977 paper; "
                      "the paper itself was not read)", "quoted": "0.02%", "origin": L,
             "detail": "The figure is Wikipedia's wording, not a statement read in Olivero and Longbothum"},
            {"claim": "estimation error less than 0.01% (Wang et al. 2022)", "quoted": "0.01%", "origin": L},
            {"claim": "an accuracy of about 0.01 per cent (Pereira et al. 2023)", "quoted": "0.01%", "origin": L}]},
    "cooper-jacob": {
        "title": "Cooper-Jacob well test", "area": "groundwater", "range_text": "0 < u <= 0.1",
        "claim_text": "error less than 2% for u < 0.05 and less than 5% for u < 0.10 (Kruseman and de Ridder)",
        "headline": "table/3", "library_formula": "theis-well-drawdown",
        "same_formula_variant": {
            "record": "cooper-jacob-drawdown", "stored_as": "with_exact_euler_constant",
            "what": "the same two-term formula with Euler's constant exactly (-euler_gamma - ln u), where the audit's "
                    "headline formula has the printed 0.5772",
            "results": [{"at": f"table/{i}/with_exact_euler_constant", "range_from": f"table/{i}/u_max"} for i in range(4)]},
        "judged": [
            {"claim": "error less than 2% for u < 0.05 (Kruseman and de Ridder 1994)", "quoted": "2%", "origin": L,
             "at": "table/2", "detail": "Largest at u = 0.05, the end of the range"},
            {"claim": "error less than 5% for u < 0.10 (Kruseman and de Ridder 1994)", "quoted": "5%", "origin": L,
             "at": "table/3", "detail": "Largest at u = 0.1, the end of the range"},
            {"claim": "thresholds u < 0.01, 0.02 and 0.05 with no error stated (Lohman; Lang; USGS 95-4012; Kruseman "
                      "and de Ridder)", "quoted": None, "origin": L,
             "detail": "For u <= 0.01: {W:table/0} to {B:table/0}; u <= 0.02: {W:table/1} to {B:table/1}; u <= 0.05: "
                       "{W:table/2} to {B:table/2}; u <= 0.1: {W:table/3} to {B:table/3}"}]},
    "heisler-one-term-plane-wall": {
        "title": "One-term heat rule, plane wall", "area": "heat-transfer",
        "range_text": "Bi 0.01-100, Fo >= 0.2 (at the surface, where the error is larger than at the centre)",
        "claim_text": "\"error under 2 percent\" for Fo > 0.2 (Cengel); \"less than 0.1%\" for a slab with Fo >= 0.43 (Lienhard)",
        "headline": "positions/surface (x = L)", "library_formula": "plane-wall-transient-conduction",
        "judged": [
            {"claim": "error under 2 percent for Fo > 0.2 (Cengel), plane wall, at the centre, as a share of the "
                      "temperature ratio theta (relative error); the same sentence as in the audits of the sphere, "
                      "where it was read in the book (2nd ed., sec. 4-2, p. 218)", "quoted": "2%", "origin": O, "at": "positions/centre (x = 0)",
             "reading_of": "under 2 percent"},
            {"claim": "the same, at the surface (relative error)", "quoted": "2%", "origin": O,
             "at": "positions/surface (x = L)", "reading_of": "under 2 percent",
             "detail": "At the surface the one-term error is proven within 2% for every Fo >= 0.246 (Bi 0.01 to 100), "
                       "and proven above 2% at Fo = 0.245"},
            {"claim": "the same, read as a share of the starting temperature difference (absolute error of theta), at "
                      "the centre", "quoted": "0.02", "origin": O, "kind": "absolute", "at": "absolute_reading/centre",
             "reading_of": "under 2 percent",
             "detail": "At the surface between {W:absolute_reading/surface} and {B:absolute_reading/surface}"},
            {"claim": "Fo > 0.2 with no percentage (Incropera)", "quoted": None, "origin": O},
            {"claim": "error in Theta less than 0.1% for a slab with Fo >= 0.43 (Lienhard): the absolute error of "
                      "Theta, the measure that reproduces the book's own thresholds", "quoted": "0.001", "origin": O,
             "kind": "absolute", "at": "lienhard_check/centre/absolute_reading",
             "detail": "At the surface between {W:lienhard_check/surface/absolute_reading} and "
                       "{B:lienhard_check/surface/absolute_reading}. As extra information only: as a share of the "
                       "local Theta the error on Fo >= 0.43 is between {W:lienhard_check/centre} and "
                       "{B:lienhard_check/centre} at the centre and between {W:lienhard_check/surface} and "
                       "{B:lienhard_check/surface} at the surface; the book does not use that measure"}]},
    "colebrook-swamee-jain": {
        "title": "Swamee-Jain pipe friction", "area": "fluids", "range_text": "Re 5,000-1e8, e/D 1e-6 to 0.01",
        "claim_text": "accurate to 2% (Cimbala, lecture notes); 1% is also quoted, with no checkable source",
        "library_formula": "colebrook-friction-factor",
        "judged": [
            {"claim": "accurate to 2% compared to iterative solutions of the Colebrook equation (Cimbala, Penn State "
                      "lecture notes)", "quoted": "2%", "origin": L,
             "detail": "On e/D up to 0.05: {W:results/0.25/log10^2, e/D <= 0.05} to {B:results/0.25/log10^2, e/D <= 0.05}"},
            {"claim": "within 1% (commonly quoted; no checkable source was found for it)", "quoted": "1%", "origin": L}]},
    "colebrook-haaland": {
        "title": "Haaland pipe friction", "area": "fluids", "range_text": "Re 4,000-1e8, e/D 1e-6 to 0.05",
        "claim_text": "relative error up to 1.5% (Praks and Brkic, citing Haaland 1983)",
        "library_formula": "colebrook-friction-factor", "same_formula_as": "haaland-friction-factor",
        "judged": [
            {"claim": "relative error up to 1.5% (Praks and Brkic, arXiv:1807.04655, citing Haaland 1983 and Wood and "
                      "Haaland 1983)", "quoted": "1.5%", "origin": L},
            {"claim": "'explicit, but accurate formulas' (Haaland 1983, abstract; no figure in it)", "quoted": None,
             "origin": O}]},
    "shah-london-rectangular-duct": {
        "title": "Shah-London duct flow (fRe)", "area": "fluids", "range_text": "aspect ratio 0-1",
        "claim_text": "0.05% (the accuracy usually quoted); 0.1% for the friction factor (Davidson and Bullard)",
        "library_formula": "rectangular-duct-poiseuille-flow",
        "judged": [
            {"claim": "0.05% (the accuracy usually quoted; no checkable printed source was found for it)",
             "quoted": "0.05%", "origin": L},
            {"claim": "accurate to 0.1% for the friction factor (Davidson and Bullard 2006, seen as a search snippet)",
             "quoted": "0.1%", "origin": L}]},
    "roark-rectangle-torsion": {
        "title": "Roark rectangle torsion constant", "area": "structures", "range_text": "b/a 0-1",
        "claim_text": "error not greater than 4% (Wikipedia, citing Roark)",
        "library_formula": "saint-venant-rectangular-torsion",
        "judged": [
            {"claim": "an error of not greater than 4% (Wikipedia, 'Torsion constant', citing Roark; whether Roark "
                      "prints the 4% was not verified)", "quoted": "4%", "origin": L}]},
    "forbes-schottky-nordheim-v": {
        "title": "Forbes barrier function v(f)", "area": "field-emission", "range_text": "f 0-1",
        "claim_text": "to within 0.33% (Forbes 2006)",
        "library_formula": "fowler-nordheim-murphy-good-emission",
        "judged": [
            {"claim": "exact values of v(y) to within 0.33% in 0 <= y <= 1 (Forbes 2006, abstract)", "quoted": "0.33%",
             "origin": O},
            {"claim": "precise to better than 0.35% (Forbes, arXiv:1111.7298)", "quoted": "0.35%", "origin": L},
            {"claim": "maximum error magnitude 0.0024 (Forbes, arXiv:2107.08801): an absolute error", "quoted": "0.0024",
             "origin": L, "kind": "absolute", "at": "absolute_error"},
            {"claim": "absolute error below 0.0025 (Deane, Forbes and Shail 2007)", "quoted": "0.0025", "origin": L,
             "kind": "absolute", "at": "absolute_error"}]},
    "wheeler-single-layer-coil": {
        "title": "Wheeler single-layer coil", "area": "electronics",
        "range_text": "radius/length up to 1.5 (the widest range a figure is quoted for)",
        "claim_text": "within 1% for l > 0.8 r (Wheeler, as reported by Knight; Terman); within 1% for 2a/l < 3 (Radiotron Designer's Handbook, second-hand)",
        "headline": "ranges/r/l <= 1.5", "library_formula": "solenoid-inductance-nagaoka",
        "judged": [
            {"claim": "within 1% for l > 0.8 r (Wheeler's own claim as reported by Knight 2013; Terman, second-hand)",
             "quoted": "1%", "origin": L, "at": "ranges/r/l <= 1.25"},
            {"claim": "to 1% when the length is greater than four-fifths of the diameter (Nason 1932)", "quoted": "1%",
             "origin": L, "at": "ranges/r/l <= 0.625"},
            {"claim": "within 1% for all values of 2a/l less than 3 (Radiotron Designer's Handbook 1942, second-hand), "
                      "read with a as the radius: r/l < 1.5", "quoted": "1%", "origin": L, "at": "ranges/r/l <= 1.5",
             "detail": "Proven within 1% up to r/l = 1.449 and above 1% at r/l = 1.45"},
            {"claim": "metric form, for l > 0.4 r (Wikipedia; no accuracy stated)", "quoted": None, "origin": L,
             "detail": "Between {W:metric_form} and {B:metric_form}, largest at r/l = 2.5"}]},
    "sato-ishii-cylinder-demagnetizing-factor": {
        "title": "Sato-Ishii cylinder demagnetizing factor", "area": "magnetism", "range_text": "length/diameter < 100",
        "claim_text": "less than 4.25% for n < 100 (Sato and Ishii 1989)",
        "library_formula": "cylinder-magnetometric-demagnetizing-factor",
        "judged": [
            {"claim": "less than 4.25% for n < 100 (Sato and Ishii 1989, abstract)", "quoted": "4.25%", "origin": O,
             "detail": "Proven within 4.25% up to n = 98.3 and above it at n = 98.4"},
            {"claim": "differs from the exact value by less than 4.5% (Roghani et al., arXiv:2501.09353)",
             "quoted": "4.5%", "origin": L}]},
    "hertz-contact-brewe-hamrock": {
        "title": "Brewe-Hamrock contact deformation", "area": "bearings",
        "range_text": "Ry/Rx 1-34.869 (printed coefficients)",
        "claim_text": "point-contact deformation to within 3 percent (Brewe and Hamrock 1976)",
        "library_formula": "hertz-elliptical-contact",
        "judged": [
            {"claim": "the point-contact deformation to within 3 percent accuracy (Brewe and Hamrock 1976, abstract), "
                      "printed coefficients, Ry/Rx 1 to 34.869", "quoted": "3%", "origin": O, "at": "printed_1977/delta",
             "reading_of": "within 3 percent",
             "detail": "Largest near circular contact, where the paper itself reports -5 percent"},
            {"claim": "the same 3 percent 'if one eliminates the circular contact case' (the paper's text after Table "
                      "I), read as the table without its circular row: Ry/Rx from 2.82 to 34.869", "quoted": "3%",
             "origin": O, "at": "printed_1977_delta_from_2.82", "reading_of": "within 3 percent",
             "detail": "With the coefficients rounded to two decimals, as in the paper's table: "
                       "{W:rounded_1977_delta_from_2.82} to {B:rounded_1977_delta_from_2.82}"},
            {"claim": "the same, read as every Ry/Rx above 1 up to 34.869 (only the single circular case left out)",
             "quoted": "3%", "origin": O, "reading_of": "within 3 percent",
             "at": {"lower": "near_circular_delta_error/printed", "ceiling": "printed_1977/delta/proven_upper_bound"},
             "detail": "The lower figure is proven at Ry/Rx = 1.0015; the ceiling is the one proven for Ry/Rx 1 to "
                       "34.869. The error is continuous in Ry/Rx, so leaving out the single point Ry/Rx = 1 leaves the "
                       "cases next to it"},
            {"claim": "k = alpha^(2/pi): 'the agreement ... is indeed quite good' (Hamrock and Brewe 1983; no figure)",
             "quoted": None, "origin": O,
             "detail": "Ellipticity between {W:hamrock_brewe_1983/k} and {B:hamrock_brewe_1983/k}, Ry/Rx 1 to 100"}]},
    "water-waves-fenton-mckee": {
        "title": "Fenton-McKee wavelength", "area": "coastal", "range_text": "all depths",
        "claim_text": "an accuracy always better than 1.7% (Fenton and McKee 1990)",
        "library_formula": "water-wave-dispersion",
        "judged": [
            {"claim": "an accuracy always better than 1.7% (Fenton and McKee 1990, abstract and p. 507), on the "
                      "wavelength", "quoted": "1.7%", "origin": O},
            {"claim": "the same 1.7%, read as an error in the wavenumber k", "quoted": "1.7%", "origin": O,
             "at": "on_wavenumber_k", "reading_of": "better than 1.7%"}]},
    "water-waves-hunt": {
        "title": "Hunt wavelength formulas (fitted fifth-order form and six-coefficient form)", "area": "coastal",
        "range_text": "all depths (fitted fifth-order form, the one a figure is quoted for)",
        "headline": "results/fitted 5th order (Yamaguchi-Nonaka reprint)/on_wavelength_L",
        "claim_text": "around 0.1% for the fitted fifth-order form (Yamaguchi and Nonaka, measured); 'remarkably accurate' for the six-coefficient form (Fenton and McKee; no figure)",
        "library_formula": "water-wave-dispersion",
        "judged": [
            {"claim": "maximum error around 0.1% (Yamaguchi and Nonaka 2007, a measured figure), for the fitted "
                      "fifth-order form, on the wavelength", "quoted": "0.1%", "origin": L, "measured": True,
             "at": "results/fitted 5th order (Yamaguchi-Nonaka reprint)/on_wavelength_L",
             "detail": "On the wavenumber k: {W:results/fitted 5th order (Yamaguchi-Nonaka reprint)/on_wavenumber_k} to "
                       "{B:results/fitted 5th order (Yamaguchi-Nonaka reprint)/on_wavenumber_k}"},
            {"claim": "'a remarkably accurate approximation ... over all wave lengths' (Fenton and McKee 1990, about "
                      "the six-coefficient form; no figure)", "quoted": None, "origin": L,
             "detail": "On the wavelength between {W:results/six coefficients (Fenton-McKee reprint)/on_wavelength_L} "
                       "and {B:results/six coefficients (Fenton-McKee reprint)/on_wavelength_L}; on the wavenumber k "
                       "between {W:results/six coefficients (Fenton-McKee reprint)/on_wavenumber_k} and "
                       "{B:results/six coefficients (Fenton-McKee reprint)/on_wavenumber_k}"}]},
    "water-waves-guo": {
        "title": "Guo wavelength (m = 2.4908)", "area": "coastal", "range_text": "all depths",
        "claim_text": "maximum relative error of 0.75% for any water depth (a summary of Guo 2002; not verified in the original)",
        "library_formula": "water-wave-dispersion",
        "judged": [
            {"claim": "maximum relative error of 0.75% for any water depth (a summary of Guo 2002; not verified in the "
                      "original), with m = 2.4908, on the wavelength", "quoted": "0.75%", "origin": L,
             "at": "results/m = 2.4908/on_wavelength_L", "reading_of": "0.75%"},
            {"claim": "the same, read as an error in the wavenumber k", "quoted": "0.75%", "origin": L,
             "at": "results/m = 2.4908/on_wavenumber_k", "reading_of": "0.75%"},
            {"claim": "-0.75% to +0.75% with m = 2.4901 (Yamaguchi and Nonaka 2007, a measured figure), on the "
                      "wavelength", "quoted": "0.75%", "origin": L, "measured": True,
             "at": "results/m = 2.4901/on_wavelength_L", "reading_of": "0.75% with m = 2.4901"},
            {"claim": "the same, read as an error in the wavenumber k", "quoted": "0.75%", "origin": L, "measured": True,
             "at": "results/m = 2.4901/on_wavenumber_k", "reading_of": "0.75% with m = 2.4901"}]},
    "sersic-ciotti-bertin": {
        "title": "Ciotti-Bertin Sersic b_n (asymptotic series)", "area": "astronomy",
        "range_text": "n >= 1 (series to the n^-2 term)",
        "claim_text": "relative errors smaller than about 1e-6 for m as low as unity (Ciotti and Bertin 1999); better than 1e-4 for n > 0.36 (Graham and Driver; MacArthur et al.)",
        "judged": [
            {"claim": "relative errors smaller than about 1e-6, even for m as low as unity (Ciotti and Bertin 1999, "
                      "conclusions), series to the 1/m^2 term, m >= 1", "quoted": "1e-6", "origin": O,
             "at": "results/to n^-2, n >= 1", "detail": "Largest between the integers 1 and 2 that the paper's table samples"},
            {"claim": "a relative error of 6e-7 at m = 1 (Ciotti and Bertin 1999, section 3): a single point",
             "quoted": "6e-7", "origin": O, "at": {"interval": "table_1_check/0/error_to_n^-2"}},
            {"claim": "a relative error of 4e-9 at m = 10 (Ciotti and Bertin 1999, section 3): a single point",
             "quoted": "4e-9", "origin": O, "at": {"interval": "table_1_check/9/error_to_n^-2"}},
            {"claim": "accurate to better than 1e-4 for n > 0.36 (Graham and Driver 2005; which truncation is not "
                      "said), printed series to the n^-4 term", "quoted": "1e-4", "origin": L,
             "at": "results/printed series to n^-4, n > 0.36", "reading_of": "better than 1e-4 for n > 0.36"},
            {"claim": "the same, series to the n^-2 term", "quoted": "1e-4", "origin": L, "at": "results/to n^-2, n > 0.36",
             "reading_of": "better than 1e-4 for n > 0.36"},
            {"claim": "good to better than one part in about 1e4 for n > 0.36 (MacArthur et al. 2003), series through "
                      "the n^-4 term as printed", "quoted": "1e-4", "origin": L,
             "at": "results/printed series to n^-4, n > 0.36"}]},
    "sersic-capaccioli": {
        "title": "Capaccioli Sersic b_n (linear fit)", "area": "astronomy", "range_text": "0.5 <= n <= 10",
        "claim_text": "'an accurate fit' for 0.5 < n < 10 (no figure)",
        "judged": [
            {"claim": "an accurate fit for 0.5 < n < 10 (Graham and Driver 2005; Ciotti and Bertin 1999; no figure)",
             "quoted": None, "origin": L, "detail": "Between {W} and {B}, largest at n = 0.5"}]},
    "sersic-macarthur": {
        "title": "MacArthur Sersic b_n (fourth-order polynomial)", "area": "astronomy", "range_text": "0.1 <= n <= 0.36",
        "claim_text": "accurate to better than two parts in 10^3 (MacArthur et al. 2003)",
        "judged": [
            {"claim": "accurate to better than two parts in 10^3 (MacArthur et al. 2003, appendix A), read as a "
                      "relative error", "quoted": "0.2%", "origin": O, "reading_of": "two parts in 10^3"},
            {"claim": "the same, read as an absolute error in b", "quoted": "0.002", "origin": O, "kind": "absolute",
             "at": "absolute_reading", "reading_of": "two parts in 10^3"},
            {"claim": "accurate to one part in 10^3 (MacArthur et al. 2003, section 3), read as an absolute error in b",
             "quoted": "0.001", "origin": O, "kind": "absolute", "at": "absolute_reading",
             "reading_of": "one part in 10^3"}]},
    "henry-ohshima": {
        "title": "Ohshima's Henry function", "area": "colloids", "range_text": "all ka",
        "claim_text": "relative errors of less than 1% (as quoted in an encyclopedia chapter)",
        "library_formula": "henry-electrophoretic-mobility",
        "judged": [
            {"claim": "relative errors of less than 1% (Taylor and Francis encyclopedia chapter, seen as a search "
                      "snippet; not verified in Ohshima's paper)", "quoted": "1%", "origin": L}]},
    "lmtd-approximations": {
        "title": "Paterson, Underwood and Chen log-mean temperature difference", "area": "heat-exchangers",
        "range_text": "end-gap ratio 1-27 (Underwood)",
        "claim_text": "about 1% up to a ratio of 27 (Underwood) and within 1% at a ratio of 10 (Paterson), both as reported by Fraser et al. 2016",
        "headline": "results/Underwood/ratio up to 27", "library_formula": "log-mean-temperature-difference",
        "judged": [
            {"claim": "Underwood: accurate to about 1% even when the ratio is as large as 27 (as reported by Fraser et "
                      "al. 2016; Underwood was not read)", "quoted": "1%", "origin": L,
             "at": "results/Underwood/ratio up to 27", "detail": "Largest at the ratio 27"},
            {"claim": "Paterson: within 1% for a ratio of 10 (as reported by Fraser et al. 2016; Paterson was not read)",
             "quoted": "1%", "origin": L, "at": "results/Paterson/ratio up to 10", "detail": "Largest at the ratio 10"},
            {"claim": "Chen: no accuracy given (Fraser et al. 2016)", "quoted": None, "origin": L,
             "detail": "Ratio up to 10: {W:results/Chen/ratio up to 10} to {B:results/Chen/ratio up to 10}; up to 27: "
                       "{W:results/Chen/ratio up to 27} to {B:results/Chen/ratio up to 27}; up to 100: "
                       "{W:results/Chen/ratio up to 100} to {B:results/Chen/ratio up to 100}"}]},
    "peters-mandel": {
        "title": "Mandel merger time of an eccentric binary", "area": "gravitational-waves",
        "range_text": "eccentricity 0-0.99999", "claim_text": "accurate to within 3% (Mandel 2021)",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "accurate to within 3% over initial eccentricities from 0 to 0.99999 (Mandel 2021, abstract)",
             "quoted": "3%", "origin": O},
            {"claim": "gives the eccentric merger time with 3% errors (LEGWORK documentation)", "quoted": "3%",
             "origin": L}]},
    "peters-mandel-sevn-reprint": {
        "title": "Mandel merger time, as reprinted with e^100", "area": "gravitational-waves",
        "range_text": "eccentricity 0-0.99999",
        "claim_text": "accurate to within 3% (Iorio et al. 2022, for the formula as they print it); met with e^1000 in place of the printed e^100",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "accurate to within 3% over the entire range of initial eccentricities, for the formula as "
                      "reprinted with e^100 (Iorio et al. 2022, arXiv:2211.11774, Appendix D, Eq. D4)", "quoted": "3%",
             "origin": O,
             "correction": {"what": "e^1000 in place of the e^100 printed in the reprint, which makes the formula "
                                    "Mandel's own (Mandel 2021, Eq. 5); the change is ours to name, and the reprint is "
                                    "as read in arXiv:2211.11774, Appendix D, Eq. D4", "at": {"entry": "peters-mandel"}},
             "detail": "Whether the code of Iorio et al. uses 100 or 1000 was not checked"}]},
    "peters-high-e": {
        "title": "Peters merger time, high-eccentricity form", "area": "gravitational-waves",
        "range_text": "0.9999 <= e0 < 1", "claim_text": "relative error below approximately 2% (LEGWORK documentation)",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "the cutoff 0.9999 'to keep relative error below approximately 2%' (LEGWORK documentation)",
             "quoted": "2%", "origin": O, "detail": "Largest at e0 = 0.9999"}]},
    "peters-low-e": {
        "title": "Peters merger time, low-eccentricity form", "area": "gravitational-waves",
        "range_text": "0 <= e0 <= 0.15", "claim_text": "relative error below approximately 2% (LEGWORK documentation)",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "the cutoff 0.15 'to keep relative error below approximately 2%' (LEGWORK documentation)",
             "quoted": "2%", "origin": O,
             "detail": "Largest at e0 = 0.15. The formula is never above the exact time (a lemma)"}]},
    "peters-bare-rule": {
        "title": "Merger time of an eccentric binary, bare (1 - e^2)^(7/2) rule", "area": "gravitational-waves",
        "range_text": "0 <= e0 <= 0.8", "claim_text": "'within a few %' up to e about 0.8 (Iorio et al. 2022; no figure)",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "a good approximation of the merger time (within a few %) up to e about 0.8 (Iorio et al. 2022, "
                      "Appendix D; no figure)", "quoted": None, "origin": O,
             "detail": "Between {W} and {B}, largest at e0 = 0.8"}]},
    "peters-lu": {
        "title": "Lu merger-time fit", "area": "gravitational-waves", "range_text": "0 <= e0 < 1",
        "claim_text": "fractional error < 1% for all eccentricities (Lu)",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "fractional error < 1% for all eccentricities (Lu, note)", "quoted": "1%", "origin": O}]},
    "peters-zwick": {
        "title": "Zwick merger-time correction", "area": "gravitational-waves", "range_text": "eccentricity 0-0.9999",
        "claim_text": "errors of fractional order, about 10 per cent or less (Zwick et al. 2020)",
        "library_formula": "peters-eccentric-inspiral-time",
        "judged": [
            {"claim": "for more circular orbits, errors of fractional order (10 per cent or less) (Zwick et al. 2020, "
                      "section 3.3)", "quoted": "10%", "origin": O}]},
    "wlc-marko-siggia": {
        "title": "Marko-Siggia DNA stretching", "area": "biophysics", "range_text": "force 0-100 kT/Lp",
        "claim_text": "accurate to 17% at its worst (Flyvbjerg; Petrosyan); also quoted as about 15% (Wikipedia)",
        "library_formula": "marko-siggia-wormlike-chain-force", "same_formula_as": "marko-siggia-wormlike-chain-force",
        "library_relation": "this formula itself, audited against the exact worm-like chain model",
        "judged": [
            {"claim": "accurate to 17% when at its worst (Flyvbjerg, arXiv:cond-mat/0103417, a measured figure)",
             "quoted": "17%", "origin": L, "measured": True},
            {"claim": "less than 17% relative error (Petrosyan 2017, measured against Bouchiat's table)",
             "quoted": "17%", "origin": L, "measured": True},
            {"claim": "about 15% relative error (Wikipedia, 'Worm-like chain')", "quoted": "15%", "origin": L}]},
    "wlc-bouchiat": {
        "title": "Bouchiat DNA stretching", "area": "biophysics", "range_text": "force 0-100 kT/Lp",
        "claim_text": "accurate to 0.01% 'over the useful extension range' (Bouchiat et al. 1999, as quoted by Flyvbjerg); about 0.01% (Wikipedia, no range)",
        "judged": [
            {"claim": "about 0.01% relative error (Wikipedia, 'Worm-like chain'; no range)", "quoted": "0.01%",
             "origin": L, "reading_of": "0.01%", "detail": "Largest at low force, near an extension of 0.05"},
            {"claim": "accurate to 0.01% 'over the useful extension range' (Bouchiat et al. 1999, as quoted by "
                      "Flyvbjerg), read as forces of 10 to 100 kT/Lp", "quoted": "0.01%", "origin": L,
             "at": "upper_range_f_10_to_100", "reading_of": "0.01%",
             "detail": "The 'useful extension range' is not defined in the quotation; this reading is ours"},
            {"claim": "'a 1% error near r = 0.05' (Flyvbjerg 2001, footnote 20, a measured figure)", "quoted": "1%",
             "origin": L, "measured": True, "not_judged": True,
             "detail": "The largest error is indeed near an extension of 0.05, in force at fixed extension; not "
                       "judged, since the figure is given as a weakness of the formula and may refer to another "
                       "measure of error"}]},
    "wlc-petrosyan": {
        "title": "Petrosyan DNA stretching", "area": "biophysics", "range_text": "force 0-100 kT/Lp",
        "claim_text": "less than 0.9% relative error (Petrosyan 2017)",
        "judged": [
            {"claim": "less than 0.9% relative error (Petrosyan 2017, Figure 2; measured against Bouchiat's table, "
                      "forces 0.1 to 200)", "quoted": "0.9%", "origin": O,
             "detail": "Proven for every force up to 100 kT/Lp, most of the range the figure was measured on; above "
                       "100 the error is not proven"}]},
    "sir-mt": {
        "title": "Turkyilmazoglu epidemic peak time", "area": "epidemiology",
        "range_text": "R0 1.52-20 (the part of the plotted domain that is proven)",
        "claim_text": "more accurate than 4.3% over the plotted domain (Kroger, Turkyilmazoglu and Schlickeiser 2021)",
        "judged": [
            {"claim": "more accurate than 4.3% over the shown k-eta domain (Kroger, Turkyilmazoglu and Schlickeiser "
                      "2021)", "quoted": "4.3%", "origin": O,
             "detail": "Proven on R0 from 1.52 to 20; the rest of the plotted domain is not covered, so the claim is "
                       "judged on the proven region only"}]},
}

CONSTANTS = {
    "randles-sevcik-peak": {"title": "Randles-Sevcik peak-current constant 0.4463", "area": "constants",
                            "library_formula": "randles-sevcik-peak-current",
                            "library_relation": "the constant 0.4463 in this formula's everyday form, certified to many digits"},
    "blasius-fpp0": {"title": "Blasius wall-shear constant f''(0)", "area": "constants",
                     "library_formula": "blasius-boundary-layer-friction",
                     "library_relation": "the constant f''(0) in this formula, certified to many digits"},
    "thomas-fermi-slope": {"title": "Thomas-Fermi initial slope y'(0)", "area": "constants",
                           "library_formula": "thomas-fermi-atom-total-energy",
                           "library_relation": "the constant phi'(0) in this formula, certified to many digits"},
}


def interval(entry: dict, ref, entries: dict) -> tuple[float, float, dict]:
    """(W, B, the stored result) that a claim is judged against: the entry's own headline result, a stored result
    named by its path, a stored enclosure of a single point ({"interval": path}), a stored lower figure with a
    stored ceiling ({"lower": path, "ceiling": path}), or another entry's result ({"entry": id})."""
    if ref is None:
        return entry["witness_lower_bound"], entry["proven_upper_bound"], entry
    if isinstance(ref, dict) and "entry" in ref:
        other = entries[ref["entry"]]
        return other["witness_lower_bound"], other["proven_upper_bound"], other
    if isinstance(ref, dict) and "lower" in ref:             # a proven lower figure and a proven ceiling stored apart
        return R.lookup(entry, ref["lower"]), R.lookup(entry, ref["ceiling"]), {}
    if isinstance(ref, dict) and "interval" in ref:
        lo, hi = (abs(x) for x in R.lookup(entry, ref["interval"]))
        return min(lo, hi), max(lo, hi), {}
    o = R.lookup(entry, ref)
    return o["witness_lower_bound"], o["proven_upper_bound"], o


def structure(entry: dict, spec: dict, entries: dict) -> dict:
    """The entry with its structured fields, its labels and its verdict sentences, from its own stored numbers."""
    e = dict(entry)
    for k in ("title", "area", "range_text", "claim_text"):
        e[k] = spec[k]
    e["error_kind"] = "relative"
    e["library_formula"] = spec.get("library_formula")
    if spec.get("library_relation"):
        e["library_relation"] = spec["library_relation"]
    if spec.get("same_formula_as"):                          # the audited formula is itself this library record
        e["same_formula_as"] = spec["same_formula_as"]
    if spec.get("same_formula_variant"):                     # a stored result of the audit is for a library record's formula
        sv = spec["same_formula_variant"]
        rows = []
        for r in sv["results"]:
            got = R.lookup(entry, r["at"])                   # {"bound", "error_at_least", "witness"}: both ends proven
            if not (0 < got["error_at_least"] <= got["bound"]):
                raise SystemExit(f"{e['id']}: {r['at']} is not a two-sided result")
            rows.append({"stored_at": r["at"], "range": f"0 < u <= {R.lookup(entry, r['range_from']):g}",
                         "proven_upper_bound": got["bound"], "witness_lower_bound": got["error_at_least"],
                         "witness_point": got["witness"], "proven_upper_bound_pct": R.pct_up(got["bound"], 4),
                         "witness_lower_bound_pct": R.pct_down(got["error_at_least"], 4)})
        e["same_formula_variant"] = {"record": sv["record"], "stored_as": sv["stored_as"], "what": sv["what"],
                                     "results": rows}
    if spec.get("headline"):                                 # the result the entry is listed by, copied from where it is stored
        head = R.lookup(entry, spec["headline"])
        for k in ("witness_lower_bound", "proven_upper_bound", "witness_point"):
            e[k] = head[k]
        e["headline_result"] = spec["headline"]
    w, b = e["witness_lower_bound"], e["proven_upper_bound"]
    if not (0 < w <= b):
        raise SystemExit(f"{e['id']}: not a two-sided result")
    e["witness_lower_bound_pct"], e["proven_upper_bound_pct"] = R.pct_down(w, 4), R.pct_up(b, 4)
    items = []
    for s in spec["judged"]:
        it = {"claim": s["claim"], "quoted": s.get("quoted"), "origin": s["origin"], "status": "proven",
              "kind": s.get("kind", "relative")}
        for k in ("measured", "sets_label", "reading_of", "not_judged"):
            if k in s:
                it[k] = s[k]
        if s.get("detail"):
            it["detail"] = R.fill(e, s["detail"])
        if s.get("quoted") is not None:
            it["q"], it["unit"] = R.parse_quoted(s["quoted"])
            it["W"], it["B"], _ = interval(e, s.get("at"), entries)
            if "correction" in s:
                cw, cb, _ = interval(e, s["correction"]["at"], entries)
                it["correction"] = {"what": s["correction"]["what"], "W": cw, "B": cb, "status": "proven"}
        try:
            it["label"] = R.label_item(it)
        except R.Undecided as exc:
            raise SystemExit(f"{e['id']}: {exc}") from None
        items.append(it)
    e["judged"] = items
    e["verdicts"] = [{"claim": it["claim"] + f" [{it['origin']}]", "verdict": it["label"],
                      "why": R.explain(it, it["kind"])} for it in items]
    e["category"] = R.combine(items)
    base = e["category"].split(" (one")[0]
    lead = next((i for i, it in enumerate(items) if it.get("sets_label", True) and R.SHORT.get(it["label"]) == base), 0)
    e["verdict"] = f"{e['category']}: {e['verdicts'][lead]['why']}"
    left = R.unfilled(e)
    if left:
        raise SystemExit(f"{e['id']}: unfilled {left}")
    return e


def main() -> None:
    raw = FILE.read_text()
    data = json.loads(raw)
    if json.dumps(data, indent=1, ensure_ascii=False) + "\n" != raw:
        raise SystemExit("site/published-claims.json is not in its own format (indent 1); refusing to rewrite it")
    entries = {f["id"]: f for f in data["formulas"]}
    missing = [i for i in list(EARLIER) + list(CONSTANTS) if i not in entries]
    if missing:
        raise SystemExit(f"not in site/published-claims.json: {missing}")
    out = []
    for f in data["formulas"]:
        if f["id"] in EARLIER:
            f = structure(f, EARLIER[f["id"]], entries)
        elif f["id"] in CONSTANTS:
            f = {**f, **CONSTANTS[f["id"]]}
        out.append(f)
    data["formulas"] = out
    data["areas"] = {**AREAS, **{k: v for k, v in (data.get("areas") or {}).items() if k not in AREAS}}
    FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    for f in out:
        if f["id"] in EARLIER:
            print(f"{f['id']}: {f['category']}")


if __name__ == "__main__":
    main()
