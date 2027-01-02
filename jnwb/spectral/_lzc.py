"""Lempel-Ziv complexity (LZ76) for univariate and multichannel neural signals.

Implements exhaustive Lempel-Ziv 1976 (LZ76) parsing (Lempel & Ziv, 1976) with
Kaspar-Schuster normalization (Kaspar & Schuster, 1987) and multichannel
interleaved sequence complexity ``LZc`` (Schartner et al., 2015), using
galloping binary search over ``bytes.find`` for fast exact phrase counting,
overflow/underflow/Sterbenz-safe scaling, median or Hilbert-envelope median
binarization, and optional ``"time_shuffle"`` or Fourier
``"phase_randomization"`` surrogates (Theiler et al., 1992).
"""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import signal as sp_signal

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class
from ._gp import _contains_bool_element
from ._itpc import _is_exact_int, _validate_strict_bool
from ._mse import _two_sided_ps_pvalue

_BINARIZE_MODES = ("median", "hilbert_median")
_NULL_METHODS = ("time_shuffle", "phase_randomization")
_CONST_ENV_REL_TOL = 1e-12


@dataclass
class LZComplexityResult(DictAccessMixin):
    """Structured result of :func:`lempel_ziv_complexity`.

    Attributes:
        lzc: Mean Kaspar-Schuster normalized LZ76 complexity across active
            trials (``NaN`` when degenerate). Typical values range from near
            ``0`` (constant or periodic) to ``~1`` (iid random noise).
        raw_count: Mean raw LZ76 exhaustive phrase count ``c(n)`` across active
            trials (``NaN`` when degenerate).
        per_trial_lzc: Per-trial normalized LZ76 complexity, shape
            ``(n_trials,)`` (``NaN`` for inactive/all-flat trials).
        per_trial_raw_count: Per-trial raw phrase count ``c(n)``, shape
            ``(n_trials,)`` (``NaN`` for inactive/all-flat trials).
        sequence_length: Length of each parsed binary string (``n_samples`` for
            univariate; ``n_channels * n_samples`` for multichannel).
        surrogate_mean: Mean surrogate ``lzc`` when ``n_surrogates > 0``, else
            ``None``.
        surrogate_std: Sample SD (``ddof=1``) of surrogate ``lzc`` when
            ``n_surrogates > 0`` (``NaN`` if fewer than 2 finite draws), else
            ``None``.
        z_score: ``(lzc - surrogate_mean) / surrogate_std`` when
            ``n_surrogates > 0`` (``NaN`` if ``surrogate_std == 0`` or
            non-finite), else ``None``.
        p_value: Two-sided Phipson-Smyth Monte Carlo p-value for ``lzc`` when
            ``n_surrogates > 0``, else ``None``.
        binarize: Binarization mode (``"median"`` or ``"hilbert_median"``).
        multichannel: ``True`` for interleaved multichannel ``LZc``, ``False``
            for univariate ``LZs``.
        n_trials: Total input trials (``1`` for unbatched input).
        n_active_trials: Number of non-degenerate trials contributing to ``lzc``.
        n_channels: Channels per trial (``1`` when ``multichannel=False``).
        n_samples: Samples per channel per trial.
        null_method: Surrogate scheme (``"time_shuffle"`` or
            ``"phase_randomization"``).
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` when no active trials exist.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_seed_entropy``
            and ``surrogate_scheme``.
        diagnostics: Flat trial/channel counts, valid surrogate count, constant
            envelope count, and degeneracy reason if any.
    """

    lzc: float
    raw_count: float
    per_trial_lzc: np.ndarray
    per_trial_raw_count: np.ndarray
    sequence_length: int
    surrogate_mean: float | None
    surrogate_std: float | None
    z_score: float | None
    p_value: float | None
    binarize: str
    multichannel: bool
    n_trials: int
    n_active_trials: int
    n_channels: int
    n_samples: int
    null_method: str
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""

        def _opt_float(val: float | None) -> float | None:
            return None if val is None else float(val)

        return {
            "lzc": float(self.lzc),
            "raw_count": float(self.raw_count),
            "per_trial_lzc": self.per_trial_lzc.tolist(),
            "per_trial_raw_count": self.per_trial_raw_count.tolist(),
            "sequence_length": int(self.sequence_length),
            "surrogate_mean": _opt_float(self.surrogate_mean),
            "surrogate_std": _opt_float(self.surrogate_std),
            "z_score": _opt_float(self.z_score),
            "p_value": _opt_float(self.p_value),
            "binarize": self.binarize,
            "multichannel": bool(self.multichannel),
            "n_trials": int(self.n_trials),
            "n_active_trials": int(self.n_active_trials),
            "n_channels": int(self.n_channels),
            "n_samples": int(self.n_samples),
            "null_method": self.null_method,
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _validate_data(data: Any, *, multichannel: bool, func_name: str) -> np.ndarray:
    """Validate real finite array and standardize shape to (T, C, N)."""
    if isinstance(data, np.ma.MaskedArray):
        raise ValueError(f"{func_name}: data must not be a masked array.")
    if hasattr(data, "to_numpy") and hasattr(data, "columns"):
        raise ValueError(f"{func_name}: data must be a numeric array, not a DataFrame.")
    if isinstance(data, (str, bytes, dict, set, frozenset)):
        raise TypeError(
            f"{func_name}: data must be a numeric array; got {type(data).__name__}."
        )
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    arr = np.asarray(data)
    if arr.dtype.kind == "b":
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    if arr.dtype.kind == "c":
        raise ValueError(f"{func_name}: data must be real numeric, not complex.")
    if arr.dtype.kind not in ("i", "u", "f"):
        raise TypeError(
            f"{func_name}: data must be real numeric; got dtype {arr.dtype}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if out.size == 0:
        raise ValueError(f"{func_name}: data must be non-empty.")
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: data contains non-finite values (NaN or Inf).")

    if multichannel:
        if out.ndim == 2:
            out = out[None, :, :]
        elif out.ndim != 3:
            raise ValueError(
                f"{func_name}: multichannel=True expects 2-D (n_channels, n_samples) "
                f"or 3-D (n_trials, n_channels, n_samples); got {out.ndim}-D."
            )
        if out.shape[1] < 2:
            raise ValueError(
                f"{func_name}: multichannel=True requires n_channels >= 2; "
                f"got {out.shape[1]}."
            )
    else:
        if out.ndim == 1:
            out = out[None, None, :]
        elif out.ndim == 2:
            out = out[:, None, :]
        else:
            raise ValueError(
                f"{func_name}: multichannel=False expects 1-D (n_samples,) "
                f"or 2-D (n_trials, n_samples); got {out.ndim}-D."
            )

    if out.shape[2] < 4:
        raise ValueError(
            f"{func_name}: data must have n_samples >= 4; got {out.shape[2]}."
        )
    return out


def _safe_unit_scale(row: np.ndarray) -> np.ndarray | None:
    """Scale non-flat 1-D trace safely to ``[0, 1]`` (or ``[-1, 1]`` on overflow fallback)."""
    if bool(is_constant(row)):
        return None
    x_min = float(np.min(row))
    x_max = float(np.max(row))
    span = x_max - x_min
    if span > 0.0 and math.isfinite(span):
        return (row - x_min) / span
    half_span = 0.5 * x_max - 0.5 * x_min
    if half_span <= 0.0 or not math.isfinite(half_span):
        return None
    mid = 0.5 * x_max + 0.5 * x_min
    return (row / half_span) - (mid / half_span)


def _binarize_trace(z: np.ndarray, mode: str) -> tuple[np.ndarray, bool]:
    """Binarize a scaled 1-D trace to uint8 {0, 1}; flag constant Hilbert envelope."""
    if mode == "median":
        med = float(np.median(z))
        return (z > med).astype(np.uint8), False
    zc = z - float(np.mean(z))
    env = np.abs(sp_signal.hilbert(zc))
    env_max = float(np.max(env))
    if float(np.ptp(env)) <= _CONST_ENV_REL_TOL * max(env_max, 1.0):
        return np.zeros(z.shape[0], dtype=np.uint8), True
    med = float(np.median(env))
    return (env > med).astype(np.uint8), False


def _lz76_count(seq_bytes: bytes) -> int:
    """Exact exhaustive LZ76 phrase count c(n) via galloping + binary search."""
    n = len(seq_bytes)
    if n <= 1:
        return n
    count = 1
    pos = 1
    while pos < n:
        max_len = n - pos
        # Quick check: length 1 not found in prefix 0..pos-1.
        if seq_bytes.find(seq_bytes[pos : pos + 1], 0, pos) == -1:
            count += 1
            pos += 1
            continue
        # Gallop to bracket maximum reproducible prefix length L_max >= 1.
        lo = 1
        step = 1
        hi = max_len
        while lo + step <= max_len:
            cand = lo + step
            if seq_bytes.find(seq_bytes[pos : pos + cand], 0, pos + cand - 1) != -1:
                lo = cand
                step *= 2
            else:
                hi = cand - 1
                break
        # Binary search in [lo, hi].
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if seq_bytes.find(seq_bytes[pos : pos + mid], 0, pos + mid - 1) != -1:
                lo = mid
            else:
                hi = mid - 1
        count += 1
        if pos + lo >= n:
            break
        pos += lo + 1
    return count


def _score_scaled_trial(
    scaled_rows: list[np.ndarray | None],
    *,
    n_samples: int,
    binarize: str,
    multichannel: bool,
) -> tuple[float, float, int]:
    """Compute (normalized_lzc, raw_count, n_const_envelopes) for one trial."""
    bits_list: list[np.ndarray] = []
    n_const_env = 0
    for z in scaled_rows:
        if z is None:
            bits_list.append(np.zeros(n_samples, dtype=np.uint8))
        else:
            b, is_ce = _binarize_trace(z, binarize)
            if is_ce:
                n_const_env += 1
            bits_list.append(b)
    if multichannel:
        # Interleave across channels at each sample index (Schartner et al., 2015, LZc).
        seq = np.vstack(bits_list).T.reshape(-1)
    else:
        seq = bits_list[0]
    n_seq = int(seq.size)
    raw = _lz76_count(seq.tobytes())
    norm_lzc = float(raw) * math.log2(n_seq) / float(n_seq)
    return norm_lzc, float(raw), n_const_env


def _run_surrogates(
    active_trials: list[np.ndarray],
    active_masks: list[list[bool]],
    obs_lzc: float,
    *,
    n_samples: int,
    binarize: str,
    multichannel: bool,
    null_method: str,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[float, float, float, float, int]:
    """Evaluate time-shuffle or Fourier phase-randomized surrogates."""
    n_active = len(active_trials)
    surr_vals = np.full(n_surrogates, np.nan, dtype=np.float64)

    if null_method == "phase_randomization":
        specs = [np.fft.rfft(tr, axis=-1) for tr in active_trials]
        n_bins = int(specs[0].shape[-1])
        end_interior = n_bins - 1 if (n_samples % 2 == 0) else n_bins
        n_interior = max(0, end_interior - 1)
    else:
        specs = []
        end_interior = 0
        n_interior = 0

    for b in range(n_surrogates):
        trial_scores: list[float] = []
        for idx in range(n_active):
            mask = active_masks[idx]
            if null_method == "time_shuffle":
                tr = active_trials[idx]
                surr_tr = np.empty_like(tr)
                for c in range(tr.shape[0]):
                    if mask[c]:
                        surr_tr[c] = tr[c, gen.permutation(n_samples)]
                    else:
                        surr_tr[c] = tr[c]
            else:
                spec_b = specs[idx].copy()
                if n_interior > 0:
                    # Shared random phase vector across channels preserves linear coherence.
                    phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_interior,))
                    spec_b[:, 1:end_interior] *= np.exp(1j * phases)[None, :]
                surr_tr = np.fft.irfft(spec_b, n=n_samples, axis=-1)
            scaled_rows: list[np.ndarray | None] = [
                _safe_unit_scale(surr_tr[c]) if mask[c] else None
                for c in range(surr_tr.shape[0])
            ]
            if any(row is not None for row in scaled_rows):
                lzc_i, _, _ = _score_scaled_trial(
                    scaled_rows,
                    n_samples=n_samples,
                    binarize=binarize,
                    multichannel=multichannel,
                )
                trial_scores.append(lzc_i)
        if trial_scores:
            surr_vals[b] = float(np.mean(trial_scores))

    fin = surr_vals[np.isfinite(surr_vals)]
    n_valid = int(fin.size)
    surr_mean = float(np.mean(fin)) if n_valid >= 1 else math.nan
    surr_std = float(np.std(fin, ddof=1)) if n_valid >= 2 else math.nan
    if math.isfinite(obs_lzc) and math.isfinite(surr_std) and surr_std > 0.0:
        z_score = (obs_lzc - surr_mean) / surr_std
    else:
        z_score = math.nan
    p_value = _two_sided_ps_pvalue(obs_lzc, surr_vals)
    return surr_mean, surr_std, z_score, p_value, n_valid


def lempel_ziv_complexity(
    data: Any,
    *,
    binarize: str = "median",
    multichannel: bool = False,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> LZComplexityResult:
    """Compute Kaspar-Schuster normalized Lempel-Ziv complexity (LZ76).

    Evaluates exhaustive LZ76 phrase counts (Lempel & Ziv, 1976) normalized by
    ``n / log2(n)`` (Kaspar & Schuster, 1987) on univariate signals ``LZs``
    (``multichannel=False``) or channel-interleaved multichannel signals ``LZc``
    (``multichannel=True``; Schartner et al., 2015, using median rather than
    mean analytic-envelope thresholding and Kaspar-Schuster rather than
    shuffled-string normalization).

    Args:
        data: Real finite numeric array. For ``multichannel=False``, shape
            ``(n_samples,)`` or ``(n_trials, n_samples)``. For
            ``multichannel=True``, shape ``(n_channels, n_samples)`` or
            ``(n_trials, n_channels, n_samples)`` with ``n_channels >= 2``.
            Requires ``n_samples >= 4``.
        binarize: ``"median"`` thresholds each trace above its sample median;
            ``"hilbert_median"`` thresholds the demeaned analytic amplitude
            envelope above its median (constant envelopes map to all zeros).
        multichannel: Exact Python ``bool``. If ``True``, binarize each channel
            across time and interleave across channels at each sample index.
        null_method: Required keyword-only surrogate scheme: ``"time_shuffle"``
            (permutes samples independently per trial and channel) or
            ``"phase_randomization"`` (Fourier phase randomization per Theiler
            et al., 1992; uses shared random phases across channels within each
            multichannel trial to preserve linear cross-channel coherence).
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips surrogate testing).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`LZComplexityResult` supporting attribute access, mapping
        access, and ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, ``data``
            has an unsupported type, or ``rng`` is invalid.
        ValueError: If ``data`` is boolean, complex, masked, DataFrame, empty,
            non-finite, wrong shape, or ``< 4`` samples; or if ``binarize``,
            ``multichannel``, ``null_method``, ``n_surrogates``, or
            ``signal_class`` is invalid.

    References:
        Lempel, A., & Ziv, J. (1976). On the Complexity of Finite Sequences.
        IEEE Transactions on Information Theory, 22(1), 75-81.
        doi:10.1109/TIT.1976.1055501

        Kaspar, F., & Schuster, H. G. (1987). Easily calculable measure for the
        complexity of spatiotemporal patterns. Physical Review A, 36(2),
        842-848. doi:10.1103/PhysRevA.36.842

        Schartner, M., Seth, A., Noirhomme, Q., Boly, M., Bruno, M.-A.,
        Laureys, S., & Barrett, A. (2015). Complexity of Multi-Dimensional
        Spontaneous EEG Decreases during Propofol Induced General Anaesthesia.
        PLOS ONE, 10(8), e0133532. doi:10.1371/journal.pone.0133532

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of
        surrogate data. Physica D: Nonlinear Phenomena, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "lempel_ziv_complexity"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class

    mc = _validate_strict_bool(multichannel, "multichannel", func_name)
    if not isinstance(binarize, str) or binarize not in _BINARIZE_MODES:
        raise ValueError(
            f"{func_name}: binarize must be one of {_BINARIZE_MODES}; got {binarize!r}."
        )
    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; "
            f"got {null_method!r}."
        )
    if not _is_exact_int(n_surrogates) or int(n_surrogates) < 0:
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    arr_3d = _validate_data(data, multichannel=mc, func_name=func_name)
    n_trials, n_channels, n_samples = (int(d) for d in arr_3d.shape)
    seq_len = n_channels * n_samples if mc else n_samples

    gen, seed_entropy = recorded_rng(rng, func_name)
    params: dict[str, Any] = {
        "binarize": binarize,
        "multichannel": mc,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "surrogate_scheme": null_method if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "flat_trial_indices": [],
        "n_flat_channels": 0,
        "n_constant_envelopes": 0,
        "n_valid_surrogates": 0,
        "reason": None,
    }

    per_trial_lzc = np.full(n_trials, np.nan, dtype=np.float64)
    per_trial_raw = np.full(n_trials, np.nan, dtype=np.float64)
    active_scaled: list[np.ndarray] = []
    active_masks: list[list[bool]] = []
    flat_trial_indices: list[int] = []
    n_flat_ch = 0
    n_const_env_total = 0

    for t in range(n_trials):
        scaled_rows: list[np.ndarray | None] = []
        mask: list[bool] = []
        for c in range(n_channels):
            z = _safe_unit_scale(arr_3d[t, c])
            if z is None:
                n_flat_ch += 1
                scaled_rows.append(None)
                mask.append(False)
            else:
                scaled_rows.append(z)
                mask.append(True)
        if not any(mask):
            flat_trial_indices.append(t)
            continue
        lzc_t, raw_t, ce_t = _score_scaled_trial(
            scaled_rows, n_samples=n_samples, binarize=binarize, multichannel=mc
        )
        per_trial_lzc[t] = lzc_t
        per_trial_raw[t] = raw_t
        n_const_env_total += ce_t
        active_masks.append(mask)
        # Keep demeaned unit-scaled array for overflow-free surrogate transforms.
        tr_buf = np.zeros((n_channels, n_samples), dtype=np.float64)
        for c, z in enumerate(scaled_rows):
            if z is not None:
                tr_buf[c] = z - float(np.mean(z))
        active_scaled.append(tr_buf)

    diagnostics["flat_trial_indices"] = flat_trial_indices
    diagnostics["n_flat_channels"] = n_flat_ch
    diagnostics["n_constant_envelopes"] = n_const_env_total
    n_active = len(active_scaled)

    if n_active == 0:
        diagnostics["reason"] = "all_trials_flat"
        return LZComplexityResult(
            lzc=math.nan,
            raw_count=math.nan,
            per_trial_lzc=per_trial_lzc,
            per_trial_raw_count=per_trial_raw,
            sequence_length=seq_len,
            surrogate_mean=math.nan if n_surr > 0 else None,
            surrogate_std=math.nan if n_surr > 0 else None,
            z_score=math.nan if n_surr > 0 else None,
            p_value=math.nan if n_surr > 0 else None,
            binarize=binarize,
            multichannel=mc,
            n_trials=n_trials,
            n_active_trials=0,
            n_channels=n_channels,
            n_samples=n_samples,
            null_method=null_method,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    obs_lzc = float(np.nanmean(per_trial_lzc))
    obs_raw = float(np.nanmean(per_trial_raw))
    surr_mean: float | None = None
    surr_std: float | None = None
    z_score: float | None = None
    p_value: float | None = None
    if n_surr > 0:
        surr_mean, surr_std, z_score, p_value, n_valid_surr = _run_surrogates(
            active_scaled,
            active_masks,
            obs_lzc,
            n_samples=n_samples,
            binarize=binarize,
            multichannel=mc,
            null_method=null_method,
            n_surrogates=n_surr,
            gen=gen,
        )
        diagnostics["n_valid_surrogates"] = n_valid_surr

    return LZComplexityResult(
        lzc=obs_lzc,
        raw_count=obs_raw,
        per_trial_lzc=per_trial_lzc,
        per_trial_raw_count=per_trial_raw,
        sequence_length=seq_len,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        z_score=z_score,
        p_value=p_value,
        binarize=binarize,
        multichannel=mc,
        n_trials=n_trials,
        n_active_trials=n_active,
        n_channels=n_channels,
        n_samples=n_samples,
        null_method=null_method,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
