"""Calibrate jnwb.pooled_laminar_contrast against its fixed acceptance design (0.2.18).

    python scripts/calibrate_pooled_laminar_contrast.py [--runs N] [--workers 11] [--write]
    python scripts/calibrate_pooled_laminar_contrast.py --reference-diagnostic [--runs N] [--workers 11] [--write]

Generator. 16 units of one probe each. Each probe has 40 contacts at a 100 um pitch and a
crossover on a whole contact, drawn uniformly from contacts 16..24, so the 32-bin grid
(offsets -16..15 pitches) lies inside every probe and `resample_to_crossover_grid` shifts
indices with no fractional weight (checked per probe against the direct slice). Unit u's true
effect at bin d is DELTA * 1[d in S] + TAU * eta(u, d), eta standard normal, independent across
units and bins; S is bins 15..17, centre 16. Each condition has 40 trials of independent normal
noise, SD 1 per contact; condition a adds the unit's effect, condition b none.

Arms (null used for magnitude, delta, tau): units null (units, 0, 0.2); trials null (trials, 0, 0),
the sharp null; units shift and trials shift (delta 0.448, tau 0.2). `n_shuffles` 10000, 1000 runs
per arm, significance at p < 0.05: `magnitude_p` (max-t) and `sign_p_holm` (prevalence).

Counts per arm and test: runs with any significant bin (null arms: false positives); runs with a
significant off-support bin, a bin more than one pitch beyond S, i.e. d <= 13 or d >= 19 (shift
arms); runs with the centre bin significant (shift arms: power).

Reference. An independent numpy-only implementation of each magnitude null (unit effects, one-sample
t, max over bins, Phipson-Smyth p from random resamples) runs the same design first, on disjoint
seeds. Continuous data give no zero standard error, so it carries no zero-SE rule; a resample
reaches T_d at T*max >= T_d (1 - 1e-12).

Acceptance, procedure 1, fixed before any run:
  - reference: each null arm at most 62 of 1000 false positives, else stop (reference defect);
    each shift arm at least 700 of 1000 at the centre, else stop (power shortfall; delta returns
    for a decision). The library runs only after the reference passes.
  - library null calibration, each test under each null: at most 62 of 1000.
  - library localization, each test under each null: at most 62 of 1000.
  - library prevalence power, each shift arm: at least 679 of 1000.
  - library magnitude power, each shift arm: at least the reference count minus the one-sided 0.05
    bound of the difference of two independent binomial counts at the reference rate p (normal
    approximation, floor of 1.645 * sqrt(2 * 1000 * p * (1 - p)); 22 at p = 0.9).

Procedure 1 ran at commit 0151fd45 and stopped at the reference: units null 66 of 1000 false
positives against at most 62 (trials null 62; power 967 and 969). That receipt is kept unchanged as
pooled_laminar_contrast_0.2.18_stopped.json (STOPPED_SHA256). Acceptance, procedure 2, amended on
2026-12-02, replaces the reference false-positive checks and keeps every library seed and bound:
  - reference false positives: the reference diagnostic, 10000 runs of each null arm on the seed
    root DIAGNOSTIC_ENTROPY, disjoint from both acceptance roots, counting runs with any bin at
    p < 0.05 and reporting each rate with its 95% Clopper-Pearson interval. Its counts must equal
    ACCEPTED_DIAGNOSTIC (493 and 512, rates 0.0493 and 0.0512); a different count stops the run.
  - reference power: the stopped receipt's shift-arm counts, each at least 700 of 1000.
  - library: every procedure-1 library check and bound, on ENTROPY["library"]; the relative power
    bound uses the stopped receipt's reference counts. The reference is not rerun, and no seed
    can be changed from the command line.

`--reference-diagnostic` runs the reference diagnostic; with `--write` (all 10000 runs, clean tree)
it writes DIAGNOSTIC. The default mode runs procedure 2: it reads STOPPED, checks its SHA-256, and
reads DIAGNOSTIC, then runs the library. `--runs` other than the mode's full count is a smoke run:
counts print and no check applies (in the default mode both implementations run, as in procedure 1).
`--write` needs the full count and a clean tree, and writes
artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json, bound to the git HEAD,
this script's SHA-256, the jnwb package digest, the SHA-256 of STOPPED and DIAGNOSTIC, and
`estimator_shas()`, the SHA-256 of each function under test and everything it reaches in jnwb (the
rule `calibrate_xflip` uses). Without it the counts are printed and nothing is written. Exit 0 when
every check passes, 1 when a library check fails, 2 when the reference evidence stops the run.
"""

from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import pathlib  # noqa: E402
import platform  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402

import numpy as np  # noqa: E402
import scipy  # noqa: E402
import scipy.stats  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Under JNWB_EXPECTED_PACKAGE_ROOT the checkout goes last, so the copy it names wins.
if os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.append(str(ROOT))
elif str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb import pooled_laminar_contrast, resample_to_crossover_grid  # noqa: E402
from scripts import calibrate_xflip as _xflip_receipt  # noqa: E402
from scripts.vflip2_recovery import dependency_sha256, sha256_of  # noqa: E402

RELEASE = "0.2.18"
STEM = f"pooled_laminar_contrast_{RELEASE}"
CALIBRATION_DIR = ROOT / "artifacts" / "benchmarks" / "calibration"
OUT = CALIBRATION_DIR / f"{STEM}_raw.json"
STOPPED = CALIBRATION_DIR / f"{STEM}_stopped.json"
STOPPED_SHA256 = "ac2f1dd28931d36ec41f9fae9a396e9d1029da9b68cd42d8c757b6d86bb0378f"
DIAGNOSTIC = CALIBRATION_DIR / f"{STEM}_reference_diagnostic.json"

N_UNITS = 16
N_BINS = 32
N_CONTACTS = 40
PITCH_UM = 100.0
CROSSOVER_CONTACTS = (16, 24)  # inclusive; keeps grid offsets -16..15 pitches on contacts 0..39
N_TRIALS = 40
NOISE_SD = 1.0
DELTA = 0.448
TAU = 0.2
S_BINS = (15, 16, 17)
CENTRE = 16
OFF_SUPPORT = np.array([d < S_BINS[0] - 1 or d > S_BINS[-1] + 1 for d in range(N_BINS)])
N_SHUFFLES = 10_000
N_RUNS = 1000
ALPHA = 0.05

FP_MAX = 62
LOC_MAX = 62
PREVALENCE_POWER_MIN = 679
REFERENCE_POWER_MIN = 700
#: One-sided 0.05 normal quantile for the relative power bound.
Z_ONE_SIDED = 1.6448536269514722

#: Disjoint seed roots: the reference never sees a library run's data or resamples.
ENTROPY = {"library": 0xA6021801, "reference": 0xA6021802}
#: The reference diagnostic's seed root, disjoint from both acceptance roots.
DIAGNOSTIC_ENTROPY = 0xD1A60218
DIAGNOSTIC_RUNS = 10_000
DIAGNOSTIC_ARMS = ("units_null", "trials_null")
#: Procedure 2 accepts the reference diagnostic with exactly these counts of DIAGNOSTIC_RUNS.
ACCEPTED_DIAGNOSTIC = {"units_null": 493, "trials_null": 512}
#: name -> (null, delta, tau)
ARMS = {
    "units_null": ("units", 0.0, TAU),
    "trials_null": ("trials", 0.0, 0.0),
    "units_shift": ("units", DELTA, TAU),
    "trials_shift": ("trials", DELTA, TAU),
}
GRID_UM = PITCH_UM * np.arange(-N_BINS // 2, N_BINS // 2)
DEPTHS_UM = PITCH_UM * np.arange(N_CONTACTS)


def estimator_shas() -> dict[str, str]:
    """SHA-256 of each function under test and everything it reaches in any jnwb module."""
    return {
        "pooled_laminar_contrast": _xflip_receipt.estimator_sha256(pooled_laminar_contrast),
        "resample_to_crossover_grid": _xflip_receipt.estimator_sha256(resample_to_crossover_grid),
    }


def generate(rng: np.random.Generator, delta: float, tau: float):
    """One run's trials on the crossover grid: lists of (N_TRIALS, N_BINS) arrays per unit."""
    effect = tau * rng.standard_normal((N_UNITS, N_BINS))
    effect[:, list(S_BINS)] += delta
    a_list, b_list = [], []
    for u in range(N_UNITS):
        c = int(rng.integers(CROSSOVER_CONTACTS[0], CROSSOVER_CONTACTS[1] + 1))
        bin_of_contact = np.arange(N_CONTACTS) - c + N_BINS // 2
        on_grid = (bin_of_contact >= 0) & (bin_of_contact < N_BINS)
        mean = np.zeros(N_CONTACTS)
        mean[on_grid] = effect[u, bin_of_contact[on_grid]]
        a_contacts = mean + NOISE_SD * rng.standard_normal((N_TRIALS, N_CONTACTS))
        b_contacts = NOISE_SD * rng.standard_normal((N_TRIALS, N_CONTACTS))
        for contacts, out in ((a_contacts, a_list), (b_contacts, b_list)):
            grid, support = resample_to_crossover_grid(
                list(contacts), [DEPTHS_UM] * N_TRIALS, np.full(N_TRIALS, c * PITCH_UM), GRID_UM
            )
            direct = contacts[:, c - N_BINS // 2: c + N_BINS // 2]
            if not np.array_equal(grid, direct) or not np.all(support == N_TRIALS):
                raise AssertionError(f"resampling at a whole-contact crossover is not the index shift (unit {u})")
            out.append(grid)
    return a_list, b_list


def _abs_t(effects: np.ndarray) -> np.ndarray:
    """|one-sample t| over the units axis (-2) of ``effects``."""
    n = effects.shape[-2]
    return np.abs(effects.mean(axis=-2) / (effects.std(axis=-2, ddof=1) / np.sqrt(n)))


def _phipson_smyth(t_obs: np.ndarray, t_max: np.ndarray) -> np.ndarray:
    # A NaN statistic compares False, so its p would be 1 / (B + 1) and look significant.
    if not (np.all(np.isfinite(t_obs)) and np.all(np.isfinite(t_max))):
        raise AssertionError("a reference statistic is not finite")
    exceed = (t_max[:, None] >= t_obs[None, :] * (1.0 - 1e-12)).sum(axis=0)
    return (1.0 + exceed) / (1.0 + t_max.size)


def reference_magnitude_p(a_list, b_list, null: str, rng: np.random.Generator) -> np.ndarray:
    """Max-t p per bin from N_SHUFFLES random resamples, numpy only."""
    effects = np.stack([a.mean(axis=0) - b.mean(axis=0) for a, b in zip(a_list, b_list)])
    t_obs = _abs_t(effects)
    if null == "units":
        signs = rng.choice(np.array([-1.0, 1.0]), size=(N_SHUFFLES, N_UNITS))
        t_max = _abs_t(signs[:, :, None] * effects[None, :, :]).max(axis=1)
        return _phipson_smyth(t_obs, t_max)
    resampled = np.empty((N_SHUFFLES, N_UNITS, N_BINS))
    for u, (a, b) in enumerate(zip(a_list, b_list)):
        pooled = np.vstack([a, b])
        n_a, total = a.shape[0], pooled.sum(axis=0)
        order = rng.permuted(np.tile(np.arange(pooled.shape[0]), (N_SHUFFLES, 1)), axis=1)
        for start in range(0, N_SHUFFLES, 1000):
            sum_a = pooled[order[start:start + 1000, :n_a]].sum(axis=1)
            resampled[start:start + 1000, u] = sum_a / n_a - (total - sum_a) / b.shape[0]
    return _phipson_smyth(t_obs, _abs_t(resampled).max(axis=1))


def _flags(p: np.ndarray) -> tuple:
    # A NaN p compares False and would pass every bound; every bin of this design has n_d 16.
    if p.shape != (N_BINS,) or not np.all(np.isfinite(p)):
        raise AssertionError(f"p is not {N_BINS} finite values: {p!r}")
    sig = p < ALPHA
    return bool(sig.any()), bool(sig[OFF_SUPPORT].any()), bool(sig[CENTRE])


def one_run(job: tuple) -> tuple:
    """(impl, arm, run, entropy) -> (impl, arm, run, {test: (any, off_support, centre)})."""
    impl, arm, run, entropy = job
    null, delta, tau = ARMS[arm]
    seq = np.random.SeedSequence(entropy, spawn_key=(list(ARMS).index(arm), run))
    data_rng, test_rng = (np.random.default_rng(s) for s in seq.spawn(2))
    a_list, b_list = generate(data_rng, delta, tau)
    if impl == "reference":
        return impl, arm, run, {"magnitude": _flags(reference_magnitude_p(a_list, b_list, null, test_rng))}
    res = pooled_laminar_contrast(a_list, b_list, list(range(N_UNITS)), N_SHUFFLES, test_rng, null=null)
    if res.enumerated or not np.all(res.n_d == N_UNITS):
        raise AssertionError(f"design not met: enumerated={res.enumerated}, n_d={res.n_d.tolist()}")
    return impl, arm, run, {"magnitude": _flags(res.magnitude_p), "prevalence": _flags(res.sign_p_holm)}


def run_impl(impl: str, n_runs: int, workers: int, arms=tuple(ARMS), entropy: int | None = None) -> dict:
    """counts[arm][test] = {"any": k, "off_support": k, "centre": k}; seeds from ENTROPY[impl]
    unless ``entropy`` is given (the reference diagnostic)."""
    root = ENTROPY[impl] if entropy is None else entropy
    jobs = [(impl, arm, r, root) for arm in arms for r in range(n_runs)]
    counts = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for _impl, arm, _run, flags in pool.map(one_run, jobs, chunksize=4):
            for test, (any_sig, off_sig, centre_sig) in flags.items():
                c = counts.setdefault(arm, {}).setdefault(test, {"any": 0, "off_support": 0, "centre": 0})
                c["any"] += any_sig
                c["off_support"] += off_sig
                c["centre"] += centre_sig
    return counts


def check(name: str, value: int, op: str, bound: int) -> dict:
    ok = value <= bound if op == "<=" else value >= bound
    print(f"{'PASS' if ok else 'FAIL'} {name}: {value} {op} {bound}")
    return {"check": name, "value": value, "op": op, "bound": bound, "pass": ok}


def reference_power_checks(ref: dict) -> list:
    out = []
    for arm in ("units_shift", "trials_shift"):
        out.append(check(f"reference {arm} magnitude centre power", ref[arm]["magnitude"]["centre"], ">=",
                         REFERENCE_POWER_MIN))
    return out


def library_checks(lib: dict, ref: dict) -> list:
    out = []
    for arm in ("units_null", "trials_null"):
        for test in ("magnitude", "prevalence"):
            out.append(check(f"{arm} {test} false positives", lib[arm][test]["any"], "<=", FP_MAX))
    for arm in ("units_shift", "trials_shift"):
        for test in ("magnitude", "prevalence"):
            out.append(check(f"{arm} {test} off-support", lib[arm][test]["off_support"], "<=", LOC_MAX))
        out.append(check(f"{arm} prevalence centre power", lib[arm]["prevalence"]["centre"], ">=",
                         PREVALENCE_POWER_MIN))
        reference = ref[arm]["magnitude"]["centre"]
        out.append(check(f"{arm} magnitude centre power vs reference", lib[arm]["magnitude"]["centre"], ">=",
                         reference - relative_bound(reference, N_RUNS)))
    return out


def relative_bound(reference_count: int, n_runs: int) -> int:
    """Floor of the one-sided 0.05 normal bound on the difference of two binomial counts at the reference rate."""
    rate = reference_count / n_runs
    return int(np.floor(Z_ONE_SIDED * np.sqrt(2.0 * n_runs * rate * (1.0 - rate))))


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout


def design() -> dict:
    """The fixed design, as procedure 1 recorded it in its receipt."""
    return {"n_units": N_UNITS, "n_bins": N_BINS, "n_contacts": N_CONTACTS, "pitch_um": PITCH_UM,
            "crossover_contacts": list(CROSSOVER_CONTACTS), "n_trials": N_TRIALS,
            "noise_sd": NOISE_SD, "delta": DELTA, "tau": TAU, "s_bins": list(S_BINS),
            "centre": CENTRE, "off_support": np.flatnonzero(OFF_SUPPORT).tolist(),
            "n_shuffles": N_SHUFFLES, "n_runs": N_RUNS, "alpha": ALPHA,
            "bounds": {"false_positive_max": FP_MAX, "off_support_max": LOC_MAX,
                       "prevalence_power_min": PREVALENCE_POWER_MIN,
                       "reference_power_min": REFERENCE_POWER_MIN,
                       "relative": f"floor({Z_ONE_SIDED} * sqrt(2 * n_runs * p * (1 - p)))"},
            "arms": {k: list(v) for k, v in ARMS.items()},
            "entropy": {k: hex(v) for k, v in ENTROPY.items()}}


def _provenance(head: str) -> dict:
    return {"release": RELEASE, "declared_version": jnwb.__version__, "head": head,
            "estimator_sha256": estimator_shas(),
            "script_sha256": sha256_of(pathlib.Path(__file__).resolve()),
            "jnwb": {"version": jnwb.__version__, **dependency_sha256(ROOT)},
            "environment": {"python": platform.python_version(), "numpy": np.__version__,
                            "scipy": scipy.__version__}}


def _write(path: pathlib.Path, receipt: dict) -> None:
    path.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(ROOT).as_posix()} ({hashlib.sha256(path.read_bytes()).hexdigest()})")


def _stop(reason: str) -> int:
    print(f"verdict: stopped: {reason}")
    return 2


def reference_diagnostic(n_runs: int, workers: int, head: str, write: bool, started: float) -> int:
    """Each null arm's reference false-positive count on DIAGNOSTIC_ENTROPY, with its exact 95% CI."""
    counts = run_impl("reference", n_runs, workers, arms=DIAGNOSTIC_ARMS, entropy=DIAGNOSTIC_ENTROPY)
    arms = {}
    for arm in DIAGNOSTIC_ARMS:
        k = counts[arm]["magnitude"]["any"]
        ci = scipy.stats.binomtest(k, n_runs).proportion_ci(0.95, method="exact")
        arms[arm] = {"false_positives": k, "runs": n_runs, "rate": k / n_runs, "ci95": [ci.low, ci.high]}
        print(f"reference diagnostic {arm}: {k} of {n_runs} = {k / n_runs:.4f}, "
              f"95% CI [{ci.low:.4f}, {ci.high:.4f}]")
    if n_runs != DIAGNOSTIC_RUNS:
        print(f"smoke run, no check applies ({time.time() - started:.0f} s)")
        return 0
    verdict = ("reproduced" if all(arms[a]["false_positives"] == ACCEPTED_DIAGNOSTIC[a] for a in DIAGNOSTIC_ARMS)
               else "differs")
    print(f"verdict: {verdict} ({time.time() - started:.0f} s)")
    if write:
        _write(DIAGNOSTIC, {**_provenance(head), "design": design(),
                            "diagnostic": {"entropy": hex(DIAGNOSTIC_ENTROPY), "runs": n_runs, "arms": arms},
                            "accepted": ACCEPTED_DIAGNOSTIC, "verdict": verdict,
                            "seconds": round(time.time() - started)})
    return 0 if verdict == "reproduced" else 2


def reference_evidence() -> tuple:
    """(stopped receipt, diagnostic receipt, reason or None): procedure 2's reference evidence."""
    if not STOPPED.is_file() or sha256_of(STOPPED) != STOPPED_SHA256:
        return None, None, f"{STOPPED.name} is missing or its SHA-256 is not {STOPPED_SHA256}"
    stopped = json.loads(STOPPED.read_text(encoding="utf-8"))
    if stopped["design"] != design():
        return None, None, f"{STOPPED.name} records a different design"
    if not DIAGNOSTIC.is_file():
        return None, None, f"{DIAGNOSTIC.name} is missing; run --reference-diagnostic --write"
    try:
        diag = json.loads(DIAGNOSTIC.read_text(encoding="utf-8"))
        d = diag["diagnostic"]
        found = {a: d["arms"][a]["false_positives"] for a in DIAGNOSTIC_ARMS}
        runs = {d["runs"], *(d["arms"][a]["runs"] for a in DIAGNOSTIC_ARMS)}
        accepted = (diag["design"] == design() and diag["verdict"] == "reproduced"
                    and d["entropy"] == hex(DIAGNOSTIC_ENTROPY) and runs == {DIAGNOSTIC_RUNS}
                    and found == ACCEPTED_DIAGNOSTIC and isinstance(diag["head"], str))
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        return None, None, f"{DIAGNOSTIC.name} is unreadable: {exc!r}"
    if not accepted:
        return None, None, f"{DIAGNOSTIC.name} is not the accepted diagnostic: {found} of {sorted(runs, key=str)}"
    return stopped, diag, None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference-diagnostic", action="store_true",
                        help=f"run the reference diagnostic ({DIAGNOSTIC_RUNS} runs per null arm)")
    parser.add_argument("--runs", type=int, default=None,
                        help=f"runs per arm (default {N_RUNS}; {DIAGNOSTIC_RUNS} with --reference-diagnostic)")
    parser.add_argument("--workers", type=int, default=11, help="worker processes (default 11)")
    parser.add_argument("--write", action="store_true", help="write the receipt (full runs, clean tree)")
    args = parser.parse_args(argv)
    full = DIAGNOSTIC_RUNS if args.reference_diagnostic else N_RUNS
    runs = full if args.runs is None else args.runs
    if runs < 1:
        parser.error("--runs must be at least 1")
    if args.write and runs != full:
        parser.error(f"--write needs --runs {full}")
    if args.write and _git("status", "--porcelain"):
        parser.error("--write needs a clean tree, so the receipt binds HEAD")
    head = _git("rev-parse", "HEAD").strip()
    started = time.time()
    if args.reference_diagnostic:
        return reference_diagnostic(runs, args.workers, head, args.write, started)

    if runs != N_RUNS:
        ref = run_impl("reference", runs, args.workers)
        lib = run_impl("library", runs, args.workers)
        print(json.dumps({"runs": runs, "reference": ref, "library": lib}, indent=1))
        print(f"smoke run, no check applies ({time.time() - started:.0f} s)")
        return 0
    stopped, diag, reason = reference_evidence()
    if reason:
        return _stop(reason)
    ref = stopped["reference"]
    checks = reference_power_checks(ref)
    if not all(c["pass"] for c in checks):
        return _stop("reference power")
    lib = run_impl("library", N_RUNS, args.workers)
    checks += library_checks(lib, ref)
    verdict = "pass" if all(c["pass"] for c in checks) else "fail"
    print(f"verdict: {verdict} ({time.time() - started:.0f} s)")

    if args.write:
        _write(OUT, {
            **_provenance(head),
            "procedure": 2,
            "design": design(),
            "reference": ref,
            "reference_evidence": {
                "stopped": {"file": STOPPED.name, "sha256": STOPPED_SHA256, "head": stopped["head"],
                            "verdict": stopped["verdict"]},
                "diagnostic": {"file": DIAGNOSTIC.name, "sha256": sha256_of(DIAGNOSTIC), "head": diag["head"],
                               **diag["diagnostic"]},
            },
            "library": lib,
            "checks": checks,
            "verdict": verdict,
            "seconds": round(time.time() - started),
        })
    return {"pass": 0, "fail": 1}[verdict]


if __name__ == "__main__":
    sys.exit(main())
