"""Orthogonalized amplitude-envelope correlation (Hipp et al., 2012).

Computes pairwise raw and power-orthogonalized amplitude-envelope correlations
across two or more regularly sampled channels in a specified frequency band,
suppressing instantaneous zero-lag signal leakage before correlating slowly
fluctuating analytic amplitudes.

References:
    Hipp, J. F., Hawellek, D. J., Corbetta, M., Siegel, M., & Engel, A. K.
    (2012). Large-scale cortical correlation structure of spontaneous
    oscillatory activity. *Nature Neuroscience*, 15(6), 884-890.
    doi:10.1038/nn.3101

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.signal import butter, hilbert, sosfiltfilt

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class, require_positive_fs
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ..statistics import fdr_correct
from ._cca import _check_nonbool_int
from ._common import _MIN_TRIALS_FOR_TRIAL_PERMUTATION

__all__ = [
    "AmplitudeEnvelopeCorrelationResult",
    "amplitude_envelope_correlation",
]

_VALID_ENVELOPE_TRANSFORMS = ("linear", "log")
_VALID_SURROGATE_METHODS = ("auto", "trial_shuffle", "circular_shift")
_COLLINEAR_TOL = 1e-12
_LOG_EPS_REL = 1e-30
_NULL_STD_TOL = 1e-12
_MIN_SHIFTS_WARN = 7


@dataclass
class AmplitudeEnvelopeCorrelationResult(DictAccessMixin):
    """Structured result of :func:`amplitude_envelope_correlation`.

    Attributes:
        raw_aec: Symmetric ``(n_channels, n_channels)`` pairwise Pearson
            correlation of band-limited analytic amplitude envelopes
            (``1.0`` on active diagonals, ``NaN`` for inactive channels).
        orth_aec: Symmetric ``(n_channels, n_channels)`` power-orthogonalized
            amplitude-envelope correlation (Hipp et al., 2012; ``0.0`` on
            active diagonals, ``NaN`` for inactive channels).
        zero_lag_leakage: ``raw_aec - orth_aec`` quantifying the envelope
            correlation removed by orthogonalization (includes instantaneous
            zero-lag leakage as well as orthogonalization attenuation of
            genuine non-zero-lag coupling).
        p_values: Symmetric ``(n_channels, n_channels)`` two-sided
            Phipson-Smyth surrogate p-values when ``n_surrogates > 0``
            (testing ``orth_aec`` when ``orthogonalize=True``, else
            ``raw_aec``), else ``None``.
        q_values: Symmetric ``(n_channels, n_channels)`` Benjamini-Hochberg
            FDR-adjusted p-values across upper-triangle pairs when
            ``n_surrogates > 0``, else ``None``.
        significant: Boolean ``(n_channels, n_channels)`` mask where
            ``q_values < fdr_alpha`` when ``n_surrogates > 0``, else ``None``.
        p_global: Max-statistic FWER surrogate p-value across upper-triangle
            pairs when ``n_surrogates > 0``, else ``None``.
        z_scores: Symmetric ``(n_channels, n_channels)`` surrogate z-scores
            (``NaN`` where null SD ``<= 1e-12`` or ``n_surrogates < 2``) when
            ``n_surrogates > 0``, else ``None``.
        band_hz: ``(f_low, f_high)`` bandpass edges in Hz.
        n_channels: Total number of input channels.
        n_trials: Number of trials (``1`` for 2-D input).
        n_samples_used: Trimmed samples per trial used in estimation.
        n_surrogates: Number of surrogate draws.
        is_degenerate: ``True`` if fewer than 2 channels have non-constant
            nonzero band-limited amplitude.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Active/inactive channel masks, filter details,
            ``statistic_tested``, and degenerate/clamping notes.
    """

    raw_aec: np.ndarray
    orth_aec: np.ndarray
    zero_lag_leakage: np.ndarray
    p_values: np.ndarray | None
    q_values: np.ndarray | None
    significant: np.ndarray | None
    p_global: float | None
    z_scores: np.ndarray | None
    band_hz: tuple[float, float]
    n_channels: int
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
            "raw_aec": self.raw_aec.tolist(),
            "orth_aec": self.orth_aec.tolist(),
            "zero_lag_leakage": self.zero_lag_leakage.tolist(),
            "p_values": None if self.p_values is None else self.p_values.tolist(),
            "q_values": None if self.q_values is None else self.q_values.tolist(),
            "significant": None if self.significant is None else self.significant.tolist(),
            "p_global": self.p_global,
            "z_scores": None if self.z_scores is None else self.z_scores.tolist(),
            "band_hz": list(self.band_hz),
            "n_channels": self.n_channels,
            "n_trials": self.n_trials,
            "n_samples_used": self.n_samples_used,
            "n_surrogates": self.n_surrogates,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _check_finite_float(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    return out


def _safe_samples_from_s(seconds: float, fs_f: float, name: str, func_name: str) -> int:
    prod = seconds * fs_f
    if not math.isfinite(prod) or prod > 1e15:
        raise ValueError(f"{func_name}: {name} ({seconds} s) at fs={fs_f} Hz overflows sample count.")
    return round(prod)


def _validate_data(data: Any, func_name: str) -> np.ndarray:
    """Validate 2-D ``(C, T)`` or 3-D ``(M, C, T)`` data as finite float64 ``(M, C, T)``."""
    if (
        isinstance(data, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(data)
        or _is_dataframe_like(data)
    ):
        raise ValueError(
            f"{func_name}: data must be a 2-D or 3-D real numeric array; got {type(data).__name__}."
        )
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    arr = np.asarray(data)
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: data must be 2-D (n_channels, n_samples) or "
            f"3-D (n_trials, n_channels, n_samples); got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    out = np.asarray(arr, dtype=np.float64)
    if out.ndim == 2:
        out = out[None, :, :]
    if out.shape[0] < 1 or out.shape[1] < 2 or out.shape[2] < 16:
        raise ValueError(
            f"{func_name}: requires n_trials >= 1, n_channels >= 2, and n_samples >= 16; "
            f"got shape {arr.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: data contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    return out


def _validate_band_hz(band_hz: Any, fs: float, func_name: str) -> tuple[float, float]:
    if isinstance(band_hz, (str, bytes)) or not hasattr(band_hz, "__len__") or len(band_hz) != 2:
        raise ValueError(f"{func_name}: band_hz must be a 2-element (f_low, f_high) pair.")
    f_low = _check_finite_float(band_hz[0], "band_hz[0]", func_name)
    f_high = _check_finite_float(band_hz[1], "band_hz[1]", func_name)
    nyq = 0.5 * fs
    if not (0.0 < f_low < f_high < nyq):
        raise ValueError(
            f"{func_name}: band_hz must satisfy 0 < f_low < f_high < fs / 2 ({nyq} Hz); "
            f"got ({f_low}, {f_high})."
        )
    return (f_low, f_high)


def _transform_and_standardize(
    amp: np.ndarray,
    mode: str,
    ref_max: float | None = None,
) -> np.ndarray | None:
    """Transform a 1-D amplitude vector (linear/log) and z-score safely; None if constant."""
    if amp.size < 2 or not np.all(np.isfinite(amp)):
        return None
    max_a = float(np.max(amp))
    if not math.isfinite(max_a) or max_a <= 0.0:
        return None
    scale_ref = max_a if ref_max is None else float(ref_max)
    if not math.isfinite(scale_ref) or scale_ref <= 0.0:
        return None
    if mode == "log":
        floor = _LOG_EPS_REL * scale_ref
        vals = np.log(np.maximum(amp, floor))
    else:
        vals = amp / scale_ref
    if is_constant(vals):
        return None
    centered = vals - float(np.mean(vals))
    c_max = float(np.max(np.abs(centered)))
    if c_max <= 0.0:
        return None
    u = centered / c_max
    norm = float(np.linalg.norm(u))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return u / norm


def _directional_orth_corr(
    amp_ref: np.ndarray,
    unit_ref: np.ndarray,
    z_tgt: np.ndarray,
    max_tgt: float,
    max_ref: float,
    envelope_transform: str,
) -> float:
    """Compute Hipp et al. (2012) ``corr(f(|Z_ref|), f(|imag(Z_tgt * conj(u_ref))|))``."""
    valid = amp_ref > 0.0
    if int(np.sum(valid)) < 2:
        return 0.0
    y_perp = np.abs(np.imag(z_tgt[valid] * np.conj(unit_ref[valid])))
    if float(np.max(y_perp)) <= _COLLINEAR_TOL * max_tgt:
        return 0.0
    e_ref = _transform_and_standardize(amp_ref[valid], envelope_transform, ref_max=max_ref)
    if e_ref is None:
        return 0.0
    e_perp = _transform_and_standardize(y_perp, envelope_transform, ref_max=max_tgt)
    if e_perp is None:
        return 0.0
    return float(np.clip(np.dot(e_ref, e_perp), -1.0, 1.0))


def _compute_pair_aec(
    z_flat: np.ndarray,
    amp_flat: np.ndarray,
    unit_flat: np.ndarray,
    env_std: list[np.ndarray],
    max_amps: np.ndarray,
    envelope_transform: str,
    compute_orth: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute active-submatrix ``(raw_aec, orth_aec)`` of shape ``(n_active, n_active)``."""
    n_act = int(z_flat.shape[0])
    raw = np.eye(n_act, dtype=np.float64)
    orth = np.zeros((n_act, n_act), dtype=np.float64)
    for i in range(n_act):
        ei = env_std[i]
        zi = z_flat[i]
        ai = amp_flat[i]
        ui = unit_flat[i]
        for j in range(i + 1, n_act):
            ej = env_std[j]
            r_raw = float(np.clip(np.dot(ei, ej), -1.0, 1.0))
            raw[i, j] = r_raw
            raw[j, i] = r_raw
            if not compute_orth:
                continue
            r_ij = _directional_orth_corr(
                ai, ui, z_flat[j], float(max_amps[j]), float(max_amps[i]), envelope_transform
            )
            r_ji = _directional_orth_corr(
                amp_flat[j],
                unit_flat[j],
                zi,
                float(max_amps[i]),
                float(max_amps[j]),
                envelope_transform,
            )
            sym = 0.5 * (r_ij + r_ji)
            orth[i, j] = sym
            orth[j, i] = sym
    return raw, orth


def _run_aec_surrogates(
    z_act: np.ndarray,
    amp_act: np.ndarray,
    unit_act: np.ndarray,
    env_std_list: list[np.ndarray],
    max_amps: np.ndarray,
    obs_sub: np.ndarray,
    *,
    scheme: str,
    n_surr: int,
    n_trials: int,
    n_used: int,
    f_low: float,
    fs_f: float,
    min_sh_s: float | None,
    envelope_transform: str,
    orthogonalize: bool,
    fdr_alpha: float,
    gen: np.random.Generator,
    diagnostics: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, np.ndarray]:
    """Compute upper-triangle surrogate ``(p, q, z, p_global, sig)`` arrays."""
    func_name = "amplitude_envelope_correlation"
    n_active = int(z_act.shape[0])
    tri_i, tri_j = np.triu_indices(n_active, k=1)
    n_pairs = int(tri_i.size)
    obs_vec = obs_sub[tri_i, tri_j]
    obs_abs = np.abs(obs_vec)

    if scheme == "circular_shift":
        if n_active == 2:
            if min_sh_s == 0.0:
                warnings.warn(
                    f"{func_name}: min_shift_s=0.0 is floored to 1 sample; slow envelopes "
                    "may remain strongly correlated across small shifts.",
                    RuntimeWarning,
                    stacklevel=3,
                )
            req_s = 1.0 / f_low if min_sh_s is None else min_sh_s
            req_shift = max(1, _safe_samples_from_s(req_s, fs_f, "min_shift_s", func_name))
            max_valid_shift = max(1, n_used // 2 - 1)
            if req_shift > max_valid_shift:
                warnings.warn(
                    f"{func_name}: min_shift ({req_shift} samples) exceeds half trimmed length "
                    f"({max_valid_shift}); clamping to {max_valid_shift}.",
                    RuntimeWarning,
                    stacklevel=3,
                )
                min_shift = max_valid_shift
                diagnostics["shift_clamped"] = True
            else:
                min_shift = req_shift
            diagnostics["min_shift_samples"] = int(min_shift)
            shift_lo = min_shift
            shift_hi = n_used - min_shift
            if shift_hi < shift_lo:
                shift_lo = max(1, n_used // 2)
                shift_hi = shift_lo
            if shift_hi - shift_lo + 1 < _MIN_SHIFTS_WARN:
                warnings.warn(
                    f"{func_name}: circular_shift has only {shift_hi - shift_lo + 1} distinct "
                    "shifts; p-value granularity is limited.",
                    RuntimeWarning,
                    stacklevel=3,
                )
        else:
            # For n_active > 2, draw independent torus shifts over [0, n_used) so pairwise
            # relative shifts stay uniform rather than piling up near 0 when min_shift is large.
            diagnostics["min_shift_samples"] = 0
            shift_lo = 0
            shift_hi = n_used - 1
    else:
        shift_lo = 0
        shift_hi = 0

    surr_vals = np.empty((n_surr, n_pairs), dtype=np.float64)
    for b in range(n_surr):
        z_s = np.empty_like(z_act)
        amp_s = np.empty_like(amp_act)
        unit_s = np.empty_like(unit_act)
        env_s_list: list[np.ndarray] = []
        for c in range(n_active):
            if c == 0 and n_active == 2:
                z_s[c] = z_act[c]
                amp_s[c] = amp_act[c]
                unit_s[c] = unit_act[c]
            elif scheme == "trial_shuffle":
                # Sample uniformly from the full symmetric group S_M (Phipson & Smyth, 2010).
                perm = gen.permutation(n_trials)
                z_s[c] = z_act[c, perm, :]
                amp_s[c] = amp_act[c, perm, :]
                unit_s[c] = unit_act[c, perm, :]
            else:
                sh = int(gen.integers(shift_lo, shift_hi + 1))
                z_s[c] = np.roll(z_act[c], sh, axis=1)
                amp_s[c] = np.roll(amp_act[c], sh, axis=1)
                unit_s[c] = np.roll(unit_act[c], sh, axis=1)
            es_c = _transform_and_standardize(
                amp_s[c].ravel(), envelope_transform, ref_max=float(max_amps[c])
            )
            env_s_list.append(env_std_list[c] if es_c is None else es_c)
        r_raw_b, r_orth_b = _compute_pair_aec(
            z_s.reshape(n_active, -1),
            amp_s.reshape(n_active, -1),
            unit_s.reshape(n_active, -1),
            env_s_list,
            max_amps,
            envelope_transform,
            compute_orth=orthogonalize,
        )
        mat_b = r_orth_b if orthogonalize else r_raw_b
        surr_vals[b] = mat_b[tri_i, tri_j]

    surr_abs = np.abs(surr_vals)
    p_vec = np.empty(n_pairs, dtype=np.float64)
    z_vec = np.full(n_pairs, np.nan, dtype=np.float64)
    for k in range(n_pairs):
        cnt = _count_at_least_as_extreme(surr_abs[:, k], float(obs_abs[k]), "greater")
        p_vec[k] = float(_p_from_count(cnt, n_surr, "greater"))
        if n_surr >= 2:
            s_mean = float(np.mean(surr_vals[:, k]))
            s_std = float(np.std(surr_vals[:, k], ddof=1))
            if math.isfinite(s_std) and s_std > _NULL_STD_TOL:
                z_vec[k] = float((obs_vec[k] - s_mean) / s_std)

    max_surr = np.max(surr_abs, axis=1)
    max_obs = float(np.max(obs_abs))
    cnt_g = _count_at_least_as_extreme(max_surr, max_obs, "greater")
    p_global = float(_p_from_count(cnt_g, n_surr, "greater"))
    q_vec = np.asarray(fdr_correct(p_vec, method="bh"), dtype=np.float64)
    sig_vec = q_vec < fdr_alpha
    return p_vec, q_vec, z_vec, p_global, sig_vec


def amplitude_envelope_correlation(
    data: Any,
    *,
    fs: float,
    band_hz: tuple[float, float],
    orthogonalize: bool = True,
    envelope_transform: str = "linear",
    filter_order: int = 4,
    edge_trim_s: float = 0.0,
    n_surrogates: int,
    surrogate_method: str = "auto",
    min_shift_s: float | None = None,
    fdr_alpha: float = 0.05,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> AmplitudeEnvelopeCorrelationResult:
    """Compute raw and orthogonalized amplitude-envelope correlation (Hipp et al., 2012).

    Bandpasses each channel with a zero-phase Butterworth SOS filter, extracts
    the Hilbert analytic signal, optionally removes instantaneous zero-lag
    components prior to correlating slowly fluctuating envelopes, and supports
    ``trial_shuffle`` or ``circular_shift`` Phipson-Smyth surrogate testing.
    Hipp et al. (2012) correlate log-transformed power (linearly equivalent to
    ``envelope_transform='log'``); the default here is ``'linear'``.

    Args:
        data: Real numeric array of shape ``(n_channels, n_samples)`` or
            ``(n_trials, n_channels, n_samples)`` with ``n_channels >= 2``.
        fs: Positive finite sampling rate in Hz.
        band_hz: Bandpass edges ``(f_low, f_high)`` satisfying
            ``0 < f_low < f_high < fs / 2``.
        orthogonalize: If ``True`` (default), surrogate inference tests
            ``orth_aec``; if ``False``, surrogate inference tests ``raw_aec``
            (both ``raw_aec`` and ``orth_aec`` are still returned).
        envelope_transform: ``"linear"`` (amplitude ``|Z|``) or ``"log"``
            (``log(max(|Z|, 1e-30 * ref_max))``, matching log-power scaling).
        filter_order: Butterworth filter order (``>= 1``).
        edge_trim_s: Seconds trimmed from each end after Hilbert extraction.
        n_surrogates: Number of surrogate draws (keyword-only, required;
            ``0`` skips inference).
        surrogate_method: ``"auto"`` (``"trial_shuffle"`` when ``n_trials >= 7``,
            else ``"circular_shift"``), ``"trial_shuffle"``, or
            ``"circular_shift"``.
        min_shift_s: Minimum circular shift in seconds for ``n_active == 2``
            (defaults to ``1 / f_low`` when ``None``; ignored when
            ``n_active > 2``, where shifts are drawn uniformly on
            ``[0, n_samples_used)``).
        fdr_alpha: Benjamini-Hochberg FDR threshold in ``(0, 1)``.
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`AmplitudeEnvelopeCorrelationResult`.

    Raises:
        TypeError: If ``rng`` is not an ``int``, ``np.random.Generator``, or ``None``.
        ValueError: If ``data``, ``fs``, ``band_hz``, or hyperparameters are invalid,
            if the signal is too short for the SOS filter or edge trim, or if
            ``surrogate_method='trial_shuffle'`` is used with fewer than 2 trials.

    References:
        Hipp, J. F., Hawellek, D. J., Corbetta, M., Siegel, M., & Engel, A. K.
        (2012). Large-scale cortical correlation structure of spontaneous
        oscillatory activity. *Nature Neuroscience*, 15(6), 884-890.
        doi:10.1038/nn.3101

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal
        of the Royal Statistical Society Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "amplitude_envelope_correlation"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    require_positive_fs(fs, func_name)
    fs_f = float(fs)
    band = _validate_band_hz(band_hz, fs_f, func_name)
    if not isinstance(orthogonalize, bool):
        raise ValueError(
            f"{func_name}: orthogonalize must be a Python bool; got {type(orthogonalize).__name__}."
        )
    if (
        not isinstance(envelope_transform, str)
        or envelope_transform not in _VALID_ENVELOPE_TRANSFORMS
    ):
        raise ValueError(
            f"{func_name}: envelope_transform must be one of {_VALID_ENVELOPE_TRANSFORMS}; "
            f"got {envelope_transform!r}."
        )
    f_ord = _check_nonbool_int(filter_order, "filter_order", 1, func_name)
    trim_s = _check_finite_float(edge_trim_s, "edge_trim_s", func_name)
    if trim_s < 0.0:
        raise ValueError(f"{func_name}: edge_trim_s must be >= 0; got {trim_s}.")
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)
    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    if min_shift_s is not None:
        min_sh_s = _check_finite_float(min_shift_s, "min_shift_s", func_name)
        if min_sh_s < 0.0:
            raise ValueError(f"{func_name}: min_shift_s must be >= 0; got {min_sh_s}.")
    else:
        min_sh_s = None
    alpha_f = _check_finite_float(fdr_alpha, "fdr_alpha", func_name)
    if not (0.0 < alpha_f < 1.0):
        raise ValueError(f"{func_name}: fdr_alpha must lie in (0, 1); got {alpha_f}.")

    x = _validate_data(data, func_name)
    n_trials, n_channels, n_samples = int(x.shape[0]), int(x.shape[1]), int(x.shape[2])

    min_sos_len = 3 * (2 * f_ord + 1) + 1
    if n_samples < min_sos_len:
        raise ValueError(
            f"{func_name}: n_samples ({n_samples}) is too short for zero-phase SOS filter "
            f"order {f_ord}; need >= {min_sos_len}."
        )
    n_trim = _safe_samples_from_s(trim_s, fs_f, "edge_trim_s", func_name)
    n_used = n_samples - 2 * n_trim
    if n_used < 8:
        raise ValueError(
            f"{func_name}: trimming {n_trim} samples per side leaves {n_used} samples; "
            "need >= 8."
        )

    scheme = (
        ("trial_shuffle" if n_trials >= _MIN_TRIALS_FOR_TRIAL_PERMUTATION else "circular_shift")
        if surrogate_method == "auto"
        else surrogate_method
    )
    if n_surr > 0 and scheme == "trial_shuffle":
        if n_trials < 2:
            raise ValueError(
                f"{func_name}: surrogate_method='trial_shuffle' requires n_trials >= 2; "
                f"got {n_trials}."
            )
        if n_trials < _MIN_TRIALS_FOR_TRIAL_PERMUTATION:
            warnings.warn(
                f"{func_name}: surrogate_method='trial_shuffle' with {n_trials} trial(s) "
                f"(< {_MIN_TRIALS_FOR_TRIAL_PERMUTATION}) has limited permutation granularity.",
                RuntimeWarning,
                stacklevel=2,
            )

    gen, seed_entropy = recorded_rng(rng, func_name)

    sos = butter(f_ord, [band[0], band[1]], btype="bandpass", fs=fs_f, output="sos")
    z_all = np.zeros((n_channels, n_trials, n_used), dtype=np.complex128)
    active_mask = np.zeros(n_channels, dtype=bool)
    env_std_list: list[np.ndarray] = []
    active_idx: list[int] = []
    filter_nonfinite: list[int] = []

    for ch in range(n_channels):
        sig = x[:, ch, :]  # (n_trials, n_samples)
        ch_max = float(np.max(np.abs(sig)))
        if ch_max == 0.0:
            continue
        # Scale before demeaning to prevent float64 overflow near 1e308, and zero
        # constant trial rows so non-dyadic values (e.g. 0.3, 0.7) leave zero residue.
        u = sig / ch_max
        const_row = np.asarray(is_constant(u, axis=1), dtype=bool)[:, None]
        u_c = np.where(const_row, 0.0, u - np.mean(u, axis=1, keepdims=True))
        if float(np.max(np.abs(u_c))) == 0.0:
            continue
        filt = sosfiltfilt(sos, u_c, axis=1)
        if not np.all(np.isfinite(filt)):
            warnings.warn(
                f"{func_name}: channel {ch} produced non-finite values after SOS filtering; "
                "marking inactive.",
                RuntimeWarning,
                stacklevel=2,
            )
            filter_nonfinite.append(ch)
            continue
        analytic = hilbert(filt, axis=1)
        if n_trim > 0:
            analytic = analytic[:, n_trim : n_samples - n_trim]
        amp = np.abs(analytic)
        env_s = _transform_and_standardize(amp.ravel(), envelope_transform)
        if env_s is None:
            continue
        z_all[ch] = analytic
        active_mask[ch] = True
        active_idx.append(ch)
        env_std_list.append(env_s)

    n_active = len(active_idx)
    params: dict[str, Any] = {
        "fs": fs_f,
        "band_hz": list(band),
        "orthogonalize": orthogonalize,
        "envelope_transform": envelope_transform,
        "filter_order": f_ord,
        "edge_trim_s": trim_s,
        "edge_trim_samples": int(n_trim),
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": scheme if n_surr > 0 else "none",
        "scheme": scheme if n_surr > 0 else "none",
        "min_shift_s": min_sh_s,
        "fdr_alpha": alpha_f,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "active_channels": n_active,
        "inactive_channels": int(n_channels - n_active),
        "active_mask": active_mask.tolist(),
        "filter_nonfinite_channels": filter_nonfinite,
        "statistic_tested": "orth_aec" if orthogonalize else "raw_aec",
        "min_shift_samples": 0,
        "shift_clamped": False,
        "reason": None,
    }

    raw_full = np.full((n_channels, n_channels), np.nan, dtype=np.float64)
    orth_full = np.full((n_channels, n_channels), np.nan, dtype=np.float64)
    leak_full = np.full((n_channels, n_channels), np.nan, dtype=np.float64)

    if n_active < 2:
        diagnostics["reason"] = "insufficient_active_channels"
        nan_mat = np.full((n_channels, n_channels), np.nan, dtype=np.float64)
        sig_mat = np.zeros((n_channels, n_channels), dtype=bool)
        return AmplitudeEnvelopeCorrelationResult(
            raw_aec=raw_full,
            orth_aec=orth_full,
            zero_lag_leakage=leak_full,
            p_values=None if n_surr == 0 else nan_mat.copy(),
            q_values=None if n_surr == 0 else nan_mat.copy(),
            significant=None if n_surr == 0 else sig_mat,
            p_global=None if n_surr == 0 else float("nan"),
            z_scores=None if n_surr == 0 else nan_mat.copy(),
            band_hz=band,
            n_channels=n_channels,
            n_trials=n_trials,
            n_samples_used=n_used,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    z_act = z_all[active_idx]  # (n_active, n_trials, n_used)
    amp_act = np.abs(z_act)
    unit_act = np.zeros_like(z_act)
    pos_a = amp_act > 0.0
    unit_act[pos_a] = z_act[pos_a] / amp_act[pos_a]
    max_amps = np.max(amp_act, axis=(1, 2))

    raw_sub, orth_sub = _compute_pair_aec(
        z_act.reshape(n_active, -1),
        amp_act.reshape(n_active, -1),
        unit_act.reshape(n_active, -1),
        env_std_list,
        max_amps,
        envelope_transform,
        compute_orth=True,
    )
    leak_sub = raw_sub - orth_sub
    idx_arr = np.asarray(active_idx, dtype=int)
    raw_full[np.ix_(idx_arr, idx_arr)] = raw_sub
    orth_full[np.ix_(idx_arr, idx_arr)] = orth_sub
    leak_full[np.ix_(idx_arr, idx_arr)] = leak_sub

    if n_surr == 0:
        return AmplitudeEnvelopeCorrelationResult(
            raw_aec=raw_full,
            orth_aec=orth_full,
            zero_lag_leakage=leak_full,
            p_values=None,
            q_values=None,
            significant=None,
            p_global=None,
            z_scores=None,
            band_hz=band,
            n_channels=n_channels,
            n_trials=n_trials,
            n_samples_used=n_used,
            n_surrogates=0,
            is_degenerate=False,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    tri_i, tri_j = np.triu_indices(n_active, k=1)
    obs_sub = orth_sub if orthogonalize else raw_sub
    p_vec, q_vec, z_vec, p_global, sig_vec = _run_aec_surrogates(
        z_act,
        amp_act,
        unit_act,
        env_std_list,
        max_amps,
        obs_sub,
        scheme=scheme,
        n_surr=n_surr,
        n_trials=n_trials,
        n_used=n_used,
        f_low=band[0],
        fs_f=fs_f,
        min_sh_s=min_sh_s,
        envelope_transform=envelope_transform,
        orthogonalize=orthogonalize,
        fdr_alpha=alpha_f,
        gen=gen,
        diagnostics=diagnostics,
    )

    p_full = np.full((n_channels, n_channels), np.nan, dtype=np.float64)
    q_full = np.full((n_channels, n_channels), np.nan, dtype=np.float64)
    z_full = np.full((n_channels, n_channels), np.nan, dtype=np.float64)
    sig_full = np.zeros((n_channels, n_channels), dtype=bool)
    for k in range(int(tri_i.size)):
        ci = active_idx[int(tri_i[k])]
        cj = active_idx[int(tri_j[k])]
        p_full[ci, cj] = p_full[cj, ci] = p_vec[k]
        q_full[ci, cj] = q_full[cj, ci] = q_vec[k]
        z_full[ci, cj] = z_full[cj, ci] = z_vec[k]
        is_sig = bool(sig_vec[k])
        sig_full[ci, cj] = sig_full[cj, ci] = is_sig

    return AmplitudeEnvelopeCorrelationResult(
        raw_aec=raw_full,
        orth_aec=orth_full,
        zero_lag_leakage=leak_full,
        p_values=p_full,
        q_values=q_full,
        significant=sig_full,
        p_global=p_global,
        z_scores=z_full,
        band_hz=band,
        n_channels=n_channels,
        n_trials=n_trials,
        n_samples_used=n_used,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
