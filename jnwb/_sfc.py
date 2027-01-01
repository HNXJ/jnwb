"""Private computational helpers for :func:`jnwb.spiking.spike_field_coupling`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ._units import require_positive_fs
from .permutation import _count_at_least_as_extreme, _p_from_count
from .statistics import fdr_correct

_VALID_SFC_SURROGATES = ("circular_shift", "trial_shuffle")
_TINY = float(np.finfo(np.float64).tiny)


def _validate_field(field: Any, func_name: str) -> Tuple[np.ndarray, bool]:
    raw = np.asarray(field)
    if raw.dtype == np.bool_ or np.iscomplexobj(raw):
        raise ValueError(
            f"{func_name}: field must be a real numeric 1-D or 2-D array; "
            f"got dtype {raw.dtype}."
        )
    if not np.issubdtype(raw.dtype, np.number):
        raise ValueError(
            f"{func_name}: field must be numeric; got dtype {raw.dtype}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: field must be 1-D (n_times,) or 2-D (n_trials, n_times); "
            f"got shape {arr.shape}."
        )
    if arr.shape[-1] < 2:
        raise ValueError(
            f"{func_name}: field must have >= 2 time samples; got {arr.shape[-1]}."
        )
    if arr.ndim == 2 and arr.shape[0] < 1:
        raise ValueError(
            f"{func_name}: field must have >= 1 trial; got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(
            f"{func_name}: field contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s)."
        )
    if arr.ndim == 1:
        return arr[None, :], True
    return arr, False


def _validate_one_spike_array(item: Any, label: str, func_name: str) -> np.ndarray:
    raw = np.asarray(item)
    if raw.dtype == np.bool_ or np.iscomplexobj(raw):
        raise ValueError(
            f"{func_name}: {label} must be real numeric, got dtype {raw.dtype}."
        )
    if not np.issubdtype(raw.dtype, np.number):
        raise ValueError(
            f"{func_name}: {label} must be numeric; got dtype {raw.dtype}."
        )
    st = np.asarray(raw, dtype=np.float64)
    if st.ndim != 1:
        raise ValueError(
            f"{func_name}: {label} must be 1-D; got shape {st.shape}."
        )
    if not np.all(np.isfinite(st)):
        raise ValueError(f"{func_name}: {label} contains non-finite values.")
    return st


def _validate_spike_list(
    spike_times: Any,
    n_trials: int,
    is_1d: bool,
    func_name: str,
) -> List[np.ndarray]:
    if is_1d:
        return [_validate_one_spike_array(spike_times, "spike_times", func_name)]

    if isinstance(spike_times, (str, bytes)) or not hasattr(spike_times, "__len__"):
        raise ValueError(
            f"{func_name}: for 2-D field (n_trials={n_trials}), spike_times must be a "
            f"sequence of {n_trials} 1-D spike-time arrays."
        )
    if len(spike_times) != n_trials:
        raise ValueError(
            f"{func_name}: len(spike_times) ({len(spike_times)}) must match "
            f"field.shape[0] ({n_trials})."
        )
    return [
        _validate_one_spike_array(item, f"spike_times[{idx}]", func_name)
        for idx, item in enumerate(spike_times)
    ]


def _validate_sfc_scalars(
    fs: float,
    t0_s: float,
    exclude_coi: bool,
    n_surrogates: int,
    surrogate_method: str,
    n_trials: int,
    is_1d: bool,
    func_name: str,
) -> Tuple[float, float, bool, int]:
    require_positive_fs(fs, func_name)
    if isinstance(t0_s, (bool, np.bool_)) or not isinstance(
        t0_s, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: t0_s must be a finite real number; got {t0_s!r}.")
    t0_val = float(t0_s)
    if not np.isfinite(t0_val):
        raise ValueError(f"{func_name}: t0_s must be finite; got {t0_s!r}.")
    if not isinstance(exclude_coi, (bool, np.bool_)):
        raise ValueError(f"{func_name}: exclude_coi must be a bool; got {exclude_coi!r}.")
    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    if surrogate_method not in _VALID_SFC_SURROGATES:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SFC_SURROGATES}; "
            f"got {surrogate_method!r}."
        )
    n_surr = int(n_surrogates)
    if surrogate_method == "trial_shuffle" and (is_1d or n_trials < 2):
        raise ValueError(
            f"{func_name}: surrogate_method='trial_shuffle' requires >= 2 trials; "
            f"got n_trials={n_trials}. Use surrogate_method='circular_shift' for 1-D or "
            "single-trial data."
        )
    return float(fs), t0_val, bool(exclude_coi), n_surr


def _normalize_field_for_tfr(field_2d: np.ndarray) -> Tuple[np.ndarray, bool]:
    """Per-trial overflow-free scaling, demeaning, and constant-trial zeroing.

    Phase is invariant to positive per-trial scaling, so normalizing each
    non-constant trial independently prevents an extreme-amplitude outlier
    trial from pushing valid trials below the unit-phasor amplitude floor and
    prevents float64 overflow on finite ``1e308`` inputs.
    """
    out = np.zeros_like(field_2d, dtype=np.float64)
    any_active = False
    for tr in range(field_2d.shape[0]):
        row = field_2d[tr]
        abs_max = float(np.max(np.abs(row)))
        if abs_max <= _TINY:
            continue
        scaled = row / abs_max
        mu = float(np.mean(scaled))
        centered = scaled - mu
        c_max = float(np.max(np.abs(centered)))
        if c_max <= _TINY:
            continue
        sd = c_max * float(np.std(centered / c_max, ddof=1))
        if float(np.ptp(scaled)) == 0.0 or sd <= 1e-12 * max(abs(mu), _TINY):
            continue
        out[tr] = centered / c_max
        any_active = True
    return out, (not any_active)


def _prepare_spike_positions(
    spike_list: List[np.ndarray],
    t0_s: float,
    fs: float,
    n_times: int,
) -> Tuple[List[Tuple[np.ndarray, np.ndarray, np.ndarray]], int, int]:
    """Map in-window spike times to fractional sample indices (i0, i1, alpha)."""
    t_end = t0_s + float(n_times - 1) / fs
    positions: List[Tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    n_total = 0
    n_outside = 0
    for st in spike_list:
        n_total += int(st.size)
        in_win = (st >= t0_s) & (st <= t_end)
        n_outside += int(np.sum(~in_win))
        st_in = st[in_win]
        if st_in.size == 0:
            empty_i = np.zeros(0, dtype=np.int64)
            empty_f = np.zeros(0, dtype=np.float64)
            positions.append((empty_i, empty_i, empty_f))
            continue
        pos = (st_in - t0_s) * fs
        # Snap positions within 1e-12 samples of exact integers so non-dyadic
        # t0_s/fs values do not spill across COI boundaries by rounding error.
        nearest = np.round(pos)
        pos = np.where(np.abs(pos - nearest) <= 1e-12, nearest, pos)
        i0 = np.clip(np.floor(pos).astype(np.int64), 0, n_times - 2)
        i1 = i0 + 1
        alpha = np.clip(pos - i0, 0.0, 1.0)
        alpha = np.where(alpha <= 1e-12, 0.0, np.where(alpha >= 1.0 - 1e-12, 1.0, alpha))
        positions.append((i0, i1, alpha))
    return positions, n_total, n_outside


def _extract_unit_phasors(
    z: np.ndarray,
    is_flat: bool,
) -> np.ndarray:
    """Convert complex TFR to unit phasors; zero/round-off amplitude becomes NaN."""
    out = np.full(z.shape, np.nan + 1j * np.nan, dtype=np.complex128)
    if is_flat:
        return out
    amp = np.abs(z)
    # Each non-constant trial was scaled to max(|centered|) == 1.0, so 1e-12
    # cleanly rejects FFT round-off without suppressing normal trials.
    valid = amp > 1e-12
    out[valid] = z[valid] / amp[valid]
    return out


def _coi_filter_positions(
    i0: np.ndarray,
    i1: np.ndarray,
    alpha: np.ndarray,
    coi_row: Optional[np.ndarray],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    if coi_row is None or i0.size == 0:
        return i0, i1, alpha, 0
    coi_ok = ((alpha == 1.0) | coi_row[i0]) & ((alpha == 0.0) | coi_row[i1])
    n_excl = int(np.sum(~coi_ok))
    return i0[coi_ok], i1[coi_ok], alpha[coi_ok], n_excl


def _slerp_unit_phasors(
    unit_row: np.ndarray,
    k0: np.ndarray,
    k1: np.ndarray,
    alpha: np.ndarray,
) -> Tuple[np.ndarray, int]:
    """Geodesic unit-circle phase interpolation (exact up to Nyquist)."""
    if k0.size == 0:
        return np.zeros(0, dtype=np.complex128), 0

    u0 = unit_row[k0]
    u1 = unit_row[k1]
    at0 = alpha == 0.0
    at1 = alpha == 1.0
    mid = ~(at0 | at1)

    out = np.full(k0.size, np.nan + 1j * np.nan, dtype=np.complex128)
    if np.any(at0):
        out[at0] = u0[at0]
    if np.any(at1):
        out[at1] = u1[at1]
    if np.any(mid):
        u0_m = u0[mid]
        u1_m = u1[mid]
        al_m = alpha[mid]
        fin_m = np.isfinite(u0_m) & np.isfinite(u1_m)
        res_m = np.full(u0_m.size, np.nan + 1j * np.nan, dtype=np.complex128)
        if np.any(fin_m):
            delta = np.angle(u1_m[fin_m] * np.conj(u0_m[fin_m]))
            # Exclude exact pi opposing-phase ambiguity where geodesic is non-unique.
            unambig = np.abs(delta) < (np.pi - 1e-12)
            vals = np.full(delta.size, np.nan + 1j * np.nan, dtype=np.complex128)
            if np.any(unambig):
                vals[unambig] = u0_m[fin_m][unambig] * np.exp(
                    1j * al_m[fin_m][unambig] * delta[unambig]
                )
            res_m[fin_m] = vals
        out[mid] = res_m

    good = np.isfinite(out)
    n_dropped = int(np.sum(~good))
    if not np.any(good):
        return np.zeros(0, dtype=np.complex128), n_dropped
    ph = out[good]
    return ph / np.abs(ph), n_dropped


def _interpolate_trial_phasors(
    unit_row: np.ndarray,
    i0: np.ndarray,
    i1: np.ndarray,
    alpha: np.ndarray,
    coi_row: Optional[np.ndarray],
) -> Tuple[np.ndarray, int, int]:
    """Interpolate unit phasors at continuous spike positions with COI masking."""
    i0, i1, alpha, n_coi_excl = _coi_filter_positions(i0, i1, alpha, coi_row)
    phasors, n_low_amp = _slerp_unit_phasors(unit_row, i0, i1, alpha)
    return phasors, n_coi_excl, n_low_amp


def _sq_mod(z: complex) -> float:
    return float(z.real * z.real + z.imag * z.imag)


def _ppc1_from_trial_sums(
    trial_sums: np.ndarray,
    counts: np.ndarray,
    n_total: int,
    z_sq: float,
) -> float:
    # Exact Python bigint denominator avoids int64 overflow and catastrophic cancellation.
    denom1_int = sum(int(c) * (n_total - int(c)) for c in counts)
    if denom1_int <= 0:
        return float("nan")
    sum_sq_mod = float(np.sum(trial_sums.real ** 2 + trial_sums.imag ** 2))
    return float(np.clip((z_sq - sum_sq_mod) / float(denom1_int), -1.0, 1.0))


def _score_frequency_from_trials(
    trial_phasors: List[np.ndarray],
    is_1d: bool,
) -> Dict[str, float]:
    """Compute exact PPC0, PPC1, PPC2, PLV, preferred phase, and Rayleigh stats."""
    from .spiking import pairwise_phase_consistency

    counts = np.array([len(p) for p in trial_phasors], dtype=np.int64)
    n_total = int(np.sum(counts))
    active_mask = counts > 0
    n_active = int(np.sum(active_mask))

    out = {
        "ppc0": float("nan"),
        "ppc1": float("nan"),
        "ppc2": float("nan"),
        "plv": float("nan"),
        "preferred_phase_rad": float("nan"),
        "rayleigh_z": float("nan"),
        "rayleigh_p": float("nan"),
        "n_spikes": float(n_total),
        "n_active_trials": float(n_active),
    }
    if n_total == 0:
        return out

    trial_sums = np.array(
        [np.sum(p) if len(p) else 0.0j for p in trial_phasors], dtype=np.complex128
    )
    Z = complex(np.sum(trial_sums))
    z_sq = _sq_mod(Z)
    r_norm = float(np.sqrt(z_sq))
    plv = r_norm / float(n_total)
    out["plv"] = float(plv)
    if r_norm > 1e-12:
        out["preferred_phase_rad"] = float(np.angle(Z))

    ray_z = z_sq / float(n_total)
    out["rayleigh_z"] = ray_z
    if n_total >= 2:
        if ray_z == 0.0:
            out["rayleigh_p"] = 1.0
        else:
            p_approx = float(
                np.exp(-ray_z) * (1.0 + (2.0 * ray_z - ray_z * ray_z) / (4.0 * n_total))
            )
            out["rayleigh_p"] = float(np.clip(p_approx, 0.0, 1.0)) + 0.0

        all_phases = np.angle(np.concatenate([p for p in trial_phasors if len(p)]))
        out["ppc0"] = float(pairwise_phase_consistency(all_phases))

    if not is_1d and n_active >= 2:
        out["ppc1"] = _ppc1_from_trial_sums(trial_sums, counts, n_total, z_sq)

        z_hat = trial_sums[active_mask] / counts[active_mask].astype(np.float64)
        Z_hat = complex(np.sum(z_hat))
        sum_sq_hat = float(np.sum(z_hat.real ** 2 + z_hat.imag ** 2))
        denom2 = float(n_active * (n_active - 1))
        out["ppc2"] = float(np.clip((_sq_mod(Z_hat) - sum_sq_hat) / denom2, -1.0, 1.0))

    return out


def _fast_ppc_metric(
    trial_phasors: List[np.ndarray],
    use_ppc1: bool,
) -> float:
    """Fast O(N) PPC1 (multi-trial) or PPC0 (1-D/single-trial) evaluator."""
    counts = np.array([len(p) for p in trial_phasors], dtype=np.int64)
    n_total = int(np.sum(counts))
    if n_total < 2:
        return float("nan")
    trial_sums = np.array(
        [np.sum(p) if len(p) else 0.0j for p in trial_phasors], dtype=np.complex128
    )
    z_sq = _sq_mod(complex(np.sum(trial_sums)))
    if not use_ppc1:
        return float((z_sq - float(n_total)) / float(n_total * (n_total - 1)))
    return _ppc1_from_trial_sums(trial_sums, counts, n_total, z_sq)


def _coi_bounds_for_freq(coi_row: Optional[np.ndarray], n_times: int) -> Tuple[int, int]:
    if coi_row is None:
        return 0, n_times
    idx = np.flatnonzero(coi_row)
    if idx.size == 0:
        return 0, 0
    return int(idx[0]), int(idx[-1]) + 1


def _surrogate_draw_stat(
    u_slice: np.ndarray,
    filt_pos: List[Tuple[np.ndarray, np.ndarray, np.ndarray]],
    span: int,
    surrogate_method: str,
    use_ppc1: bool,
    gen: np.random.Generator,
) -> float:
    n_trials = u_slice.shape[0]
    tr_phasors: List[np.ndarray] = []
    if surrogate_method == "trial_shuffle":
        perm = gen.permutation(n_trials)
        for tr in range(n_trials):
            j0, j1, al = filt_pos[tr]
            if j0.size == 0:
                tr_phasors.append(np.zeros(0, dtype=np.complex128))
                continue
            k0 = np.clip(j0, 0, span - 1)
            k1 = np.clip(j1, 0, span - 1)
            ph, _ = _slerp_unit_phasors(u_slice[perm[tr]], k0, k1, al)
            tr_phasors.append(ph)
    else:
        # Include shift 0 for exact Phipson-Smyth exchangeability over the full shift group.
        shifts = gen.integers(0, span, size=n_trials)
        for tr in range(n_trials):
            j0, j1, al = filt_pos[tr]
            if j0.size == 0:
                tr_phasors.append(np.zeros(0, dtype=np.complex128))
                continue
            sh = int(shifts[tr])
            k0 = (np.clip(j0, 0, span - 1) + sh) % span
            k1 = (np.clip(j1, 0, span - 1) + sh) % span
            ph, _ = _slerp_unit_phasors(u_slice[tr], k0, k1, al)
            tr_phasors.append(ph)
    return _fast_ppc_metric(tr_phasors, use_ppc1)


def _run_sfc_surrogates(
    unit_phasors: np.ndarray,
    positions: List[Tuple[np.ndarray, np.ndarray, np.ndarray]],
    coi_mask: Optional[np.ndarray],
    obs_stat: np.ndarray,
    use_ppc1: bool,
    surrogate_method: str,
    n_surr: int,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, List[int]]:
    """Run fast phase-domain circular-shift or trial-shuffle surrogate null."""
    n_trials, n_freqs, n_times = unit_phasors.shape
    p_vals = np.full(n_freqs, np.nan, dtype=np.float64)
    q_vals = np.full(n_freqs, np.nan, dtype=np.float64)
    s_means = np.full(n_freqs, np.nan, dtype=np.float64)
    s_stds = np.full(n_freqs, np.nan, dtype=np.float64)
    n_valid = [0] * n_freqs

    if not np.any(np.isfinite(obs_stat)):
        return p_vals, q_vals, s_means, s_stds, n_valid

    for fi in range(n_freqs):
        if not np.isfinite(obs_stat[fi]):
            continue
        coi_row = None if coi_mask is None else coi_mask[fi]
        start, end = _coi_bounds_for_freq(coi_row, n_times)
        span = end - start
        if span == 0 or (surrogate_method == "circular_shift" and span < 2):
            continue

        filt_pos: List[Tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        for tr in range(n_trials):
            i0, i1, alpha = positions[tr]
            i0_f, i1_f, al_f, _ = _coi_filter_positions(i0, i1, alpha, coi_row)
            filt_pos.append((i0_f - start, i1_f - start, al_f))

        u_slice = unit_phasors[:, fi, start:end]
        surr_vals = np.array(
            [
                _surrogate_draw_stat(u_slice, filt_pos, span, surrogate_method, use_ppc1, gen)
                for _ in range(n_surr)
            ],
            dtype=np.float64,
        )
        fin = surr_vals[np.isfinite(surr_vals)]
        n_valid[fi] = int(fin.size)
        if fin.size > 0:
            n_ge = _count_at_least_as_extreme(fin, float(obs_stat[fi]), "greater")
            p_vals[fi] = float(_p_from_count(n_ge, int(fin.size), "greater"))
            s_means[fi] = float(np.mean(fin))
            s_stds[fi] = float(np.std(fin, ddof=1)) if fin.size > 1 else float("nan")

    fin_p = np.isfinite(p_vals)
    if np.any(fin_p):
        q_vals[fin_p] = fdr_correct(p_vals[fin_p], method="bh")
    return p_vals, q_vals, s_means, s_stds, n_valid
