"""
jnwb.jrsa – Unified Representational Similarity Analysis

Public API: exactly one function.

    >>> import jnwb
    >>> result = jnwb.jrsa(x1, x2, metric="rsa", stats=True, null="iid")
    >>> result.summary()
    >>> result.plot()

"""

from __future__ import annotations

import numbers
import time
import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from .._backend import CPU, CUDA, resolve_device
from .._parallel import parallel_map
from .._rng import Default, RNGLike, resolve_rng, resolve_seed_alias
from .._spread import is_constant, zscore
from ..permutation import _count_at_least_as_extreme

from ._result import (
    JRSAResult,
    _make_exec_meta,
    _make_result,
    _result_summary,
    _result_plot,
    _result_save,
)
from ._backends import (
    _get_xp,
    _VALID_BACKENDS,
    _ACCELERATOR_BACKENDS,
    _get_backend,
    _to_backend,
    _ensure_np,
    _refuse_complex_input,
)
from ._metrics import (
    _pearson,
    _spearman,
    _kendall,
    _cosine,
    _rsa,
    _cka,
    _rv,
    _hsic,
    _distance_correlation,
    _mutual_information,
    _procrustes,
    _grangercausalitytests_compat,
    _granger,
    _granger_fit_common,
    _require_one_series,
    _require_paired_shape,
    _entropy,
    _transfer_entropy,
    _phase_slope,
    _OBSERVATION_AXIS_0_METRICS,
    _METRIC_DISPATCH,
)
from ._stages import (
    _prepare_inputs,
    _validate_inputs,
    _is_axis_index,
    _standardize_dimensions,
    _align_dimensions,
    ALIGN_MODES,
    REDUCTION_OPS,
    _reduce_one,
    _reduce_dimensions,
    _refuse_an_adim_the_resampling_ignores,
    _window_axis_name,
    _drop_reduced_observation_axis,
    _apply_preprocessing,
    _make_windows,
    _sliding_windows,
    _apply_lag,
    _metric_kwargs,
)
from ._inference import (
    NULL_SCHEMES,
    _require_null,
    _null_index,
    _check_null_axis,
    _permutation_test,
    _sliding_null,
    _family_wise_p,
    ALTERNATIVES,
    _UPPER_TAIL_PARAMETRIC_P,
    _require_alternative_exact,
    _one_sided_parametric_p,
    _p_from_null,
    _bootstrap,
    _CORRECTION_METHOD_MAP,
    _multiple_correction,
)


# ===========================================================================
# PUBLIC ENTRY POINT
# ===========================================================================

def jrsa(
    x1,
    x2=None,
    # tensor semantics
    adim=Default(-1),
    labels=None,
    align="none",
    reduction=None,
    # analysis
    metric="rsa",
    lag=0,
    window=None,
    sliding=False,
    step=None,
    # preprocessing
    normalize=False,
    standardize=False,
    detrend=False,
    nan_policy="omit",
    # statistics
    stats=True,
    permutations=1000,
    bootstrap=0,
    correction=Default("fdr_bh"),
    alpha=0.05,
    alternative="two-sided",
    null=None,
    block_len=None,
    # execution
    backend="auto",
    device="auto",
    n_jobs=1,
    batch_size=None,
    rng: RNGLike = Default(None),
    # output
    return_type="result",
    return_null=False,
    return_input=False,
    verbose=False,
    **kwargs,
) -> JRSAResult:
    """Unified representational similarity / cross-area analysis.

    Parameters
    ----------
    x1 : array-like
        First tensor: an ndarray or array-like, a scipy.sparse matrix (densified), a JAX
        array, or a torch tensor or CuPy array on any device (copied to the host). A masked
        array with a masked element raises.
    x2 : array-like or None
        Second tensor.  None → within-x1 analysis.
    adim : int | tuple | str | tuple[str]
        Aligned dimension(s). Default -1. It steers alignment, `reduction` (axes named
        here) and `window`; leaving it out differs from passing -1 only in the axis `window`
        applies to (see `window`). Nothing downstream follows it: the paired metrics pair samples
        and resample the last axis, the observation-axis metrics resample axis 0 (see
        `null`), and `lag` shifts the axis the metric treats as observations, comparing the
        overlap only. So an `adim` other than the default that does not name that axis
        raises ValueError when a permutation null, `bootstrap` or a nonzero `lag` is used:
        ``adim=0`` with pearson on a 2-D input would return the result of ``adim=-1``.
    labels : list[str] or None
        Semantic axis names, e.g. ["area", "channel", "trial", "time"].
    align : str
        Alignment algorithm: auto | none | downsample | upsample |
        interpolate | nearest | linear | cubic | dtw. Any other value raises ValueError,
        also when the lengths already agree and nothing is resampled.
    reduction : dict or None
        Dimension reductions, e.g. {"trial": "mean"}. The operation is one of
        mean | median | sum | max | min; anything else raises rather than defaulting.
        Each key names an axis of `adim`: a label, ``"axis_<d>"`` for an unlabelled int
        `d` of a tuple (``adim=(-3, -2)`` gives ``"axis_-3"`` and ``"axis_-2"``), or
        ``"aligned"`` for a single int. Any other key raises.
        A reduced axis stays at length 1, except axis 0 for rsa, cka, rv, hsic,
        distance_correlation and procrustes: that axis is removed, so averaging the trials
        of a (trials, conditions, units) input compares conditions, as ``x.mean(0)`` would.
        `lag`, the null and `window` then number the axes of the reduced input, and a
        `window` on the removed axis raises. `result.axes` keeps the input's numbering.
        ``nan_policy='omit'`` acts on the input's axis 0 (the trials) before the reduction:
        a NaN drops its whole trial, so the result differs from ``nanmean`` over trials, and
        a condition that is NaN in every trial leaves no trial and raises. `bootstrap`, like
        the null, resamples the reduced input's axis 0 (the conditions).
    metric : str
        Similarity metric.  One of: pearson, spearman, kendall, cosine,
        rsa, cka, rv, hsic, distance_correlation, mutual_information,
        procrustes, granger_ssr_ftest, transfer_entropy_histogram_nats, phase_slope.
        The SSR F-test and histogram TE metrics are distinct from connectivity
        ``granger`` and ``transfer_entropy``.
        Direction of the directed metrics: ``granger_ssr_ftest`` and
        ``transfer_entropy_histogram_nats`` measure x2 -> x1 (how much x2's past predicts
        x1), the reverse of ``jnwb.granger(X, Y).x_to_y``; ``phase_slope`` is positive
        when x1 leads x2, as ``jnwb.phase_slope_index(x, y).x_to_y`` is when x leads y.
    lag : int | tuple | array-like
        Temporal lag(s) in samples. A lag of l pairs x1[t] with x2[t - l] along the axis the
        metric treats as observations, whatever `adim` names: the last axis for the paired
        metrics, axis 0 for rsa, cka, rv, hsic, distance_correlation and procrustes (the axes
        of `null`). Only the overlap is compared, so each lag drops |l| samples, and the
        null and bootstrap act on that shortened series; `execution['n_overlap']` records
        the samples used (a list for several lags). |l| must be below the axis length. The
        lag used to be circular, which paired each series' end with its start.
    window : tuple | int or None
        Analysis window as **sample indices** along the aligned axis: ``(start, stop)``,
        half-open, with negative values counted from the end as in Python slicing, or an
        integer width centred on the axis. This is not a time -- `jrsa` takes no sampling
        rate and cannot convert one. The docstring used to read "e.g. (-500, 500) ms",
        which on a 6-sample axis clamped to the whole axis and returned the unwindowed
        answer with no warning. When `adim` is not passed, `window` applies to the
        observations, the axis `lag` and the null act on: the last axis for the paired
        metrics, and axis 0 for rsa, cka, rv, hsic, distance_correlation and procrustes, so ``jrsa(x, y, metric='cka',
        window=(0, 20))`` on (200, 40) input keeps 20 of the 200 observations and all 40
        features. A passed `adim` names the axis instead: ``adim=-1`` windows the features
        of those six metrics, as the default did before this release. With ``sliding=True``,
        `window` is the width of each window, an int; see `sliding`.
    sliding : bool
        ``False`` analyses one window per call. ``True`` analyses every window in one call:
        `window` is the width and `step` the stride, in samples along the aligned axis.
        Windows start at 0, `step`, 2 `step`, ... while ``start + window <= n``. Each output
        holds one entry per window along axis 0: `value`, `statistic`, `effect`, `p` and `df`.
        `p` is the window's raw permutation p and `q` its family-wise p (see `correction`).
        One label shuffle per permutation serves every window, and each window's null uses only
        its own samples, so the raw p of window k equals that of a single-window call with the
        same `rng`. The null is the maximum statistic over windows (the minimum for
        ``alternative='less'``). ``execution['windows']`` lists the windows. The permutation
        null is required: `stats` true and `permutations` above 0. `lag` takes one value, and
        `bootstrap` is 0.
    step : int or None
        Stride in samples for ``sliding=True``, which requires it: there is no default. Any
        other use raises ValueError.
    normalize : bool
        Normalise each input to [0, 1].
    standardize : bool
        Z-score each input along the last axis; a constant row becomes 0.
    detrend : bool
        Linear-detrend each input.
    nan_policy : str
        omit | raise | propagate. ``'omit'`` drops every observation that is NaN anywhere:
        a sample of the last axis for the paired metrics, a row of axis 0 for rsa, cka, rv,
        hsic, distance_correlation and procrustes (the axes of `null`). An input with no
        observations left raises ValueError for every metric.
    stats : bool
        Compute inferential statistics.
    permutations : int
        Permutation count for null distribution.
    bootstrap : int
        Bootstrap iterations for confidence intervals. The bootstrap resamples single
        samples of the permuted axis (see `null`). For the paired metrics, ``bootstrap > 0``
        raises unless ``null='iid'`` is named, declaring the samples exchangeable: on
        autocorrelated data single-sample resampling undercovers, and on independent AR(1)
        pairs with coefficient 0.9 the 95% interval of pearson covered 0 for 0.475 of pairs.
        No block bootstrap is implemented.
    correction : str
        Multiple-comparison correction: none | bonferroni | holm |
        holm-sidak | fdr_bh | fdr_by.
        Any other value raises `ValueError`; there is no fallback. This list used to end
        "| cluster | maxT", neither of which was ever implemented -- both raised -- so the
        docstring advertised two methods a caller could not use. The default is ``'fdr_bh'``,
        or ``'max_statistic'`` with ``sliding=True``, the family-wise p over the windows, which
        ``sliding=True`` takes as its only value. ``'max_statistic'`` needs ``sliding=True``.
    alpha : float
        Significance threshold for the multiple-comparison correction. It does not set
        the width of `ci`, which is a fixed 95% percentile bootstrap interval.
    alternative : str
        two-sided | greater | less; anything else raises before any computation. It sets
        the tail of `p`. With a permutation null (`stats=True`, `permutations > 0`) the tail
        is counted on the null; two-sided is twice the smaller tail's p, capped at 1, so a
        non-negative metric gets its lower tail too. Without a null, `p` is the metric's
        parametric p, which is two-sided; a one-sided alternative halves it when `value`
        lies on the requested
        side and gives ``1 - p/2`` otherwise. The `granger_ssr_ftest` parametric p is an
        upper-tail F-test of a non-negative F, which has no side to halve on, so that metric
        raises for a one-sided alternative without a permutation null.
    null : {None, 'circular_shift', 'block', 'iid'}
        How each permutation resamples x2 along the permuted axis; anything else raises.
        The permuted axis is the last axis for the paired metrics -- pearson, spearman,
        kendall, cosine, mutual_information, granger_ssr_ftest,
        transfer_entropy_histogram_nats and phase_slope -- and axis 0, the observations, for
        rsa, cka, rv, hsic, distance_correlation and procrustes. The last axis is the
        aligned axis only at the default ``adim=-1``: for the paired metrics the null and
        `lag` act on axis -1 whatever `adim` names, so put time last. Another `adim` that
        does not name the permuted axis raises ValueError (see `adim`).

        - ``'circular_shift'`` rotates x2 by a shift drawn uniformly from 0 to n - 1, the
          same shift for every row. Each series keeps its autocorrelation, so the null
          holds for autocorrelated time series. There are only n distinct shifts, so p
          cannot fall much below ``1/n``.
        - ``'block'`` cuts the axis into consecutive blocks of `block_len` samples (the last
          may be shorter) and permutes their order. `block_len` should span several
          autocorrelation times: on independent AR(1) series with coefficient 0.9 (200
          samples), ``block_len=20`` rejected at p <= 0.05 for 0.30 of pairs with cka and
          ``block_len=50`` for 0.062.
        - ``'iid'`` permutes single samples, which is exchangeable only when the samples
          are independent. On a time axis it must be named: on two independent AR(1)
          series with coefficient 0.9 it rejects at p <= 0.05 about half the time.
        - ``None`` (default) is ``'circular_shift'`` for the paired metrics. The
          observation-axis metrics have no default: forming a null for them without naming
          `null` raises ValueError, because whether their rows are exchangeable depends on
          what the rows are. Name ``'iid'`` for exchangeable conditions or observations and
          ``'circular_shift'`` when axis 0 is time, where the i.i.d. row permutation is
          invalid -- cka and rv rejected every one of 40 independent AR(1) pairs at
          p <= 0.05. ``'block'`` is not calibrated for these metrics (see above).

        ``execution['null']`` records the scheme that ran, or None when no permutation null
        was formed. Before 0.2.6.1 every metric used ``'iid'``.
    block_len : int or None
        Block length in samples for ``null='block'``, where it is required: the block has
        to span the autocorrelation of the data, which jrsa does not estimate. At least two
        blocks must fit on the permuted axis. Passing it with any other `null` raises.
        ``execution['null_block_len']`` records it.
    backend : str
        auto | numpy | scipy | jax | torch | cupy. Validated and recorded for API
        compatibility; every input is converted to NumPy whatever this names, so it does
        not change which inputs are accepted, where the arithmetic runs or what it returns.
        'cupy', 'jax' and 'torch' emit a RuntimeWarning saying so.
    device : str
        'cpu', 'cuda' or 'metal', validated by the same `resolve_device` the rest of the
        package uses -- an unknown name raises, and 'cuda' or 'metal' warns that jrsa
        computes on the CPU. `execution['device']` records the resolved device.
    n_jobs : int
        CPU workers. Default 1 (serial), the same default as everywhere else in the
        package; -1 means all cores. Opt in only when the serial work is large enough
        to repay the first parallel call, which costs several seconds because every
        worker imports this package before it can unpickle the callable. Measured one
        call per interpreter on a contended machine, `jrsa(x1, x2)` on a 40x6 input with
        the default 1000 permutations was 10x to 24x slower with `n_jobs=-1` than
        serial across repeated runs; the absolute seconds moved with the contention, the
        ordering did not. It starts to pay at roughly five seconds of serial work -- a
        400x60 input with 10000 permutations ran 10.8 s serial against 5.6 s on all
        cores. `n_jobs` never changes a number.
    batch_size : int or None
        Accepted and recorded in `parameters`; nothing is chunked. jrsa evaluates each
        metric over the whole array in one pass, and the helper that used to chunk had no
        callers -- across batch_size None, 1, 4, 32 and 10000 the value, p-value and
        interval are identical. `execution['batch_size']` records what ran, which is
        always None, on the same rule as `backend` and `device`: `parameters` carries the
        request, `execution` carries what happened.
    random_state : int, numpy.random.Generator or None
        Random seed for reproducibility, for both the permutation null and the bootstrap.
        Any other type raises ``TypeError``.
        May also be passed as ``seed``, the spelling used by the rest of the package;
        passing both is an error. Leaving it None seeds from OS entropy, so the p-value
        and confidence interval will differ between runs on identical input.
    return_type : str
        result | dict | matrix | value.
    return_null : bool
        Attach null distributions to result.
    return_input : bool
        Attach aligned inputs to result (useful for debugging).
    verbose : bool
        Print progress.
    **kwargs
        Metric-specific keyword arguments: ``rdm_metric`` for ``'rsa'``, ``kernel`` for
        ``'cka'`` (``'linear'`` only), ``sigma`` for ``'hsic'``, ``bins`` for
        ``'mutual_information'`` and ``'transfer_entropy_histogram_nats'``, ``max_lag`` for
        ``'granger_ssr_ftest'``, and ``fs``, ``nperseg``, ``noverlap``, ``bands`` and
        ``jackknife`` for ``'phase_slope'``. A keyword the chosen metric does not declare
        raises TypeError rather than being silently ignored. The histogram TE conditions on
        one past sample of each series and takes no history length. ``granger_ssr_ftest``,
        ``phase_slope`` and ``transfer_entropy_histogram_nats`` take one series per input:
        a multi-row input raises ValueError.

    Returns
    -------
    JRSAResult
        Rich result object with .summary(), .plot(), .save().

    Raises
    ------
    ImportError
        If ``align='dtw'`` without ``dtw-python`` installed, or if a non-Bonferroni
        ``correction`` is requested when ``statsmodels`` cannot be imported.
    NotImplementedError
        If ``align='dtw'`` is passed (reserved for a future alignment path).
    TypeError
        If ``rng`` (or ``random_state`` / ``seed``) is invalid, if ``x1`` or ``x2`` is
        complex, or if metric-specific ``**kwargs`` are unsupported.
    ValueError
        If inputs, dimensions, alignment, reduction, windowing, sliding, preprocessing,
        metric, lag, resampling/null, correction, alternative, backend, device, or
        ``n_jobs`` arguments are invalid.

    References
    ----------
    Kriegeskorte, N., et al. (2008). Representational similarity analysis: connecting the
    branches of systems neuroscience. Front. Syst. Neurosci. doi:10.3389/neuro.06.004.2008
    (``metric='rsa'``) -- dissimilarity matrices of correlation distance ("Step 2"),
    compared by Spearman rank correlation ("Step 4").
    Gretton, A., et al. (2005). Measuring statistical dependence with Hilbert-Schmidt
    norms. Lecture Notes in Computer Science. doi:10.1007/11564089_7 (``metric='hsic'``)
    -- the empirical HSIC ``(m - 1)**-2 tr(KHLH)`` of Definition 2, eq. 9, with a Gaussian
    kernel of width ``sigma``.
    Kornblith, S., et al. (2019). Similarity of neural network representations revisited.
    arXiv:1905.00414. doi:10.48550/arXiv.1905.00414 (``metric='cka'``) -- linear CKA,
    ``||Y'X||_F**2 / (||X'X||_F ||Y'Y||_F)`` on column-centered inputs (Table 1).
    Robert, P., & Escoufier, Y. (1976). A unifying tool for linear multivariate statistical
    methods: the RV-coefficient. Appl. Stat. doi:10.2307/2347233 (``metric='rv'``) -- the
    RV coefficient. On column-centered data it equals linear CKA (Kornblith et al. 2019,
    section 3), and the two metrics return the same number.
    Szekely, G. J., Rizzo, M. L., & Bakirov, N. K. (2007). Measuring and testing
    dependence by correlation of distances. Ann. Stat. doi:10.1214/009053607000000505
    (``metric='distance_correlation'``) -- the empirical distance correlation of
    Definitions 4 and 5, eqs. 2.8-2.10. The paper sets it to 0 when an input is constant;
    this returns NaN there.
    """
    t0 = time.perf_counter()

    # --- rng alias ------------------------------------------------------------
    # Because jrsa forwards **kwargs to the metric, and every metric swallows **kwargs,
    # a misspelled seed used to be accepted in silence and leave the parameter at None --
    # an entropy-seeded, irreproducible permutation test that still returned a plausible
    # p. Four repeated calls with seed=0 gave p = 0.2736, 0.3333, 0.2637, 0.2935; with the
    # parameter actually set they give 0.2189 four times. So every accepted spelling is
    # popped explicitly here, and two that disagree raise.
    #
    # `rng` is the canonical package-wide spelling. An earlier repair declared `seed` the
    # package-wide spelling; that was true of 7 functions against 8 spelling it `rng`, and
    # the argument now accepts a Generator as well as an int, which `seed` would misname.
    _given = "rng"
    for _alias in ("random_state", "seed"):
        if _alias in kwargs:
            _was_unset = isinstance(rng, Default)
            rng = resolve_seed_alias(rng, kwargs.pop(_alias), alias_name=_alias,
                                     func_name="jrsa", canonical_name=_given)
            if _was_unset:
                _given = _alias
    random_state = resolve_seed_alias(rng, Default(None), alias_name="seed",
                                      func_name="jrsa")

    # Whether `adim` was passed decides the axis `window` applies to (see `window`).
    adim_given = not isinstance(adim, Default)
    if not adim_given:
        adim = adim.value
    # `correction` defaults to 'fdr_bh', or to 'max_statistic' with `sliding=True`.
    if isinstance(correction, Default):
        correction = "max_statistic" if sliding else correction.value
    permutation_p = _check_test_options(
        align, alternative, null, block_len, metric, stats, permutations
    )
    if align != "none":
        warnings.warn(
            "`jrsa(..., align=...)` alignment modes are deprecated and will be removed in 0.3.0; "
            "align arrays before calling `jrsa`.",
            DeprecationWarning,
            stacklevel=2,
        )
    _check_sliding_options(
        sliding, step, correction, stats, permutations, permutation_p, lag, bootstrap
    )

    # --- collect parameter snapshot -------------------------------------------
    params = dict(
        adim=adim, labels=labels, align=align,
        reduction=reduction, metric=metric, lag=lag, window=window,
        sliding=sliding, step=step, normalize=normalize, standardize=standardize,
        detrend=detrend, nan_policy=nan_policy, stats=stats,
        permutations=permutations, bootstrap=bootstrap, correction=correction,
        alpha=alpha, alternative=alternative, null=null, block_len=block_len,
        backend=backend, device=device,
        n_jobs=n_jobs, batch_size=batch_size, random_state=random_state,
        return_type=return_type, return_null=return_null,
        return_input=return_input, verbose=verbose, **kwargs,
    )

    # --- pipeline -------------------------------------------------------------
    rng = resolve_rng(random_state, func_name="jrsa")
    resolved_device = _resolve_jrsa_device(device)
    # `_get_backend` stays in this frame: its warning's stacklevel counts jrsa's own frame.
    bk = _get_backend(backend, resolved_device)

    _refuse_complex_input("x1", x1)
    _refuse_complex_input("x2", x2)
    x1, x2 = _prepare_inputs(x1, x2, bk)
    x1, x2 = _validate_inputs(x1, x2, nan_policy, metric)
    x1, x2, axis_map = _standardize_dimensions(x1, x2, adim, labels)
    ndim_in = x1.ndim
    x1, x2, aligned_axes = _align_dimensions(
        x1, x2, axis_map, align, verbose
    )
    x1, x2, window_axes = _reduce_and_window_axes(
        x1, x2, axis_map, reduction, window, metric, adim_given
    )
    x1, x2 = _apply_preprocessing(x1, x2, normalize, standardize, detrend)
    if sliding:
        x1_wins, x2_wins, windows = _sliding_windows(x1, x2, window_axes, window, step)
    else:
        x1, x2, windows = _make_windows(x1, x2, window_axes, window, sliding)
    # --- dispatch metric ------------------------------------------------------
    metric_key, metric_fn = _dispatch_metric(metric, kwargs)

    # Shuffle the axis the metric actually treats as observations. See
    # _OBSERVATION_AXIS_0_METRICS: for those, axis=-1 is the feature axis and shuffling it
    # is a no-op, which collapsed the null to a point mass and returned p = 1.0 always.
    perm_axis = 0 if metric_key in _OBSERVATION_AXIS_0_METRICS else -1
    null_scheme = _check_resampling(
        x1, metric, adim, axis_map, ndim_in, perm_axis, sliding, window_axes,
        permutation_p, null, bootstrap, lag,
    )

    if verbose:
        print(f"[jrsa] computing {metric!r} …")

    # --- temporal lag iteration -----------------------------------------------
    # np.ndim, not isinstance(int): a NumPy integer or 0-d array is one lag.
    lags = [lag] if np.ndim(lag) == 0 else list(np.asarray(lag).ravel())
    xp = _get_xp(x1)
    if sliding:
        (value, statistic, effect, p_raw, df, null_dist, ci, q_corrected) = _fit_sliding(
            x1_wins, x2_wins, axis_map, lag, metric_fn, permutations, rng, perm_axis, n_jobs,
            null_scheme, block_len, alternative, kwargs, xp,
        )
    elif len(lags) <= 1:
        (value, statistic, effect, p_raw, df, null_dist, ci, q_corrected) = _fit_single_lag(
            x1, x2, axis_map, lag, metric_fn, permutation_p, stats, permutations, rng,
            perm_axis, n_jobs, null_scheme, block_len, bootstrap, alternative, correction,
            alpha, kwargs,
        )
    else:
        (value, statistic, effect, p_raw, df, null_dist, ci, q_corrected) = _fit_lags(
            x1, x2, axis_map, lags, metric_fn, permutation_p, stats, permutations, rng,
            perm_axis, n_jobs, null_scheme, block_len, bootstrap, alternative, correction,
            alpha, kwargs, xp,
        )

    # --- build result ---------------------------------------------------------
    exec_meta = _execution_record(
        bk, resolved_device, t0, random_state, null_scheme, permutation_p, block_len,
        null_dist, x1, x2, perm_axis, lags, sliding, windows,
    )
    if metric_key == "granger_ssr_ftest" and len(lags) <= 1 and not sliding and np.isfinite(np.asarray(value)).all():
        a_g, b_g = _apply_lag(x1, x2, axis_map, lag, axis=perm_axis)
        a_g_1d = np.asarray(a_g, dtype=float).ravel()
        b_g_1d = np.asarray(b_g if b_g is not None else a_g, dtype=float).ravel()
        max_l = int(kwargs.get("max_lag", 5))
        if (
            max_l >= 1
            and a_g_1d.size == b_g_1d.size
            and a_g_1d.size > max_l + 2
            and np.isfinite(a_g_1d).all()
            and np.isfinite(b_g_1d).all()
        ):
            try:
                b_lag, _, _, _ = _granger_fit_common(a_g_1d, b_g_1d, max_l)
                exec_meta["best_lag"] = int(b_lag)
                exec_meta["df_num"] = int(b_lag)
            except ImportError:
                pass

    result = _make_result(
        value=value,
        statistic=statistic,
        effect=effect,
        p=p_raw,
        q=q_corrected,
        df=df,
        ci=ci,
        metric=metric,
        axes=tuple(axis_map.values()),
        aligned_axes=aligned_axes,
        labels=labels,
        parameters=params,
        null_distribution=null_dist if return_null else None,
        aligned_x1=x1 if return_input else None,
        aligned_x2=x2 if return_input else None,
        execution=exec_meta,
    )

    # --- return_type conversion -----------------------------------------------
    return _return_as(result, return_type)


# ===========================================================================
# PRIVATE – the steps of `jrsa`, split out for size. Each keeps its statements in their
# order. A warning raised here counts one more frame than it did inside `jrsa`, so its
# stacklevel is raised by one to keep the location it reported before the split. The
# device='cuda' warning (stacklevel 4 here, 3 before) reports the caller's caller, as it
# did before the split; that off-by-one predates it and is kept.
# ===========================================================================

def _check_test_options(align, alternative, null, block_len, metric, stats, permutations):
    """Refuse the options checked before any data is touched; return whether a null is formed."""
    # `_align_dimensions` resamples only an axis whose lengths differ, so an unknown `align`
    # on equal lengths reached no check and ran while `parameters['align']` echoed it.
    if align not in ALIGN_MODES + ("none", "dtw"):
        raise ValueError(
            f"jrsa: unrecognized align {align!r}. Valid options: "
            f"{list(ALIGN_MODES + ('none', 'dtw'))}."
        )

    # The tail applies to the parametric p as well as the permutation one, so it is checked
    # here rather than only where a permutation null is formed.
    _require_alternative_exact(alternative)
    _require_null(null, block_len)
    permutation_p = bool(stats and permutations > 0)
    if (alternative != "two-sided" and not permutation_p
            and str(metric).lower() in _UPPER_TAIL_PARAMETRIC_P):
        raise ValueError(
            f"jrsa: alternative={alternative!r} needs a one-sided p, and metric {metric!r} "
            "reports an upper-tail F-test p. F is non-negative and has no side, so the "
            "one-sided p cannot be formed by halving, as it is for a signed statistic. Use "
            "alternative='two-sided', or a permutation null (stats=True, permutations > 0)."
        )
    return permutation_p


def _check_sliding_options(sliding, step, correction, stats, permutations, permutation_p,
                           lag, bootstrap):
    """Refuse the `sliding`, `step` and `correction` combinations that cannot be formed."""
    if sliding:
        if str(correction).lower() != "max_statistic":
            raise ValueError(
                "jrsa: sliding=True takes correction='max_statistic', the family-wise p over the "
                f"windows; got correction={correction!r}."
            )
        if not permutation_p:
            raise ValueError(
                "jrsa: sliding=True needs a permutation null (stats=True, permutations > 0), "
                f"since the family-wise p is taken over it; got stats={stats!r}, "
                f"permutations={permutations!r}."
            )
        if np.size(lag) > 1:
            raise ValueError(
                "jrsa: sliding=True takes one lag or none, applied inside each window; "
                f"got lag={lag!r}."
            )
        if bootstrap > 0:
            raise ValueError(
                f"jrsa: sliding=True does not take bootstrap > 0; got bootstrap={bootstrap!r}."
            )
    elif step is not None:
        raise ValueError(f"jrsa: step={step!r} applies only to sliding=True; got sliding=False.")
    elif str(correction).lower() == "max_statistic":
        raise ValueError("jrsa: correction='max_statistic' needs sliding=True; got sliding=False.")


def _resolve_jrsa_device(device):
    """Resolve `device` for jrsa. A CUDA request is announced and the CPU computes it."""
    # `device` used to be recorded verbatim, so `device='bogus_device'` ran and was
    # reported as the device, while all 15 `resolve_device` sites raise for the same
    # string. Routing it here makes jrsa refuse an unknown device like every other
    # function -- and tells us what actually runs, which is the CPU: every metric calls
    # `_ensure_np` on its first line, so an upload to cupy/torch/jax is converted straight
    # back and the computation is NumPy either way. `execution` now says so.
    resolved_device = resolve_device(
        None if str(device).strip().lower() == "auto" else device,
        context="jrsa", prefer="cupy", stacklevel=4,
    )
    if resolved_device == CUDA:
        # The resolver found a GPU, but jrsa will not use it: every metric calls
        # `_ensure_np` first. Saying so is the point -- `execution` used to record
        # `device: 'cuda'` for arithmetic that ran on the CPU.
        warnings.warn(
            "jrsa: device='cuda' was requested, but every jrsa metric computes in NumPy "
            "on the CPU. The result is unchanged and execution['device'] records 'cpu'.",
            RuntimeWarning,
            stacklevel=4,
        )
        resolved_device = CPU
    return resolved_device


def _reduce_and_window_axes(x1, x2, axis_map, reduction, window, metric, adim_given):
    """Apply `reduction`; return the arrays and the axes that `window` and the null act on."""
    window_axes = axis_map
    if reduction is not None:
        x1, x2 = _reduce_dimensions(x1, x2, axis_map, reduction)
        if str(metric).lower() in _OBSERVATION_AXIS_0_METRICS:
            x1, x2, window_axes = _drop_reduced_observation_axis(
                x1, x2, axis_map, reduction, window, metric
            )
    if not adim_given and str(metric).lower() in _OBSERVATION_AXIS_0_METRICS:
        # INTENTIONAL BREAK (0.2.10): at the default `adim`, `window` cut the last axis,
        # the features of these metrics, while `lag` and the null acted on the
        # observations; it now cuts the observations.
        window_axes = {"observations": 0}
    return x1, x2, window_axes


def _dispatch_metric(metric, kwargs):
    """Return ``(metric_key, metric_fn)``; refuse a legacy name, an unknown metric, an option."""
    _LEGACY_JRSA_METRIC_NAMES = {
        "granger": "granger_ssr_ftest",
        "transfer_entropy": "transfer_entropy_histogram_nats",
    }
    metric_key = metric.lower()
    if metric_key in _LEGACY_JRSA_METRIC_NAMES:
        raise ValueError(
            f"jrsa metric '{metric}' was renamed to "
            f"'{_LEGACY_JRSA_METRIC_NAMES[metric_key]}' to reflect the actual estimand; "
            "connectivity.granger and connectivity.transfer_entropy are distinct "
            "directed estimators."
        )
    metric_fn = _METRIC_DISPATCH.get(metric_key)
    if metric_fn is None:
        raise ValueError(
            f"Unknown metric '{metric}'. "
            f"Choose from: {sorted(_METRIC_DISPATCH)}"
        )

    # Any remaining kwargs are forwarded to the metric, which swallows **kwargs and so
    # cannot reject a typo itself. Validate here instead: a misspelled metric option used
    # to be dropped in silence, and the caller got a default-parameter answer.
    _extra = set(kwargs) - _metric_kwargs(metric_fn)
    if _extra:
        _accepted = sorted(_metric_kwargs(metric_fn))
        raise TypeError(
            f"jrsa() got unexpected keyword argument(s) {sorted(_extra)} for "
            f"metric '{metric}'. That metric accepts: {_accepted or 'no extra options'}."
        )
    return metric_key, metric_fn


def _check_resampling(x1, metric, adim, axis_map, ndim_in, perm_axis, sliding, window_axes,
                      permutation_p, null, bootstrap, lag):
    """Refuse the axis, null and bootstrap combinations that cannot follow `adim`.

    Returns the null scheme that the permutation test and the bootstrap use.
    """
    _refuse_an_adim_the_resampling_ignores(
        metric, adim, axis_map, ndim_in, x1.ndim < ndim_in, perm_axis,
        permutation_p=permutation_p, bootstrap=bootstrap, lag=lag,
    )
    if sliding:
        window_ax = window_axes[_window_axis_name(window_axes)] % x1.ndim
        if window_ax != perm_axis % x1.ndim:
            raise ValueError(
                f"jrsa(adim={adim!r}): sliding=True cuts windows on axis {window_ax} but the null "
                f"permutes axis {perm_axis % x1.ndim}. One index of the window length serves every "
                "window, so both must be one axis: drop `adim`, or name the permuted axis in it."
            )
    # Paired metrics compare samples along the aligned axis, usually time, where single
    # samples are not exchangeable: an i.i.d. shuffle there rejected about half of
    # independent AR(1) pairs at phi = 0.9.
    if perm_axis == 0 and null is None and permutation_p:
        raise ValueError(
            f"jrsa(metric={metric!r}) needs a named null=: its permutation null resamples the "
            "rows of axis 0, and whether they are exchangeable depends on what they are. Name "
            "null='iid' when the rows are exchangeable conditions or observations, and "
            "null='circular_shift' when axis 0 is time: on independent AR(1) series the i.i.d. "
            "row permutation rejected every pair for cka and rv. null='block' is not "
            "calibrated for this metric: with block_len=20 it rejected cka at p <= 0.05 for "
            "0.30 of independent AR(1) pairs (coefficient 0.9, 200 samples). Without a "
            "permutation null (stats=False or permutations=0) no scheme is needed."
        )
    null_scheme = null if null is not None else "circular_shift"
    if bootstrap > 0 and perm_axis == -1 and null != "iid":
        raise ValueError(
            f"jrsa(metric={metric!r}): bootstrap resamples single samples of the last axis, "
            "which undercovers on autocorrelated data: on independent AR(1) pairs with "
            "coefficient 0.9 the 95% interval of pearson covered 0 for 0.475 of pairs. Name "
            "null='iid' to declare the samples exchangeable, or set bootstrap=0."
        )
    return null_scheme


def _stack_lags(lst, xp):
    """Stack one value per lag along axis 0; a ``None`` item becomes NaN."""
    # Helper to stack along axis=0 if components are arrays/tensors or numeric values
    if all(item is None for item in lst):
        return None
    # If items are numeric scalars or arrays, stack them
    first = next(item for item in lst if item is not None)
    if isinstance(first, (int, float, np.number)) or (hasattr(first, "ndim") and first.ndim == 0):
        return xp.array([float(item) if item is not None else np.nan for item in lst])
    # Filter None to prevent stack crash, although they should all be same shape
    return xp.stack([item if item is not None else xp.full_like(first, xp.nan) for item in lst],
                    axis=0)


def _multiple_p(p_raw, stats, correction, alpha):
    """The multiple-comparison correction of `p_raw`, or None when none is asked for."""
    if stats and p_raw is not None and correction.lower() != "none":
        return _multiple_correction(p_raw, correction, alpha)
    return None


def _fit_sliding(x1_wins, x2_wins, axis_map, lag, metric_fn, permutations, rng, perm_axis,
                 n_jobs, null_scheme, block_len, alternative, kwargs, xp):
    """Each window's statistic, the null shared by the windows, and the family-wise p."""
    # One window at a time, each lagged on its own samples; the null is shared by the windows.
    lagged = [_apply_lag(a, b, axis_map, lag, axis=perm_axis) for a, b in zip(x1_wins, x2_wins)]
    observed = [metric_fn(a, b, axis=-1, **kwargs) for a, b in lagged]
    null_dist = _sliding_null(lagged, metric_fn, permutations, rng, axis=perm_axis,
                              n_jobs=n_jobs, scheme=null_scheme, block_len=block_len, **kwargs)
    value_list = [out[0] for out in observed]
    value = _stack_lags(value_list, xp)
    statistic = _stack_lags([out[1] for out in observed], xp)
    effect = _stack_lags([out[2] for out in observed], xp)
    df = _stack_lags([out[4] for out in observed], xp)
    p_raw = _stack_lags([_p_from_null(v, null_dist[:, k], alternative)
                         for k, v in enumerate(value_list)], xp)
    q_corrected = _family_wise_p(value_list, null_dist, alternative)
    return value, statistic, effect, p_raw, df, null_dist, None, q_corrected


def _fit_single_lag(x1, x2, axis_map, lag, metric_fn, permutation_p, stats, permutations, rng,
                    perm_axis, n_jobs, null_scheme, block_len, bootstrap, alternative,
                    correction, alpha, kwargs):
    """One lag: the metric, then its permutation null and its bootstrap interval."""
    x1_lagged, x2_lagged = _apply_lag(x1, x2, axis_map, lag, axis=perm_axis)
    value, statistic, effect, p_raw, df = metric_fn(
        x1_lagged, x2_lagged, axis=-1, **kwargs
    )
    null_dist = None
    ci = None
    if not permutation_p:
        p_raw = _one_sided_parametric_p(value, p_raw, alternative)

    if permutation_p:
        null_dist = _permutation_test(
            x1_lagged, x2_lagged, metric_fn, permutations, rng, axis=perm_axis, n_jobs=n_jobs,
            scheme=null_scheme, block_len=block_len, **kwargs
        )
        # The permutation p wins whenever it was computed. `if p_raw is None` let the
        # metric's own cell-wise parametric p pre-empt it, so `rsa`, `pearson`,
        # `spearman`, `kendall`, `phase_slope` and `granger_ssr_ftest` returned a p that
        # did not move between permutations=10 and permutations=2000 -- it was
        # `rdm_similarity(v1, v2, "spearman")[1]`, which rsa.py:180 states "is not a
        # valid test of RDM relatedness". The valid null was computed and discarded.
        p_raw = _p_from_null(value, null_dist, alternative)

    if bootstrap > 0:
        # `perm_axis`, not -1. The observation axis is axis 0 for the six metrics in
        # `_OBSERVATION_AXIS_0_METRICS`; resampling axis -1 there bootstrapped the
        # *features*, so the interval answered "how much does this depend on which
        # columns I measured" instead of "on which observations I sampled".
        ci = _bootstrap(
            x1_lagged, x2_lagged, metric_fn, bootstrap, rng, axis=perm_axis,
            n_jobs=n_jobs, **kwargs
        )

    q_corrected = _multiple_p(p_raw, stats, correction, alpha)
    return value, statistic, effect, p_raw, df, null_dist, ci, q_corrected


def _fit_lags(x1, x2, axis_map, lags, metric_fn, permutation_p, stats, permutations, rng,
              perm_axis, n_jobs, null_scheme, block_len, bootstrap, alternative, correction,
              alpha, kwargs, xp):
    """One fit per lag, each on its own overlap; the results are stacked along axis 0."""
    val_list, stat_list, eff_list, p_list, df_list = [], [], [], [], []
    null_dist_list, ci_list = [], []
    for l in lags:
        x1_lagged, x2_lagged = _apply_lag(x1, x2, axis_map, l, axis=perm_axis)
        v, s, e, p, d = metric_fn(x1_lagged, x2_lagged, axis=-1, **kwargs)
        if not permutation_p:
            p = _one_sided_parametric_p(v, p, alternative)
        val_list.append(v)
        stat_list.append(s)
        eff_list.append(e)
        p_list.append(p)
        df_list.append(d)

        if permutation_p:
            nd = _permutation_test(
                x1_lagged, x2_lagged, metric_fn, permutations, rng, axis=perm_axis,
                n_jobs=n_jobs, scheme=null_scheme, block_len=block_len, **kwargs
            )
            # See the single-lag fit: the permutation p wins when it exists.
            p = _p_from_null(v, nd, alternative)
            p_list[-1] = p
            null_dist_list.append(nd)

        if bootstrap > 0:
            c_val = _bootstrap(
                x1_lagged, x2_lagged, metric_fn, bootstrap, rng, axis=perm_axis,
                n_jobs=n_jobs, **kwargs
            )
            ci_list.append(c_val)

    value = _stack_lags(val_list, xp)
    statistic = _stack_lags(stat_list, xp)
    effect = _stack_lags(eff_list, xp)
    p_raw = _stack_lags(p_list, xp)
    df = _stack_lags(df_list, xp)
    null_dist = _stack_lags(null_dist_list, xp) if null_dist_list else None
    ci = _stack_lags(ci_list, xp) if ci_list else None
    q_corrected = _multiple_p(p_raw, stats, correction, alpha)
    return value, statistic, effect, p_raw, df, null_dist, ci, q_corrected


def _execution_record(bk, resolved_device, t0, random_state, null_scheme, permutation_p,
                      block_len, null_dist, x1, x2, perm_axis, lags, sliding, windows):
    """The `execution` record: what ran, with the null and the overlap it used."""
    exec_meta = _make_exec_meta(bk, resolved_device, t0, random_state)
    exec_meta["null"] = null_scheme if permutation_p else None
    exec_meta["null_block_len"] = block_len if permutation_p and null_scheme == "block" else None
    if permutation_p:
        # NaN draws are left out of n. This counts them over every lag or window the null
        # was formed for.
        exec_meta["n_null_nan"] = int(np.count_nonzero(np.isnan(np.asarray(null_dist, dtype=float))))
    _n_axis = x1.shape[perm_axis]
    _overlap = [_n_axis - abs(int(l)) if x2 is not None else _n_axis for l in lags]
    exec_meta["n_overlap"] = _overlap[0] if len(lags) <= 1 else _overlap
    if sliding:
        width = windows[0][1] - windows[0][0]
        exec_meta["n_overlap"] = width - abs(int(lags[0])) if x2 is not None else width
        exec_meta["windows"] = windows
        exec_meta["correction"] = "max_statistic"
    return exec_meta


def _return_as(result, return_type):
    """The `return_type` view of `result`. An unknown name raises once the result exists."""
    if return_type == "result":
        return result
    elif return_type == "dict":
        return result.__dict__
    elif return_type == "matrix":
        return result.value
    elif return_type == "value":
        v = result.value
        return float(v) if v.size == 1 else v
    else:
        raise ValueError(f"Unknown return_type '{return_type}'")


# Public classes keep the module path they had before the split, so pickles and reprs
# that name it still resolve.
for _cls in (JRSAResult,):
    _cls.__module__ = __name__
del _cls


import sys as _sys
import types as _types


class _CallableJRSAModule(_types.ModuleType):
    __call__ = staticmethod(jrsa)


_this_mod = _sys.modules[__name__]
if not isinstance(_this_mod, _CallableJRSAModule):
    _this_mod.__class__ = _CallableJRSAModule
    _this_mod.__doc__ = jrsa.__doc__
del _this_mod
