"""Kuramoto order parameter, synchrony, metastability, and chimera index.

Quantifies instantaneous phase alignment across oscillators or channels using
the complex Kuramoto order parameter (Kuramoto, 1984), temporal metastability
of the global order parameter (Cabral et al., 2011), and community-structured
metastability and chimera indices (Shanahan, 2010), with Phipson-Smyth
surrogate inference (Theiler et al., 1992; Phipson & Smyth, 2010).

References:
    Kuramoto, Y. (1984). *Chemical Oscillations, Waves, and Turbulence*
    (Springer Series in Synergetics, Vol. 19). Springer-Verlag, Berlin.
    doi:10.1007/978-3-642-69689-3

    Shanahan, M. (2010). Metastable chimera states in community-structured
    oscillator networks. *Chaos*, 20(1), 013108. doi:10.1063/1.3305451

    Cabral, J., Hugues, E., Sporns, O., & Deco, G. (2011). Role of local
    network oscillations in resting-state functional connectivity.
    *NeuroImage*, 57(1), 130-139. doi:10.1016/j.neuroimage.2011.04.010

    Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
    (1992). Testing for nonlinearity in time series: the method of surrogate
    data. *Physica D: Nonlinear Phenomena*, 58(1-4), 77-94.
    doi:10.1016/0167-2789(92)90102-S

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.signal import butter, hilbert, sosfiltfilt

from .._crossnobis import _contains_masked_element, _validate_labels_1d
from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._rsa_ceiling import _contains_bool_element, _is_pandas_like
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class, require_positive_fs
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ._cca import _check_nonbool_int

__all__ = [
    "KuramotoMetastabilityResult",
    "kuramoto_metastability",
]

_VALID_INPUT_TYPES = ("signal", "phase")
_VALID_NULL_METHODS = ("circular_shift", "trial_shuffle", "phase_randomization")
_NULL_STD_TOL = 1e-12
_RAYLEIGH_MEAN_FACTOR = math.sqrt(0.25 * math.pi)
_RAYLEIGH_SD_FACTOR = math.sqrt(1.0 - 0.25 * math.pi)


@dataclass
class KuramotoMetastabilityResult(DictAccessMixin):
    """Structured result of :func:`kuramoto_metastability`.

    Attributes:
        synchrony: Trial-averaged global mean Kuramoto order parameter in
            ``[0, 1]`` (``NaN`` if degenerate).
        metastability: Trial-averaged temporal standard deviation (``ddof=0``)
            of the global order parameter (Cabral et al., 2011; ``NaN`` if
            degenerate).
        trial_synchrony: Per-trial mean order parameter, shape ``(n_trials,)``.
        trial_metastability: Per-trial temporal SD (``ddof=0``) of the order
            parameter, shape ``(n_trials,)``.
        order_parameter: Instantaneous global order parameter ``R_k(t)``,
            shape ``(n_trials, n_samples_used)``.
        mean_phase: Instantaneous mean phase ``arg Z_k(t)`` in radians,
            shape ``(n_trials, n_samples_used)``.
        community_metastability: Mean temporal variance (``ddof=0``) across
            qualifying communities and trials (Shanahan, 2010), or ``None``.
        chimera_index: Mean spatial variance (``ddof=0``) across qualifying
            communities averaged over time and trials (Shanahan, 2010), or
            ``None``.
        community_order_parameter: Instantaneous per-community order parameter
            ``R_{k,c}(t)``, shape ``(n_trials, n_communities, n_samples_used)``,
            or ``None``.
        community_labels: Labels of qualifying communities (each with ``>= 2``
            active channels) in first-appearance order, or ``None``.
        p_synchrony: One-sided (``greater``) Phipson-Smyth surrogate p-value
            for ``synchrony`` when ``n_surrogates > 0``, else ``None``.
        p_metastability: Two-sided Phipson-Smyth surrogate p-value for
            ``metastability`` when ``n_surrogates > 0``, else ``None``.
        p_chimera: Two-sided Phipson-Smyth surrogate p-value for
            ``chimera_index`` when available and ``n_surrogates > 0``, else
            ``None``.
        z_synchrony: Surrogate z-score for ``synchrony``, or ``None``.
        z_metastability: Surrogate z-score for ``metastability``, or ``None``.
        z_chimera: Surrogate z-score for ``chimera_index``, or ``None``.
        surrogate_summary: Dictionary of surrogate means, SDs, and valid draw
            counts when ``n_surrogates > 0``, else empty dict.
        n_channels: Total number of input channels.
        n_active_channels: Number of active non-constant channels used.
        n_trials: Number of trials (``1`` for 2-D input).
        n_samples_used: Samples per trial retained after edge trimming.
        n_surrogates: Requested number of surrogate draws.
        is_degenerate: ``True`` if fewer than 2 active channels remain.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Active/inactive masks, Rayleigh finite-N references,
            zero-amplitude count, and community/degenerate notes.
    """

    synchrony: float
    metastability: float
    trial_synchrony: np.ndarray | None
    trial_metastability: np.ndarray | None
    order_parameter: np.ndarray | None
    mean_phase: np.ndarray | None
    community_metastability: float | None
    chimera_index: float | None
    community_order_parameter: np.ndarray | None
    community_labels: list[Any] | None
    p_synchrony: float | None
    p_metastability: float | None
    p_chimera: float | None
    z_synchrony: float | None
    z_metastability: float | None
    z_chimera: float | None
    surrogate_summary: dict[str, Any]
    n_channels: int
    n_active_channels: int
    n_trials: int
    n_samples_used: int
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "synchrony": float(self.synchrony),
            "metastability": float(self.metastability),
            "trial_synchrony": None if self.trial_synchrony is None else self.trial_synchrony.tolist(),
            "trial_metastability": (
                None if self.trial_metastability is None else self.trial_metastability.tolist()
            ),
            "order_parameter": None if self.order_parameter is None else self.order_parameter.tolist(),
            "mean_phase": None if self.mean_phase is None else self.mean_phase.tolist(),
            "community_metastability": (
                None if self.community_metastability is None else float(self.community_metastability)
            ),
            "chimera_index": None if self.chimera_index is None else float(self.chimera_index),
            "community_order_parameter": (
                None
                if self.community_order_parameter is None
                else self.community_order_parameter.tolist()
            ),
            "community_labels": (
                None if self.community_labels is None else list(self.community_labels)
            ),
            "p_synchrony": None if self.p_synchrony is None else float(self.p_synchrony),
            "p_metastability": None if self.p_metastability is None else float(self.p_metastability),
            "p_chimera": None if self.p_chimera is None else float(self.p_chimera),
            "z_synchrony": None if self.z_synchrony is None else float(self.z_synchrony),
            "z_metastability": None if self.z_metastability is None else float(self.z_metastability),
            "z_chimera": None if self.z_chimera is None else float(self.z_chimera),
            "surrogate_summary": deepcopy(self.surrogate_summary),
            "n_channels": int(self.n_channels),
            "n_active_channels": int(self.n_active_channels),
            "n_trials": int(self.n_trials),
            "n_samples_used": int(self.n_samples_used),
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _check_finite_float(val: Any, name: str, func_name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a real finite float; got {val!r}.")  # noqa: TRY004
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        qual = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{func_name}: {name} must be a {qual} finite float; got {val!r}.")
    return out


def _validate_data(data: Any, func_name: str) -> tuple[np.ndarray, int]:
    if (
        isinstance(data, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(data)
        or _is_pandas_like(data)
        or _contains_bool_element(data)
    ):
        raise ValueError(
            f"{func_name}: data must be a 2-D or 3-D real numeric array; got {type(data).__name__}."
        )
    arr = np.asarray(data)
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: data must be 2-D (n_channels, n_samples) or "
            f"3-D (n_trials, n_channels, n_samples); got shape {arr.shape}."
        )
    f64 = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(f64)):
        n_bad = int(np.sum(~np.isfinite(f64)))
        raise ValueError(f"{func_name}: data contains {n_bad} non-finite value(s).")
    orig_ndim = int(f64.ndim)
    if orig_ndim == 2:
        f64 = f64[np.newaxis, :, :]
    if f64.shape[1] < 2:
        raise ValueError(f"{func_name}: requires at least 2 channels; got {f64.shape[1]}.")
    if f64.shape[2] < 4:
        raise ValueError(f"{func_name}: requires at least 4 samples; got {f64.shape[2]}.")
    return f64.copy(), orig_ndim


def _validate_band_hz(band_hz: Any, fs_val: float, func_name: str) -> tuple[float, float]:
    if (
        isinstance(band_hz, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(band_hz)
        or _is_pandas_like(band_hz)
        or _contains_bool_element(band_hz)
        or not isinstance(band_hz, (Sequence, np.ndarray))
        or len(band_hz) != 2
    ):
        raise ValueError(
            f"{func_name}: band_hz must be a 2-element (f_low, f_high) sequence; got {band_hz!r}."
        )
    f_lo = _check_finite_float(band_hz[0], "band_hz[0]", func_name)
    f_hi = _check_finite_float(band_hz[1], "band_hz[1]", func_name)
    if not (0.0 < f_lo < f_hi < 0.5 * fs_val):
        raise ValueError(
            f"{func_name}: band_hz must satisfy 0 < f_low < f_high < fs/2 ({0.5 * fs_val}); "
            f"got ({f_lo}, {f_hi})."
        )
    return (f_lo, f_hi)


def _compute_trim_samples(trim_s: float, fs_val: float, n_samples: int, func_name: str) -> int:
    prod = trim_s * fs_val
    if not math.isfinite(prod) or prod >= n_samples:
        raise ValueError(
            f"{func_name}: edge_trim_s={trim_s} at fs={fs_val} exceeds signal length ({n_samples})."
        )
    return round(prod)


def _validate_kuramoto_inputs(
    data: Any,
    *,
    fs: Any,
    band_hz: Any,
    input_type: Any,
    groups: Any,
    filter_order: Any,
    edge_trim_s: Any,
    null_method: Any,
    n_surrogates: Any,
    func_name: str,
) -> dict[str, Any]:
    arr_3d, orig_ndim = _validate_data(data, func_name)
    n_trials, n_channels, n_samples = (int(arr_3d.shape[0]), int(arr_3d.shape[1]), int(arr_3d.shape[2]))

    if not isinstance(input_type, str) or input_type not in _VALID_INPUT_TYPES:
        raise ValueError(
            f"{func_name}: input_type must be one of {_VALID_INPUT_TYPES}; got {input_type!r}."
        )
    order = _check_nonbool_int(filter_order, "filter_order", 1, func_name)
    trim_s = _check_finite_float(edge_trim_s, "edge_trim_s", func_name, allow_zero=True)

    fs_val: float | None = None
    band_val: tuple[float, float] | None = None
    trim_samples = 0
    if input_type == "signal":
        fs_val = require_positive_fs(fs, func_name)
        band_val = _validate_band_hz(band_hz, fs_val, func_name)
        padlen = 3 * (2 * order + 1)
        if n_samples <= padlen:
            raise ValueError(
                f"{func_name}: n_samples ({n_samples}) must exceed sosfiltfilt padlen ({padlen}) "
                f"for filter_order={order}."
            )
        trim_samples = _compute_trim_samples(trim_s, fs_val, n_samples, func_name)
    else:
        if band_hz is not None:
            raise ValueError(f"{func_name}: band_hz must be None when input_type='phase'.")
        if trim_s > 0.0:
            fs_val = require_positive_fs(fs, func_name)
            trim_samples = _compute_trim_samples(trim_s, fs_val, n_samples, func_name)
        elif fs is not None:
            fs_val = require_positive_fs(fs, func_name)

    n_used = n_samples - 2 * trim_samples
    if n_used < 4:
        raise ValueError(
            f"{func_name}: edge_trim_s={trim_s} leaves only {n_used} sample(s); requires >= 4."
        )

    if not isinstance(null_method, str) or null_method not in _VALID_NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_VALID_NULL_METHODS}; got {null_method!r}."
        )
    if null_method == "trial_shuffle" and n_trials < 2:
        raise ValueError(
            f"{func_name}: null_method='trial_shuffle' requires at least 2 trials; got {n_trials}."
        )
    if null_method == "phase_randomization" and input_type == "phase":
        raise ValueError(
            f"{func_name}: null_method='phase_randomization' requires input_type='signal'."
        )
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    group_labels: list[Any] | None = None
    group_codes: np.ndarray | None = None
    if groups is not None:
        if _is_pandas_like(groups):
            raise ValueError(
                f"{func_name}: groups must be a 1-D sequence or array; got {type(groups).__name__}."
            )
        group_labels, group_codes = _validate_labels_1d(groups, n_channels, "groups", func_name)

    return {
        "arr_3d": arr_3d,
        "orig_ndim": orig_ndim,
        "n_trials": n_trials,
        "n_channels": n_channels,
        "n_samples": n_samples,
        "n_samples_used": n_used,
        "trim_samples": trim_samples,
        "input_type": input_type,
        "fs": fs_val,
        "band_hz": band_val,
        "filter_order": order,
        "edge_trim_s": trim_s,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "group_labels": group_labels,
        "group_codes": group_codes,
    }


def _safe_unit_phasors(z: np.ndarray) -> tuple[np.ndarray, int]:
    mag = np.abs(z)
    zero_mask = mag == 0.0
    n_zero = int(np.sum(zero_mask))
    safe_mag = np.where(zero_mask, 1.0, mag)
    unit = np.where(zero_mask, 0.0 + 0.0j, z / safe_mag)
    return unit, n_zero


def _extract_signal_phasors(
    arr_3d: np.ndarray,
    *,
    fs: float,
    band_hz: tuple[float, float],
    filter_order: int,
    trim_samples: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    n_trials, n_channels, n_samples = arr_3d.shape
    sos = butter(filter_order, [band_hz[0], band_hz[1]], btype="bandpass", fs=fs, output="sos")
    active_mask = np.ones(n_channels, dtype=bool)
    bp_all = np.zeros((n_trials, n_channels, n_samples), dtype=np.float64)
    z_all = np.zeros((n_trials, n_channels, n_samples), dtype=np.complex128)
    for k in range(n_trials):
        for j in range(n_channels):
            trace = arr_3d[k, j]
            if is_constant(trace):
                active_mask[j] = False
                continue
            # Prescale in power-of-two space BEFORE subtracting sample 0 so ±1.5e308 never overflows.
            max_raw = float(np.max(np.abs(trace)))
            if max_raw == 0.0 or not math.isfinite(max_raw):
                active_mask[j] = False
                continue
            exp_raw = int(math.frexp(max_raw)[1]) - 1
            scaled = np.ldexp(trace, -exp_raw) if abs(exp_raw) > 500 else trace
            # Anchor at sample 0 to defeat Sterbenz cancellation on huge DC offsets.
            delta = scaled - scaled[0]
            max_abs = float(np.max(np.abs(delta)))
            if max_abs == 0.0 or not math.isfinite(max_abs):
                active_mask[j] = False
                continue
            exp_shift = int(math.frexp(max_abs)[1]) - 1
            work = np.ldexp(delta, -exp_shift) if abs(exp_shift) > 500 else delta
            bp = sosfiltfilt(sos, work)
            z = hilbert(bp)
            if not np.all(np.isfinite(z)) or float(np.max(np.abs(z))) == 0.0:
                active_mask[j] = False
                continue
            bp_all[k, j] = bp
            z_all[k, j] = z
    act_idx = np.flatnonzero(active_mask)
    if act_idx.size == 0:
        empty_c = np.empty((n_trials, 0, n_samples - 2 * trim_samples), dtype=np.complex128)
        empty_r = np.empty((n_trials, 0, n_samples), dtype=np.float64)
        return empty_c, empty_r, active_mask, 0
    z_act = z_all[:, act_idx, :]
    bp_act = bp_all[:, act_idx, :]
    if trim_samples > 0:
        z_act = z_act[:, :, trim_samples:-trim_samples]
    u_act, n_zero = _safe_unit_phasors(z_act)
    return u_act, bp_act, active_mask, n_zero


def _resolve_communities(
    group_labels: list[Any] | None,
    group_codes: np.ndarray | None,
    active_mask: np.ndarray,
) -> tuple[list[np.ndarray] | None, list[Any] | None, str | None]:
    if group_codes is None or group_labels is None:
        return None, None, None
    act_codes = group_codes[active_mask]
    seen_ids: list[int] = []
    for c in act_codes.tolist():
        if c not in seen_ids:
            seen_ids.append(c)
    comm_idx: list[np.ndarray] = []
    comm_lbl: list[Any] = []
    for cid in seen_ids:
        idx = np.flatnonzero(act_codes == cid)
        if idx.size >= 2:
            comm_idx.append(idx)
            comm_lbl.append(group_labels[cid])
    if len(comm_idx) < 2:
        return None, None, "insufficient_multi_channel_communities"
    return comm_idx, comm_lbl, None


def _compute_stats_from_phasors(
    u: np.ndarray,
    comm_idx: list[np.ndarray] | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float, np.ndarray | None, float | None, float | None]:
    z_glob = np.mean(u, axis=1)
    r_glob = np.abs(z_glob)
    psi_glob = np.angle(z_glob)
    tr_sync = np.mean(r_glob, axis=-1)
    tr_meta = np.std(r_glob, axis=-1, ddof=0)
    sync = float(np.mean(tr_sync))
    meta = float(np.mean(tr_meta))
    if comm_idx is None:
        return r_glob, psi_glob, tr_sync, tr_meta, sync, meta, None, None, None
    r_comm = np.stack([np.abs(np.mean(u[:, idx, :], axis=1)) for idx in comm_idx], axis=1)
    comm_meta = float(np.mean(np.var(r_comm, axis=-1, ddof=0)))
    chimera = float(np.mean(np.var(r_comm, axis=1, ddof=0)))
    return r_glob, psi_glob, tr_sync, tr_meta, sync, meta, r_comm, comm_meta, chimera


def _draw_surrogate_phasors(
    u_obs: np.ndarray,
    spec_obs: np.ndarray | None,
    *,
    t_raw: int,
    trim_samples: int,
    null_method: str,
    gen: np.random.Generator,
) -> np.ndarray:
    n_trials, n_act, n_t = u_obs.shape
    if null_method == "circular_shift":
        u_s = u_obs.copy()
        for k in range(n_trials):
            for j in range(1, n_act):
                shift = int(gen.integers(1, n_t))
                u_s[k, j] = np.roll(u_obs[k, j], shift)
        return u_s
    if null_method == "trial_shuffle":
        u_s = u_obs.copy()
        for j in range(1, n_act):
            perm = gen.permutation(n_trials)
            u_s[:, j, :] = u_obs[perm, j, :]
        return u_s
    # phase_randomization: preserve per-channel trial amplitude spectra.
    assert spec_obs is not None
    spec_s = spec_obs.copy()
    stop = -1 if (t_raw % 2 == 0) else None
    n_int = spec_s.shape[-1] - (2 if t_raw % 2 == 0 else 1)
    if n_int > 0:
        phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_trials, n_act, n_int))
        spec_s[:, :, 1:stop] *= np.exp(1j * phases)
    bp_s = np.fft.irfft(spec_s, n=t_raw, axis=-1)
    z_s = hilbert(bp_s, axis=-1)
    if trim_samples > 0:
        z_s = z_s[:, :, trim_samples:-trim_samples]
    u_s, _ = _safe_unit_phasors(z_s)
    return u_s


def _summarize_metric_null(
    draws: np.ndarray,
    obs: float,
    alternative: str,
) -> tuple[float | None, float | None, float | None, float | None, int]:
    fin = draws[np.isfinite(draws)]
    n_valid = int(fin.size)
    if n_valid == 0:
        return None, None, None, None, 0
    mu = float(np.mean(fin))
    if n_valid >= 2 and not is_constant(fin):
        sd = float(np.std(fin, ddof=1))
        z_val = float((obs - mu) / sd) if sd > _NULL_STD_TOL else math.nan
    else:
        sd = math.nan
        z_val = math.nan
    cnt = _count_at_least_as_extreme(fin, obs, alternative)
    p_val = float(_p_from_count(cnt, n_valid, alternative))
    return p_val, z_val, mu, sd, n_valid


def _run_kuramoto_surrogates(
    u_obs: np.ndarray,
    bp_act: np.ndarray | None,
    comm_idx: list[np.ndarray] | None,
    *,
    obs_sync: float,
    obs_meta: float,
    obs_chimera: float | None,
    trim_samples: int,
    null_method: str,
    n_surr: int,
    gen: np.random.Generator,
) -> tuple[float | None, float | None, float | None, float | None, float | None, float | None, dict[str, Any]]:
    if n_surr <= 0:
        return None, None, None, None, None, None, {}
    t_raw = int(bp_act.shape[-1]) if bp_act is not None else int(u_obs.shape[-1])
    spec_obs = (
        np.fft.rfft(bp_act, axis=-1)
        if (null_method == "phase_randomization" and bp_act is not None)
        else None
    )
    sync_d = np.empty(n_surr, dtype=np.float64)
    meta_d = np.empty(n_surr, dtype=np.float64)
    chim_d = np.empty(n_surr, dtype=np.float64) if obs_chimera is not None else None
    for i in range(n_surr):
        u_s = _draw_surrogate_phasors(
            u_obs, spec_obs, t_raw=t_raw, trim_samples=trim_samples,
            null_method=null_method, gen=gen,
        )
        r_g = np.abs(np.mean(u_s, axis=1))
        sync_d[i] = float(np.mean(r_g))
        meta_d[i] = float(np.mean(np.std(r_g, axis=-1, ddof=0)))
        if chim_d is not None and comm_idx is not None:
            r_c = np.stack([np.abs(np.mean(u_s[:, idx, :], axis=1)) for idx in comm_idx], axis=1)
            chim_d[i] = float(np.mean(np.var(r_c, axis=1, ddof=0)))

    p_sync, z_sync, mu_sync, sd_sync, nv_sync = _summarize_metric_null(sync_d, obs_sync, "greater")
    p_meta, z_meta, mu_meta, sd_meta, nv_meta = _summarize_metric_null(meta_d, obs_meta, "two-sided")
    summary: dict[str, Any] = {
        "synchrony_mean": mu_sync,
        "synchrony_std": sd_sync,
        "n_valid_synchrony": nv_sync,
        "metastability_mean": mu_meta,
        "metastability_std": sd_meta,
        "n_valid_metastability": nv_meta,
    }
    p_chim = z_chim = None
    if chim_d is not None and obs_chimera is not None:
        p_chim, z_chim, mu_chim, sd_chim, nv_chim = _summarize_metric_null(
            chim_d, obs_chimera, "two-sided"
        )
        summary["chimera_mean"] = mu_chim
        summary["chimera_std"] = sd_chim
        summary["n_valid_chimera"] = nv_chim
    return p_sync, p_meta, p_chim, z_sync, z_meta, z_chim, summary


def kuramoto_metastability(
    data: Any,
    *,
    fs: float | None = None,
    band_hz: tuple[float, float] | None = None,
    input_type: str = "signal",
    groups: Any | None = None,
    filter_order: int = 4,
    edge_trim_s: float = 0.0,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str | None = _OMITTED,
) -> KuramotoMetastabilityResult:
    """Compute Kuramoto synchrony, metastability, and optional chimera index.

    Args:
        data: Real finite array of shape ``(n_channels, n_samples)`` or
            ``(n_trials, n_channels, n_samples)`` with ``n_channels >= 2``.
        fs: Sampling rate in Hz. Required when ``input_type="signal"`` or
            when ``edge_trim_s > 0``.
        band_hz: ``(f_low, f_high)`` bandpass cutoffs in Hz (required when
            ``input_type="signal"``, must be ``None`` when ``input_type="phase"``).
        input_type: ``"signal"`` (zero-phase Butterworth SOS bandpass + Hilbert)
            or ``"phase"`` (phases in radians).
        groups: Optional 1-D community labels of length ``n_channels`` for
            Shanahan (2010) community metastability and chimera index.
        filter_order: Butterworth filter order (``>= 1``) for signal mode.
        edge_trim_s: Seconds trimmed from each end after analytic extraction.
        null_method: Surrogate scheme: ``"circular_shift"``, ``"trial_shuffle"``
            (requires ``n_trials >= 2``), or ``"phase_randomization"`` (requires
            ``input_type="signal"``).
        n_surrogates: Number of surrogate draws (``>= 0``). ``p_synchrony`` is
            one-sided (``greater``); ``p_metastability`` and ``p_chimera`` are
            two-sided and uncorrected across metrics.
        rng: Random seed or generator reproducing surrogate draws.
        signal_class: Explicit signal class label (keyword-only).

    Returns:
        :class:`KuramotoMetastabilityResult`.

    Raises:
        TypeError: If ``rng`` is not a valid seed or generator.
        ValueError: If ``data``, ``fs``, ``band_hz``, ``input_type``,
            ``groups``, ``filter_order``, ``edge_trim_s``, ``null_method``,
            ``n_surrogates``, or ``signal_class`` fails validation.

    Notes:
        Instantaneous phase coherence is sensitive to zero-lag volume
        conduction on monopolar recordings. Prefer bipolar or CSD referencing
        and pair synchrony claims with lag-specific measures.

    References:
        Kuramoto, Y. (1984). *Chemical Oscillations, Waves, and Turbulence*
        (Springer Series in Synergetics, Vol. 19). Springer-Verlag, Berlin.
        doi:10.1007/978-3-642-69689-3

        Shanahan, M. (2010). Metastable chimera states in community-structured
        oscillator networks. *Chaos*, 20(1), 013108. doi:10.1063/1.3305451

        Cabral, J., Hugues, E., Sporns, O., & Deco, G. (2011). Role of local
        network oscillations in resting-state functional connectivity.
        *NeuroImage*, 57(1), 130-139. doi:10.1016/j.neuroimage.2011.04.010

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of surrogate
        data. *Physica D: Nonlinear Phenomena*, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585
    """
    cfg = _validate_kuramoto_inputs(
        data, fs=fs, band_hz=band_hz, input_type=input_type, groups=groups,
        filter_order=filter_order, edge_trim_s=edge_trim_s,
        null_method=null_method, n_surrogates=n_surrogates,
        func_name="kuramoto_metastability",
    )
    _check_signal_class("kuramoto_metastability", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "kuramoto_metastability")

    arr_3d = cfg["arr_3d"]
    trim = int(cfg["trim_samples"])
    if cfg["input_type"] == "signal":
        u_act, bp_act, active_mask, n_zero = _extract_signal_phasors(
            arr_3d, fs=float(cfg["fs"]), band_hz=cfg["band_hz"],
            filter_order=int(cfg["filter_order"]), trim_samples=trim,
        )
    else:
        phi = arr_3d[:, :, trim:-trim] if trim > 0 else arr_3d
        u_act = np.cos(phi) + 1j * np.sin(phi)
        bp_act = None
        active_mask = np.ones(cfg["n_channels"], dtype=bool)
        n_zero = 0

    n_act = int(np.sum(active_mask))
    params = {
        "fs": cfg["fs"],
        "band_hz": cfg["band_hz"],
        "input_type": cfg["input_type"],
        "filter_order": int(cfg["filter_order"]),
        "edge_trim_s": float(cfg["edge_trim_s"]),
        "trim_samples": trim,
        "null_method": cfg["null_method"],
        "n_surrogates": int(cfg["n_surrogates"]),
        "surrogate_scheme": cfg["null_method"],
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
        "orig_ndim": int(cfg["orig_ndim"]),
    }
    diagnostics: dict[str, Any] = {
        "active_channels": np.flatnonzero(active_mask).tolist(),
        "inactive_channels": np.flatnonzero(~active_mask).tolist(),
        "n_zero_amp_samples": n_zero,
        "rayleigh_synchrony_ref": (
            _RAYLEIGH_MEAN_FACTOR / math.sqrt(n_act) if n_act >= 2 else None
        ),
        "rayleigh_metastability_ref": (
            _RAYLEIGH_SD_FACTOR / math.sqrt(n_act) if n_act >= 2 else None
        ),
        "ddof": 0,
        "community_skipped_reason": None,
        "reason": None,
    }
    if n_act < 2:
        diagnostics["reason"] = "insufficient_active_channels"
        return KuramotoMetastabilityResult(
            synchrony=math.nan, metastability=math.nan,
            trial_synchrony=None, trial_metastability=None,
            order_parameter=None, mean_phase=None,
            community_metastability=None, chimera_index=None,
            community_order_parameter=None, community_labels=None,
            p_synchrony=None, p_metastability=None, p_chimera=None,
            z_synchrony=None, z_metastability=None, z_chimera=None,
            surrogate_summary={},
            n_channels=int(cfg["n_channels"]), n_active_channels=n_act,
            n_trials=int(cfg["n_trials"]), n_samples_used=int(cfg["n_samples_used"]),
            n_surrogates=int(cfg["n_surrogates"]), is_degenerate=True,
            seed_entropy=int(seed_entropy), params=params, diagnostics=diagnostics,
        )

    comm_idx, comm_lbl, comm_skip = _resolve_communities(
        cfg["group_labels"], cfg["group_codes"], active_mask
    )
    diagnostics["community_skipped_reason"] = comm_skip

    r_glob, psi_glob, tr_sync, tr_meta, sync, meta, r_comm, comm_meta, chimera = (
        _compute_stats_from_phasors(u_act, comm_idx)
    )
    p_sync, p_meta, p_chim, z_sync, z_meta, z_chim, surr_summary = _run_kuramoto_surrogates(
        u_act, bp_act, comm_idx,
        obs_sync=sync, obs_meta=meta, obs_chimera=chimera,
        trim_samples=trim, null_method=cfg["null_method"],
        n_surr=int(cfg["n_surrogates"]), gen=gen,
    )
    return KuramotoMetastabilityResult(
        synchrony=sync, metastability=meta,
        trial_synchrony=tr_sync, trial_metastability=tr_meta,
        order_parameter=r_glob, mean_phase=psi_glob,
        community_metastability=comm_meta, chimera_index=chimera,
        community_order_parameter=r_comm, community_labels=comm_lbl,
        p_synchrony=p_sync, p_metastability=p_meta, p_chimera=p_chim,
        z_synchrony=z_sync, z_metastability=z_meta, z_chimera=z_chim,
        surrogate_summary=surr_summary,
        n_channels=int(cfg["n_channels"]), n_active_channels=n_act,
        n_trials=int(cfg["n_trials"]), n_samples_used=int(cfg["n_samples_used"]),
        n_surrogates=int(cfg["n_surrogates"]), is_degenerate=False,
        seed_entropy=int(seed_entropy), params=params, diagnostics=diagnostics,
    )
