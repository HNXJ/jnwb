"""Time-frequency Inter-Trial Phase Coherence (ITPC) and evoked/induced power.

Computes complex Morlet wavelet time-frequency representations via
:func:`jnwb.complex_tfr` on trial-aligned signals ``(n_trials, n_times)`` or
``(n_trials, n_channels, n_times)``, returning:

- Raw inter-trial phase coherence ``ITPC = |mean_k(Z_k / |Z_k|)|``
- Trial-count-unbiased squared phase coherence
  ``ITPC^2_unbiased = (K * ITPC^2 - 1) / (K - 1)`` (Vinck et al., 2010)
- Preferred phase angle in ``(-pi, pi]`` (``NaN`` when resultant vanishes)
- Analytical Rayleigh ``Z = K * ITPC^2`` and finite-sample Zar/Berens
  p-value approximation (Berens, 2009)
- Strictly linear power decomposition ``total_power = evoked_power + induced_power``
  with cancellation-free ``induced_power = mean(|Z_k - mean(Z_k)|^2)``
  (Tallon-Baudry et al., 1996; Cohen, 2014)
- Optional surrogate null testing via ``"circular_shift"`` or
  ``"phase_randomize"`` with Phipson-Smyth pointwise p-values, BH-FDR q-values,
  and global max-statistic FWER ``p_global`` (Phipson & Smyth, 2010).
"""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _TIE_RTOL, _p_from_count
from ..statistics import fdr_correct
from ..tfr import complex_tfr
from ._bursts import (
    _rescale_power_array,
    _to_finite_float,
    _validate_freqs_hz,
    _validate_n_cycles,
)
from ._gp import _contains_bool_element

_NULL_METHODS = ("circular_shift", "phase_randomize")
_AMP_ZERO_REL = 1e-12
_AMP_ZERO_ABS = 1e-300
_PHASE_ZERO_RTOL = 1e-12


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_strict_bool(val: Any, name: str, func_name: str) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, np.bool_):
        raise ValueError(f"{func_name}: {name} must be a Python bool, not numpy.bool_.")  # noqa: TRY004
    raise ValueError(f"{func_name}: {name} must be a bool; got {type(val).__name__}.")


@dataclass
class ITPCResult(DictAccessMixin):
    """Structured result of :func:`inter_trial_phase_coherence`.

    Attributes:
        itpc: Raw inter-trial phase coherence in ``[0, 1]``, shape
            ``(n_freqs, n_times)`` (2-D input) or
            ``(n_channels, n_freqs, n_times)`` (3-D input). ``NaN`` where
            ``n_trials_effective < 2``.
        itpc_unbiased_sq: Trial-count-unbiased squared phase coherence
            ``(K_eff * itpc^2 - 1) / (K_eff - 1)`` (``NaN`` where
            ``K_eff < 2``).
        preferred_phase_rad: Circular mean phase angle in ``(-pi, pi]``
            (``NaN`` where ``K_eff < 2`` or ``itpc <= 1e-12``).
        rayleigh_z: Rayleigh statistic ``K_eff * itpc^2`` (``NaN`` where
            ``K_eff < 2``).
        rayleigh_p: Analytical finite-sample Rayleigh p-value (Zar/Berens
            approximation, clamped to ``[0, 1]``; ``NaN`` where ``K_eff < 2``).
        total_power: Mean single-trial linear wavelet power ``mean(|Z_k|^2)``
            in input units squared (``(U_in)^2``).
        evoked_power: Phase-locked linear wavelet power ``|mean(Z_k)|^2`` in
            input units squared (``(U_in)^2``).
        induced_power: Non-phase-locked linear wavelet power
            ``mean(|Z_k - mean(Z_k)|^2)`` in input units squared.
        evoked_fraction: ``evoked_power / total_power`` in ``[0, 1]`` (``NaN``
            where ``total_power == 0``).
        freqs_hz: Frequency coordinates in Hz, shape ``(n_freqs,)``.
        times_s: Relative time coordinates in seconds after edge trimming,
            shape ``(n_times,)``.
        coi_mask: True cone-of-influence validity mask after ``edge_trim_s``
            (``True`` marks non-COI samples). Retained regardless of
            ``exclude_coi``.
        n_trials_effective: Effective nonzero-amplitude trial count ``K_eff``
            at each cell.
        p_values: One-sided (``"greater"``) Phipson-Smyth surrogate p-values
            when ``n_surrogates > 0``, else ``None``.
        q_values: Benjamini-Hochberg FDR-corrected q-values across valid
            tested cells when ``n_surrogates > 0``, else ``None``.
        p_global: Global max-statistic FWER p-value across all valid
            ``(channels, freqs, times)`` cells when ``n_surrogates > 0``,
            else ``None``.
        surrogate_itpc_mean: Mean surrogate ITPC map when ``n_surrogates > 0``,
            else ``None`` (draw-averaged across active trial counts ``k_draw``
            when ``diagnostics["surrogate_stat"] == "rayleigh_z"``).
        n_trials: Input trial count ``K``.
        n_channels: Input channel count.
        n_freqs: Number of frequencies.
        n_times: Number of retained time samples.
        is_degenerate: ``True`` if no valid cell has ``K_eff >= 2``.
        seed_entropy: Integer entropy reproducing surrogates via ``rng=``.
        params: Run parameters including ``null_method`` and
            ``surrogate_seed_entropy``.
        diagnostics: Edge-trim, COI, zero-amplitude, and surrogate draw
            diagnostics.
    """

    itpc: np.ndarray
    itpc_unbiased_sq: np.ndarray
    preferred_phase_rad: np.ndarray
    rayleigh_z: np.ndarray
    rayleigh_p: np.ndarray
    total_power: np.ndarray
    evoked_power: np.ndarray
    induced_power: np.ndarray
    evoked_fraction: np.ndarray
    freqs_hz: np.ndarray
    times_s: np.ndarray
    coi_mask: np.ndarray
    n_trials_effective: np.ndarray
    p_values: np.ndarray | None
    q_values: np.ndarray | None
    p_global: float | None
    surrogate_itpc_mean: np.ndarray | None
    n_trials: int
    n_channels: int
    n_freqs: int
    n_times: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "itpc": np.asarray(self.itpc, dtype=np.float64).tolist(),
            "itpc_unbiased_sq": np.asarray(
                self.itpc_unbiased_sq, dtype=np.float64
            ).tolist(),
            "preferred_phase_rad": np.asarray(
                self.preferred_phase_rad, dtype=np.float64
            ).tolist(),
            "rayleigh_z": np.asarray(self.rayleigh_z, dtype=np.float64).tolist(),
            "rayleigh_p": np.asarray(self.rayleigh_p, dtype=np.float64).tolist(),
            "total_power": np.asarray(self.total_power, dtype=np.float64).tolist(),
            "evoked_power": np.asarray(self.evoked_power, dtype=np.float64).tolist(),
            "induced_power": np.asarray(self.induced_power, dtype=np.float64).tolist(),
            "evoked_fraction": np.asarray(
                self.evoked_fraction, dtype=np.float64
            ).tolist(),
            "freqs_hz": np.asarray(self.freqs_hz, dtype=np.float64).tolist(),
            "times_s": np.asarray(self.times_s, dtype=np.float64).tolist(),
            "coi_mask": np.asarray(self.coi_mask, dtype=bool).tolist(),
            "n_trials_effective": np.asarray(
                self.n_trials_effective, dtype=np.int64
            ).tolist(),
            "p_values": (
                None
                if self.p_values is None
                else np.asarray(self.p_values, dtype=np.float64).tolist()
            ),
            "q_values": (
                None
                if self.q_values is None
                else np.asarray(self.q_values, dtype=np.float64).tolist()
            ),
            "p_global": None if self.p_global is None else float(self.p_global),
            "surrogate_itpc_mean": (
                None
                if self.surrogate_itpc_mean is None
                else np.asarray(self.surrogate_itpc_mean, dtype=np.float64).tolist()
            ),
            "n_trials": int(self.n_trials),
            "n_channels": int(self.n_channels),
            "n_freqs": int(self.n_freqs),
            "n_times": int(self.n_times),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _validate_itpc_inputs(
    data: Any,
    fs: Any,
    freqs_hz: Any,
    n_cycles: Any,
    null_method: Any,
    n_surrogates: Any,
    edge_trim_s: Any,
    exclude_coi: Any,
    coi_sigma: Any,
    func_name: str,
) -> dict[str, Any]:
    if isinstance(data, (str, bytes, dict, set, frozenset)) or np.ma.isMaskedArray(data):
        raise ValueError(
            f"{func_name}: data must be a regular 2-D or 3-D real numeric array."
        )
    if np.ma.isMaskedArray(freqs_hz):
        raise ValueError(f"{func_name}: freqs_hz must not be a masked array.")
    if np.ma.isMaskedArray(n_cycles):
        raise ValueError(f"{func_name}: n_cycles must not be a masked array.")
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        raw = np.asarray(data)
    except ValueError as exc:
        raise ValueError(
            f"{func_name}: data must be a regular 2-D or 3-D numeric array."
        ) from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(
        raw.dtype, np.number
    ):
        raise ValueError(
            f"{func_name}: data must be real numeric; got dtype {raw.dtype}."
        )
    if raw.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: data must be 2-D (n_trials, n_times) or "
            f"3-D (n_trials, n_channels, n_times); got shape {raw.shape}."
        )
    try:
        arr = np.asarray(raw, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(
            f"{func_name}: data contains values outside float64 range."
        ) from exc
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: data contains non-finite values.")

    is_2d = raw.ndim == 2
    arr_3d = arr[:, np.newaxis, :] if is_2d else arr
    n_trials, n_ch, n_times = arr_3d.shape
    if n_trials < 2:
        raise ValueError(f"{func_name}: requires at least 2 trials; got {n_trials}.")
    if n_ch < 1:
        raise ValueError(f"{func_name}: requires at least 1 channel; got {n_ch}.")
    if n_times < 4:
        raise ValueError(
            f"{func_name}: requires at least 4 time samples; got {n_times}."
        )

    fs_val = _to_finite_float(fs, "fs", func_name)
    if fs_val <= 0.0:
        raise ValueError(f"{func_name}: fs must be > 0; got {fs!r}.")
    f_arr = _validate_freqs_hz(freqs_hz, fs_val, func_name)
    nc_arr = _validate_n_cycles(n_cycles, f_arr.size, func_name)

    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; "
            f"got {null_method!r}."
        )
    if not _is_exact_int(n_surrogates):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    if n_surr < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr}.")

    trim_s = _to_finite_float(edge_trim_s, "edge_trim_s", func_name)
    if trim_s < 0.0:
        raise ValueError(f"{func_name}: edge_trim_s must be >= 0; got {edge_trim_s!r}.")
    prod = trim_s * fs_val
    if not math.isfinite(prod) or prod >= 0.5 * float(n_times):
        raise ValueError(
            f"{func_name}: edge_trim_s={trim_s} removes too many samples from "
            f"n_times={n_times}."
        )
    trim_samples = round(prod)
    if n_times - 2 * trim_samples < 2:
        raise ValueError(
            f"{func_name}: edge_trim_s={trim_s} ({trim_samples} samples/side) leaves "
            f"fewer than 2 samples out of {n_times}."
        )

    excl_coi = _validate_strict_bool(exclude_coi, "exclude_coi", func_name)
    coi_sig: float | None = None
    if coi_sigma is not None:
        coi_sig = _to_finite_float(coi_sigma, "coi_sigma", func_name)
        if coi_sig <= 0.0:
            raise ValueError(f"{func_name}: coi_sigma must be > 0; got {coi_sigma!r}.")

    return {
        "arr_3d": arr_3d,
        "is_2d": is_2d,
        "n_trials": n_trials,
        "n_ch": n_ch,
        "n_times_raw": n_times,
        "fs": fs_val,
        "freqs": f_arr,
        "n_cycles": nc_arr,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "trim_s": trim_s,
        "trim_samples": trim_samples,
        "exclude_coi": excl_coi,
        "coi_sigma": coi_sig,
    }


def _zar_rayleigh_p(k_eff: np.ndarray, r_len: np.ndarray) -> np.ndarray:
    """Finite-sample Zar / Berens (2009) Rayleigh p-value approximation.

    Uses a cancellation-free rationalized numerator so large ``k_eff`` with
    small ``z = k_eff * r_len^2`` retains full float64 precision.
    """
    out = np.full_like(r_len, float("nan"), dtype=np.float64)
    valid = (k_eff >= 2) & np.isfinite(r_len)
    if not np.any(valid):
        return out
    k = k_eff[valid].astype(np.float64)
    r_c = np.clip(r_len[valid], 0.0, 1.0)
    z = k * np.square(r_c)
    rad = np.sqrt(1.0 + 4.0 * k + 4.0 * k * np.maximum(0.0, k - z))
    exponent = -4.0 * k * z / (rad + (1.0 + 2.0 * k))
    with np.errstate(under="ignore"):
        p = np.exp(exponent)
    out[valid] = np.clip(p, 0.0, 1.0)
    return out


def _center_and_scale_by_channel(arr_3d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-trial median centering and per-channel max-abs scaling to [-1, 1].

    Preserves exact cross-trial amplitude ratios within each channel, removes
    constant DC offsets before Morlet convolution, and avoids float64 overflow
    up to ``+-1.5e308``.
    """
    n_ch = arr_3d.shape[1]
    arr_scaled = np.zeros_like(arr_3d, dtype=np.float64)
    log_scale_sq = np.full(n_ch, -np.inf, dtype=np.float64)
    for c in range(n_ch):
        abs_max = float(np.max(np.abs(arr_3d[:, c, :])))
        if not np.isfinite(abs_max) or abs_max <= 0.0:
            continue
        unit = arr_3d[:, c, :] / abs_max
        med = np.median(unit, axis=-1, keepdims=True)
        centered = unit - med
        c_scale = float(np.max(np.abs(centered)))
        if not np.isfinite(c_scale) or c_scale <= 0.0:
            continue
        arr_scaled[:, c, :] = centered / c_scale
        log_scale_sq[c] = 2.0 * (math.log(abs_max) + math.log(c_scale))
    return arr_scaled, log_scale_sq


def _freq_shift_slices(
    valid_mask: np.ndarray,
) -> list[np.ndarray]:
    """Return per-frequency sorted time indices allowed for circular shifting."""
    n_freqs = valid_mask.shape[1]
    slices: list[np.ndarray] = []
    for f in range(n_freqs):
        # Use time indices valid on all channels at frequency f (COI is channel-uniform).
        t_ok = np.flatnonzero(np.all(valid_mask[:, f, :], axis=0))
        slices.append(t_ok)
    return slices


def _accumulate_shifted_draw(
    u: np.ndarray,
    amp_ok: np.ndarray,
    freq_idx: list[np.ndarray],
    shifts_frac: np.ndarray,
    u_sum: np.ndarray,
    k_draw: np.ndarray | None,
) -> None:
    """Shift each frequency strictly within its valid COI time indices.

    Prevents COI-contaminated zero-padded boundary samples from rotating into
    valid interior cells while sharing each trial's relative shift across
    channels.
    """
    n_trials, _n_ch, n_freqs, _n_times = u.shape
    u_sum.fill(0.0)
    if k_draw is not None:
        k_draw.fill(0)
    for f in range(n_freqs):
        idx = freq_idx[f]
        n_v = int(idx.size)
        if n_v == 0:
            continue
        if n_v == 1:
            t0 = int(idx[0])
            u_sum[:, f, t0] = np.sum(u[:, :, f, t0], axis=0)
            if k_draw is not None:
                k_draw[:, f, t0] = np.sum(amp_ok[:, :, f, t0], axis=0)
            continue
        u_f = u[:, :, f, idx]  # (n_trials, n_ch, n_v)
        ok_f = amp_ok[:, :, f, idx] if k_draw is not None else None
        is_contig = (idx[-1] - idx[0] + 1) == n_v
        if is_contig:
            lo = int(idx[0])
            hi = lo + n_v
            for k in range(n_trials):
                s = int(shifts_frac[k] * n_v)
                if s == 0:
                    u_sum[:, f, lo:hi] += u_f[k]
                    if k_draw is not None and ok_f is not None:
                        k_draw[:, f, lo:hi] += ok_f[k]
                else:
                    split = n_v - s
                    u_sum[:, f, lo + s : hi] += u_f[k, :, :split]
                    u_sum[:, f, lo : lo + s] += u_f[k, :, split:]
                    if k_draw is not None and ok_f is not None:
                        k_draw[:, f, lo + s : hi] += ok_f[k, :, :split]
                        k_draw[:, f, lo : lo + s] += ok_f[k, :, split:]
        else:
            acc = np.zeros_like(u_f[0])
            acc_k = np.zeros_like(ok_f[0], dtype=np.int64) if ok_f is not None else None
            for k in range(n_trials):
                s = int(shifts_frac[k] * n_v)
                acc += np.roll(u_f[k], s, axis=-1) if s != 0 else u_f[k]
                if acc_k is not None and ok_f is not None:
                    acc_k += np.roll(ok_f[k], s, axis=-1) if s != 0 else ok_f[k]
            u_sum[:, f, idx] = acc
            if k_draw is not None and acc_k is not None:
                k_draw[:, f, idx] = acc_k


def _compute_surrogate_stats(
    u: np.ndarray,
    amp_ok: np.ndarray,
    k_eff: np.ndarray,
    itpc_obs: np.ndarray,
    ray_z_obs: np.ndarray,
    valid_mask: np.ndarray,
    *,
    null_method: str,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, float, np.ndarray, dict[str, Any]]:
    """Compute one-sided Phipson-Smyth p_values, BH-FDR q_values, global FWER p, and null mean."""
    n_trials, n_ch, n_freqs, n_times = u.shape
    p_vals = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    q_vals = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    surr_mean = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)

    all_amp_ok = bool(np.all(amp_ok))
    has_k2 = valid_mask & (k_eff >= 2)
    use_ray_z = null_method == "circular_shift" and not all_amp_ok
    stat_name = "rayleigh_z" if use_ray_z else "itpc"
    if not np.any(has_k2):
        return (
            p_vals,
            q_vals,
            float("nan"),
            surr_mean,
            {
                "n_valid_surrogates": 0,
                "min_finite_surrogate_draws": 0,
                "surrogate_stat": stat_name,
            },
        )

    obs_stat = ray_z_obs if use_ray_z else itpc_obs
    tol = np.where(has_k2, _TIE_RTOL * np.abs(obs_stat), 0.0)
    obs_max = float(np.max(obs_stat[has_k2]))
    denom = np.where(has_k2, k_eff.astype(np.float64), 1.0)

    ge_counts = np.zeros((n_ch, n_freqs, n_times), dtype=np.int64)
    null_sum = np.zeros((n_ch, n_freqs, n_times), dtype=np.float64)
    finite_draws = np.zeros((n_ch, n_freqs, n_times), dtype=np.int64)
    null_max_list: list[float] = []

    freq_idx = _freq_shift_slices(valid_mask) if null_method == "circular_shift" else []
    u_sum = np.empty((n_ch, n_freqs, n_times), dtype=np.complex128)
    k_draw: np.ndarray | None = (
        np.empty((n_ch, n_freqs, n_times), dtype=np.int64) if use_ray_z else None
    )

    # Shared per-trial shift/phase offsets across channels preserve cross-channel
    # spatial correlation for max-statistic p_global.
    for _draw in range(n_surrogates):
        if null_method == "phase_randomize":
            angles = gen.uniform(-np.pi, np.pi, size=(n_trials,))
            phasors = np.exp(1j * angles)
            u_sum = np.tensordot(phasors, u, axes=(0, 0))
        else:
            shifts_frac = gen.random(size=(n_trials,))
            _accumulate_shifted_draw(u, amp_ok, freq_idx, shifts_frac, u_sum, k_draw)

        if use_ray_z and k_draw is not None:
            ok_s = has_k2 & (k_draw >= 2)
            if not np.any(ok_s):
                continue
            d_draw = np.where(ok_s, k_draw.astype(np.float64), 1.0)
            mag = np.abs(u_sum)
            itpc_s = np.where(ok_s, mag / d_draw, 0.0)
            stat_s = np.where(ok_s, (mag * mag) / d_draw, 0.0)
            finite_draws += ok_s.astype(np.int64)
            null_sum += itpc_s
            ge_counts += (ok_s & (stat_s >= obs_stat - tol)).astype(np.int64)
            null_max_list.append(float(np.max(stat_s[ok_s])))
        else:
            itpc_s = np.where(has_k2, np.abs(u_sum) / denom, 0.0)
            finite_draws += has_k2.astype(np.int64)
            null_sum += itpc_s
            ge_counts += (has_k2 & (itpc_s >= obs_stat - tol)).astype(np.int64)
            null_max_list.append(float(np.max(itpc_s[has_k2])))

    has_cell = has_k2 & (finite_draws > 0)
    if np.any(has_cell):
        fd = finite_draws[has_cell].astype(np.float64)
        p_vals[has_cell] = (1.0 + ge_counts[has_cell].astype(np.float64)) / (fd + 1.0)
        surr_mean[has_cell] = null_sum[has_cell] / fd
        q_vals[has_cell] = np.asarray(
            fdr_correct(p_vals[has_cell], method="bh"), dtype=np.float64
        )

    if len(null_max_list) > 0:
        null_max = np.asarray(null_max_list, dtype=np.float64)
        tol_g = _TIE_RTOL * abs(obs_max)
        ge_g = int(np.count_nonzero(null_max >= obs_max - tol_g))
        p_global = _p_from_count(ge_g, int(null_max.size), "greater")
    else:
        p_global = float("nan")

    min_fd = int(np.min(finite_draws[has_k2])) if np.any(has_k2) else 0
    return (
        p_vals,
        q_vals,
        p_global,
        surr_mean,
        {
            "n_valid_surrogates": len(null_max_list),
            "min_finite_surrogate_draws": min_fd,
            "surrogate_stat": stat_name,
        },
    )


def inter_trial_phase_coherence(
    data: Any,
    fs: float,
    freqs_hz: Any,
    *,
    n_cycles: float | np.ndarray = 6.0,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    edge_trim_s: float = 0.0,
    exclude_coi: bool = True,
    coi_sigma: float | None = None,
    signal_class: Any = _OMITTED,
) -> ITPCResult:
    """Compute time-frequency Inter-Trial Phase Coherence and evoked/induced power.

    Reuses :func:`jnwb.complex_tfr` (amplitude-normalized complex Morlet
    wavelets) across trial-aligned real signals to compute raw ITPC,
    trial-count-unbiased squared coherence ``(K * ITPC^2 - 1) / (K - 1)``
    (Vinck et al., 2010), finite-sample Zar/Berens Rayleigh p-value
    approximation (Berens, 2009), and strictly linear power decomposition
    ``total_power = evoked_power + induced_power`` (Tallon-Baudry et al.,
    1996; Cohen, 2014).

    Args:
        data: Real finite array of shape ``(n_trials, n_times)`` or
            ``(n_trials, n_channels, n_times)`` with ``n_trials >= 2`` and
            ``n_times >= 4``.
        fs: Positive sampling rate in Hz.
        freqs_hz: Strictly positive, strictly increasing 1-D array of center
            frequencies strictly below ``fs / 2``.
        n_cycles: Positive scalar or 1-D array matching ``len(freqs_hz)``
            (default ``6.0``).
        null_method: Required null hypothesis name: ``"circular_shift"``
            (per-trial circular time shift restricted strictly to each
            frequency's valid COI window, with relative shift shared across
            channels) or ``"phase_randomize"`` (per-trial uniform scalar phase
            offset shared across channels, frequencies, and times — distinct
            from Fourier FFT phase randomization in :func:`jnwb.oscillatory_bursts`
            and :func:`jnwb.bicoherence`).
        n_surrogates: Required integer ``>= 0`` specifying surrogate draws
            (``0`` skips null testing and returns ``None`` for surrogate maps).
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        edge_trim_s: Non-negative seconds trimmed from each edge after TFR
            before computing statistics and surrogates (default ``0.0``; must
            leave at least 2 samples).
        exclude_coi: Exact Python ``bool``. If ``True`` (default), exclude
            cone-of-influence edge samples from surrogate testing, BH-FDR,
            global FWER, and ``circular_shift`` windows (``result.coi_mask``
            always holds the true COI mask, and ``itpc``/``rayleigh_p`` remain
            populated outside COI).
        coi_sigma: Optional positive override passed to :func:`jnwb.complex_tfr`.
        signal_class: Signal class identifier (e.g., ``'lfp'``, ``'ieeg'``,
            ``'eeg'``, ``'meg'``, ``'generic'``); validated via
            :func:`jnwb._units._check_signal_class` (omitting emits a
            ``FutureWarning``).

    Returns:
        ITPCResult: Structured dataclass supporting attribute and mapping
        access and ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted or ``rng``
            is invalid.
        ValueError: On invalid shapes, non-finite/boolean/complex/masked data,
            invalid frequency/cycle/trim parameters, or unsupported
            ``null_method``.
        IndexError: Propagated from :func:`jnwb.complex_tfr` (unreachable with
            fixed ``time_axis=-1``).

    Notes:
        - Inputs undergo overflow-safe per-trial median centering and
          per-channel max-abs scaling prior to Morlet convolution, eliminating
          constant-DC boundary ringing while preserving cross-trial amplitude
          ratios within each channel. An extreme outlier spike inside the
          pre-trim region can still push valid interior samples below the
          ``1e-300`` amplitude floor after scaling.
        - Power decomposition is computed strictly in linear power
          (``(U_in)^2``) before any logarithmic conversion:
          ``evoked_power = |mean(Z_k)|^2``,
          ``total_power = mean(|Z_k|^2)``, and
          ``induced_power = mean(|Z_k - mean(Z_k)|^2)`` (cancellation-free,
          strictly non-negative).
        - Zero-amplitude trials are gated per ``(channel, freq)``
          (``|Z| <= 1e-12 * max |Z|`` over trials and times). Cells with
          ``K_eff < 2`` return ``NaN`` across phase-coherence, Rayleigh, and
          surrogate outputs; power fields remain finite.
        - When ``null_method="circular_shift"`` and some trials are silent
          (``k_draw`` varies across draws), the surrogate test compares the
          trial-count-standardized ``rayleigh_z = K * ITPC^2`` rather than raw
          ``itpc`` so varying ``k_draw`` does not bias ``p_values`` or
          ``p_global`` (see ``diagnostics["surrogate_stat"]``).
        - Adjacent Morlet ``(f, t)`` bins are strongly positively correlated:
          ``q_values`` applies Benjamini-Hochberg FDR (which assumes
          independence or PRDS across bins), whereas ``p_global`` provides
          finite-sample max-statistic family-wise error control regardless of
          bin correlation.

    References:
        Tallon-Baudry, C., Bertrand, O., Delpuech, C., & Pernier, J. (1996).
        Stimulus specificity of phase-locked and non-phase-locked 40 Hz visual
        responses in human. Journal of Neuroscience, 16(13), 4240-4249.
        doi:10.1523/JNEUROSCI.16-13-04240.1996

        Vinck, M., et al. (2010). The pairwise phase consistency: a bias-free
        measure of rhythmic neuronal synchronization. NeuroImage, 51(1),
        112-122. doi:10.1016/j.neuroimage.2010.01.073

        Berens, P. (2009). CircStat: a MATLAB toolbox for circular statistics.
        Journal of Statistical Software, 31(10). doi:10.18637/jss.v031.i10

        Cohen, M. X. (2014). Analyzing Neural Time Series Data: Theory and
        Practice. The MIT Press. ISBN 9780262019873.

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Statistical Applications in Genetics and Molecular Biology, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. Journal of
        the Royal Statistical Society Series B, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "inter_trial_phase_coherence"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, func_name)

    cfg = _validate_itpc_inputs(
        data,
        fs,
        freqs_hz,
        n_cycles,
        null_method,
        n_surrogates,
        edge_trim_s,
        exclude_coi,
        coi_sigma,
        func_name,
    )
    arr_3d = cfg["arr_3d"]
    n_trials, n_ch, n_freqs = cfg["n_trials"], cfg["n_ch"], cfg["freqs"].size
    trim_s_n = cfg["trim_samples"]

    # Overflow-safe per-trial median centering and per-channel max-abs scaling.
    arr_scaled, log_scale_sq = _center_and_scale_by_channel(arr_3d)

    tfr = complex_tfr(
        arr_scaled,
        fs=cfg["fs"],
        freqs_hz=cfg["freqs"],
        n_cycles=cfg["n_cycles"],
        time_axis=-1,
        normalization="amplitude",
        dtype=np.complex128,
        coi_sigma=cfg["coi_sigma"],
    )
    sl = slice(trim_s_n, cfg["n_times_raw"] - trim_s_n if trim_s_n > 0 else None)
    z = tfr.z[:, :, :, sl]  # (n_trials, n_ch, n_freqs, n_times)
    times_s = tfr.times[sl].copy()
    coi_mask = np.asarray(tfr.coi_mask[0, :, :, sl], dtype=bool).copy()
    n_times = int(times_s.size)

    amp = np.abs(z)
    # Per-(channel, freq) floor avoids cross-frequency masking by strong bands.
    z_max_per_cf = np.max(amp, axis=(0, 3))  # (n_ch, n_freqs)
    fl_cf = np.maximum(_AMP_ZERO_ABS, _AMP_ZERO_REL * z_max_per_cf)
    active_cf = z_max_per_cf > _AMP_ZERO_ABS
    amp_ok = (amp > fl_cf[np.newaxis, :, :, np.newaxis]) & active_cf[
        np.newaxis, :, :, np.newaxis
    ]

    u = np.zeros_like(z, dtype=np.complex128)
    np.divide(z, amp, out=u, where=amp_ok)
    k_eff = np.sum(amp_ok, axis=0, dtype=np.int64)  # (n_ch, n_freqs, n_times)

    mean_u = np.zeros((n_ch, n_freqs, n_times), dtype=np.complex128)
    u_sum = np.sum(u, axis=0)
    has_k2 = k_eff >= 2
    np.divide(u_sum, k_eff.astype(np.float64), out=mean_u, where=has_k2)

    itpc_3d = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    pref_phase_3d = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    itpc_unb_3d = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    ray_z_3d = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    if np.any(has_k2):
        itpc_k2 = np.clip(np.abs(mean_u[has_k2]), 0.0, 1.0)
        itpc_3d[has_k2] = itpc_k2
        phase_ok = has_k2 & (itpc_3d > _PHASE_ZERO_RTOL)
        if np.any(phase_ok):
            pref_phase_3d[phase_ok] = np.angle(mean_u[phase_ok])
        k2 = k_eff[has_k2].astype(np.float64)
        rz = k2 * np.square(itpc_k2)
        ray_z_3d[has_k2] = rz
        itpc_unb_3d[has_k2] = (rz - 1.0) / (k2 - 1.0)
    ray_p_3d = _zar_rayleigh_p(k_eff, itpc_3d)

    # Strictly linear, cancellation-free power decomposition (mean before any log).
    z_mean = np.mean(z, axis=0)
    total_s = np.mean(amp * amp, axis=0)
    evoked_s = np.square(np.abs(z_mean))
    z_diff = z - z_mean[np.newaxis, :, :, :]
    induced_s = np.mean(z_diff.real * z_diff.real + z_diff.imag * z_diff.imag, axis=0)
    evoked_frac_3d = np.full((n_ch, n_freqs, n_times), float("nan"), dtype=np.float64)
    pos_p = total_s > 0.0
    evoked_frac_3d[pos_p] = np.clip(evoked_s[pos_p] / total_s[pos_p], 0.0, 1.0)

    total_3d = np.zeros_like(total_s)
    evoked_3d = np.zeros_like(evoked_s)
    induced_3d = np.zeros_like(induced_s)
    for c in range(n_ch):
        if np.isfinite(log_scale_sq[c]):
            total_3d[c] = _rescale_power_array(total_s[c], float(log_scale_sq[c]))
            evoked_3d[c] = _rescale_power_array(evoked_s[c], float(log_scale_sq[c]))
            induced_3d[c] = _rescale_power_array(induced_s[c], float(log_scale_sq[c]))

    valid_mask = coi_mask if cfg["exclude_coi"] else np.ones_like(coi_mask, dtype=bool)
    is_deg = not bool(np.any(valid_mask & has_k2))

    surr_diag: dict[str, Any] = {
        "n_valid_surrogates": 0,
        "min_finite_surrogate_draws": 0,
        "surrogate_stat": None,
    }
    if cfg["n_surrogates"] > 0:
        p_vals_3d, q_vals_3d, p_global, surr_mean_3d, surr_diag = _compute_surrogate_stats(
            u,
            amp_ok,
            k_eff,
            itpc_3d,
            ray_z_3d,
            valid_mask,
            null_method=cfg["null_method"],
            n_surrogates=cfg["n_surrogates"],
            gen=gen,
        )
    else:
        p_vals_3d = None
        q_vals_3d = None
        p_global = None
        surr_mean_3d = None

    def _squeeze(a: np.ndarray | None) -> np.ndarray | None:
        if a is None:
            return None
        return a[0] if cfg["is_2d"] else a

    params: dict[str, Any] = {
        "null_method": str(cfg["null_method"]),
        "n_surrogates": int(cfg["n_surrogates"]),
        "n_cycles": cfg["n_cycles"].tolist(),
        "edge_trim_s": float(cfg["trim_s"]),
        "exclude_coi": bool(cfg["exclude_coi"]),
        "coi_sigma": cfg["coi_sigma"],
        "fs": float(cfg["fs"]),
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
        "input_ndim": 2 if cfg["is_2d"] else 3,
    }
    diagnostics: dict[str, Any] = {
        "edge_trim_samples_per_side": int(trim_s_n),
        "n_valid_cells": int(np.count_nonzero(valid_mask)),
        "n_coi_valid_cells": int(np.count_nonzero(coi_mask)),
        "n_total_cells": int(valid_mask.size),
        "n_zero_amplitude_cells": int(np.count_nonzero(~amp_ok)),
        "n_total_trial_cells": int(amp_ok.size),
        "device_used": str(tfr.device),
        **surr_diag,
    }

    return ITPCResult(
        itpc=_squeeze(itpc_3d),
        itpc_unbiased_sq=_squeeze(itpc_unb_3d),
        preferred_phase_rad=_squeeze(pref_phase_3d),
        rayleigh_z=_squeeze(ray_z_3d),
        rayleigh_p=_squeeze(ray_p_3d),
        total_power=_squeeze(total_3d),
        evoked_power=_squeeze(evoked_3d),
        induced_power=_squeeze(induced_3d),
        evoked_fraction=_squeeze(evoked_frac_3d),
        freqs_hz=cfg["freqs"],
        times_s=times_s,
        coi_mask=_squeeze(coi_mask),
        n_trials_effective=_squeeze(k_eff),
        p_values=_squeeze(p_vals_3d),
        q_values=_squeeze(q_vals_3d),
        p_global=p_global,
        surrogate_itpc_mean=_squeeze(surr_mean_3d),
        n_trials=int(n_trials),
        n_channels=int(n_ch),
        n_freqs=int(n_freqs),
        n_times=int(n_times),
        is_degenerate=is_deg,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
