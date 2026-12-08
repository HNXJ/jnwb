"""Network topology, the directed-estimator dispatcher and N-node directed networks."""

from __future__ import annotations

import warnings
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
import numpy as np
from .._bins import refuse_nonfinite_times
from .._parallel import parallel_map
from .._rng import resolve_rng, resolve_seed_alias
from .._units import _OMITTED, _check_signal_class
from ._common import DirectedResult
from ._granger import granger, granger_spectral
from ._psi import phase_slope_index
from ._transfer_entropy import transfer_entropy


def network_topology(
    adjacency_matrix: np.ndarray,
    threshold: float = 0.3,
) -> Dict[str, Union[float, int, List[int]]]:
    """
    Compute network graph metrics from a correlation or Granger causality matrix.

    The diagonal is ignored. An edge is an entry whose absolute value exceeds ``threshold``.
    A NaN or inf on the diagonal stays ignored; off the diagonal it is refused.

    Raises:
        TypeError: If ``adjacency_matrix`` is complex. Casting to float would keep the real
            part and drop the imaginary one; pass ``np.abs(matrix)`` for the magnitude, or
            the part you mean.
        ValueError: If ``adjacency_matrix`` is not square 2-D, an off-diagonal entry is NaN or
            Inf, or ``threshold`` is not finite. A NaN entry counted as "no edge", and a
            non-square matrix returned in- and out-degree lists of different lengths.
    """
    if np.iscomplexobj(adjacency_matrix):
        raise TypeError(
            "network_topology: adjacency_matrix is complex, and a float cast would drop its "
            "imaginary part. Pass np.abs(adjacency_matrix) to threshold the magnitude, or "
            "the real or imaginary part explicitly."
        )
    adjacency_matrix = np.asarray(adjacency_matrix, dtype=float)
    if adjacency_matrix.ndim != 2 or adjacency_matrix.shape[0] != adjacency_matrix.shape[1]:
        raise ValueError(
            f"network_topology: adjacency_matrix must be square 2-D, got shape {adjacency_matrix.shape}"
        )
    off_diagonal = ~np.eye(adjacency_matrix.shape[0], dtype=bool)
    if not np.all(np.isfinite(adjacency_matrix[off_diagonal])):
        raise ValueError("network_topology: adjacency_matrix has NaN or Inf off the diagonal")
    if not np.isfinite(threshold):
        raise ValueError(f"network_topology: threshold must be finite, got {threshold}")
    adj = np.abs(adjacency_matrix) > threshold
    np.fill_diagonal(adj, False)

    n_nodes = adj.shape[0]
    n_edges = int(adj.sum())
    possible_edges = n_nodes * (n_nodes - 1) if n_nodes > 1 else 1
    density = n_edges / possible_edges

    in_degrees = adj.sum(axis=0).tolist()
    out_degrees = adj.sum(axis=1).tolist()

    return {
        "n_nodes": n_nodes,
        "n_edges": n_edges,
        "density": float(density),
        "in_degrees": in_degrees,
        "out_degrees": out_degrees,
        "mean_degree": float(np.mean(in_degrees)),
    }


# ---------------------------------------------------------------------------
# Dispatcher and N-node networks
# ---------------------------------------------------------------------------

DIRECTED_METHODS = {
    "granger": granger,
    "gc": granger,
    "granger_spectral": granger_spectral,
    "sgc": granger_spectral,
    "psi": phase_slope_index,
    "phase_slope_index": phase_slope_index,
    "te": transfer_entropy,
    "transfer_entropy": transfer_entropy,
}


def directed_connectivity(X, Y, method: str = "granger", **kwargs) -> DirectedResult:
    """
    One entry point for every estimator in ``DIRECTED_METHODS``.

    Args:
        X, Y: any signal accepted by :func:`as_trials`
        method: ``'granger'``/``'gc'`` | ``'psi'``/``'phase_slope_index'`` |
            ``'te'``/``'transfer_entropy'``
        **kwargs: forwarded verbatim to the chosen estimator

    Example:
        >>> for m in ('granger', 'psi', 'te'):
        ...     r = directed_connectivity(v1, pfc, method=m, **({'fs': 1000.} if m == 'psi' else {}))

    Raises:
        ValueError: `method` is not a known directed method.
    """
    key = str(method).lower()
    if key not in DIRECTED_METHODS:
        raise ValueError(
            f"Unknown method={method!r}; choose from {sorted(set(DIRECTED_METHODS))}"
        )
    return DIRECTED_METHODS[key](X, Y, **kwargs)


def directed_network(
    signals,
    method: str = "granger",
    labels: Optional[Sequence[str]] = None,
    fdr: bool = True,
    fdr_method: str = "bh",
    n_jobs: int = 1,
    *,
    conditional: bool = False,
    signal_class: str = _OMITTED,
    **kwargs,
) -> Dict[str, Any]:
    """
    All-pairs directed connectivity over N nodes.

    Each edge is fitted on its pair alone unless ``conditional=True``, so a common driver or
    an indirect path through a third node appears as a direct edge. Only Granger conditions:
    with ``conditional=True`` each pair's fit carries every other node in ``Z`` (Geweke
    1984), so an edge is the influence not routed through any other recorded node. PSI,
    transfer entropy and spectral Granger stay pairwise, and ``conditional=True`` raises
    for them.

    Args:
        signals: ``{label: signal}`` dict, a list of signals, or a 3-D array
            ``(n_nodes, n_trials, n_times)`` / 2-D ``(n_nodes, n_times)``
        method: as in :func:`directed_connectivity`
        labels: node names (required only when ``signals`` is not a dict)
        fdr: Benjamini-Hochberg across the family of all N*(N-1) ordered pairs.
            The family is the whole matrix — correcting one cell in isolation
            would imply an undisclosed set. An estimator whose one p covers both
            directions (PSI, ``diagnostics['p_covers_both_directions']``) ran one test
            per pair: the family is then N*(N-1)/2, the upper triangle, and each q is
            written to both cells. ``fdr_family_size`` gives the count corrected.
        n_jobs: CPU workers for the pairs. Default 1 (serial); -1 uses every core.
            The result is identical for any n_jobs.
        conditional: condition each Granger pair on all other nodes (``method='granger'``
            only; ``Z`` must not be passed as well). Every pair then fits a VAR with
            ``n_nodes`` series, so it needs proportionally more samples.
        signal_class: ``'spikes'`` or ``'lfp'``, the class of every node; one class only, since
            spikes and LFP are never pooled. Omitted, the call warns ``FutureWarning``, here and
            from each pairwise estimator. It changes no number.
        **kwargs: forwarded to the estimator. ``rng`` (or ``seed``) gives every pair its own
            child seed, drawn in pair order before any worker starts: from
            ``default_rng(rng)`` for an int (the estimators' default 0 included), from the
            ``Generator`` itself for one. ``None`` lets each pair draw fresh OS entropy.
            ``pair_seeds`` records the seed each pair ran with.

    Returns:
        dict with ``matrix`` (``M[i, j]`` = influence of node i on node j;
        diagonal NaN), ``p_matrix``, ``q_matrix`` (NaN when ``fdr=False`` or no
        p-values), ``labels``, ``results`` (the full DirectedResult per ordered
        pair), ``pair_seeds`` (``{(label_i, label_j): seed}``, the ``rng`` that pair ran
        with; for ``rng=None`` the entropy the pair drew, or None when it drew none),
        ``conditional``, ``method``, and ``warnings``. With ``fdr=True`` and no pair returning a
        p-value (PSI with ``jackknife=False``, TE with ``n_surrogates=0``) a
        ``RuntimeWarning`` says so and ``warnings`` records it.

    References:
        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate. J. R.
        Stat. Soc. B. doi:10.1111/j.2517-6161.1995.tb02031.x -- the step-up procedure
        behind ``q_matrix`` (``fdr_method='bh'``).
        Benjamini, Y., & Yekutieli, D. (2001). The control of the false discovery rate in
        multiple testing under dependency. Ann. Stat. doi:10.1214/aos/1013699998
        -- ``fdr_method='by'``, valid under arbitrary dependence.
        Geweke, J. F. (1984). Measures of conditional linear dependence and feedback
        between time series. J. Am. Stat. Assoc. doi:10.1080/01621459.1984.10477110
        -- the conditional measure ``conditional=True`` fits for each pair.

    Raises:
        TypeError: If ``rng`` (or ``seed``) in ``**kwargs`` is not an int seed, a
            ``numpy.random.Generator``, or ``None``.
        ValueError: fewer than two signals are given; `labels` differs in length from the signals;
            `conditional=True` with a pairwise method; or `conditional=True` together with `Z`.
    """
    _check_signal_class("directed_network", signal_class, 1)
    if isinstance(signals, dict):
        labels = list(signals.keys())
        series = [signals[k] for k in labels]
    else:
        arr = signals
        if isinstance(arr, np.ndarray) and arr.ndim in (2, 3):
            series = [arr[i] for i in range(arr.shape[0])]
        else:
            series = list(arr)
        if labels is None:
            labels = [f"node{i}" for i in range(len(series))]
        labels = list(labels)
    n = len(series)
    if n < 2:
        raise ValueError(f"directed_network needs >= 2 nodes; got {n}")
    if len(labels) != n:
        raise ValueError(f"{len(labels)} labels for {n} signals")
    for _label, _s in zip(labels, series):
        refuse_nonfinite_times(_s, "directed_network", f"signals[{_label}]")

    matrix = np.full((n, n), np.nan)
    p_matrix = np.full((n, n), np.nan)
    results: Dict[Tuple[str, str], DirectedResult] = {}
    warnings_all: List[str] = []

    key = str(method).lower()
    if conditional:
        if key not in ("granger", "gc"):
            raise ValueError(
                f"directed_network(conditional=True) conditions Granger only; "
                f"method={method!r} is pairwise. Pass method='granger' or conditional=False."
            )
        if "Z" in kwargs:
            raise ValueError(
                "directed_network(conditional=True) conditions each pair on every other "
                "node; do not pass Z as well."
            )

    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    if "rng" in kwargs and "seed" in kwargs:
        # Both spellings of one argument: refuse a contradiction here, before the per-pair
        # seeds below would replace both with one value and hide it.
        resolve_seed_alias(kwargs["rng"], kwargs["seed"], alias_name="seed",
                           func_name="directed_network")
    rng_name = "rng" if "rng" in kwargs else "seed" if "seed" in kwargs else None
    given = kwargs[rng_name] if rng_name else 0
    # INTENTIONAL BREAK (0.2.10): an int rng, the estimators' default 0 included, reached
    # every pair unchanged, so all pairs drew the same surrogate stream. Each pair now gets
    # its own child seed. A Generator always did; it is drawn the same way as before, once
    # per pair in pair order before any worker starts, so the result is n_jobs-invariant.
    if given is None:
        pair_seeds: List[Optional[int]] = [None] * len(pairs)
    else:
        parent = resolve_rng(given, func_name="directed_network", name=rng_name or "rng")
        pair_seeds = [int(s) for s in parent.integers(0, 2**63 - 1, size=len(pairs))]
    base = {k: v for k, v in kwargs.items() if k not in ("rng", "seed")}
    pair_kwargs = []
    for (i, j), s in zip(pairs, pair_seeds):
        kw = {**base, "rng": s, "signal_class": signal_class}
        if conditional:
            others = [series[k] for k in range(n) if k not in (i, j)]
            kw["Z"] = others or None
        pair_kwargs.append(kw)
    def run_pair(job):
        with warnings.catch_warnings():
            if signal_class is _OMITTED:
                # directed_network warned once above; each pair's estimator would warn again,
                # in the parent at n_jobs=1 and unseen in a worker otherwise.
                warnings.filterwarnings(
                    "ignore", message=r"\w+: pass signal_class=", category=FutureWarning
                )
            return directed_connectivity(
                series[job[0][0]], series[job[0][1]], method=method, **job[1]
            )

    if (
        key in ("granger", "gc")
        and not conditional
        and n_jobs == 1
        and "Z" not in base
        and isinstance(base.get("order", 4), int)
        and not isinstance(base.get("order", 4), bool)
        and base.get("device", "cpu") == "cpu"
        and int(base.get("n_surrogates", 0)) == 0
    ):
        pair_results = _directed_network_granger_precomputed(series, pairs, pair_kwargs)
    else:
        pair_results = parallel_map(
            run_pair,
            list(zip(pairs, pair_kwargs)),
            n_jobs=n_jobs,
        )
    recorded_seeds: Dict[Tuple[str, str], Optional[int]] = {}
    # Cells (j, i) whose p is the same test as (i, j): PSI runs one lead test per pair.
    mirrored = np.zeros((n, n), dtype=bool)
    for (i, j), res, s in zip(pairs, pair_results, pair_seeds):
        if res.diagnostics.get("p_covers_both_directions"):
            mirrored[j, i] = True
        recorded_seeds[(labels[i], labels[j])] = (
            s if s is not None else res.params.get("surrogate_seed_entropy"))
        matrix[i, j] = res.x_to_y
        matrix[j, i] = res.y_to_x
        if res.p_x_to_y is not None:
            p_matrix[i, j] = res.p_x_to_y
        if res.p_y_to_x is not None:
            p_matrix[j, i] = res.p_y_to_x
        results[(labels[i], labels[j])] = res
        for w in res.diagnostics.get("warnings", []):
            tag = f"{labels[i]}<->{labels[j]}: {w}"
            if tag not in warnings_all:
                warnings_all.append(tag)

    q_matrix = np.full((n, n), np.nan)
    # The family is the set of off-diagonal p-values that actually reached
    # false_discovery_control, not every off-diagonal cell: an estimator that
    # returns no p-value (TE without surrogates) or a pair that failed leaves
    # NaN, and those cells are never corrected. A pair whose one p covers both
    # directions (PSI) enters once, through its (i, j) cell, and its q is mirrored
    # to (j, i): counting it twice doubled the family to N(N-1).
    fdr_family_size = 0
    if fdr:
        off = ~np.eye(n, dtype=bool)
        finite = off & ~mirrored & np.isfinite(p_matrix)
        fdr_family_size = int(finite.sum())
        if finite.any():
            from ..statistics._analysis import StatisticalAnalysis  # statistics loads lazily
            q_matrix[finite] = StatisticalAnalysis.fdr_correct(
                p_matrix[finite], method=fdr_method
            )
            q_matrix[mirrored] = q_matrix.T[mirrored]
        else:
            # An estimator run without its test (PSI with jackknife=False, TE with
            # n_surrogates=0) returns no p, and the all-NaN q_matrix read as "nothing passed".
            warnings_all.append("fdr_requested_but_no_pair_has_a_p_value")
            warnings.warn(
                f"directed_network(method={method!r}): fdr=True, but no pair returned a "
                "p-value, so q_matrix is all NaN. The estimator ran without its test; enable "
                "it (jackknife=True for PSI, n_surrogates > 0 for TE) or pass fdr=False.",
                RuntimeWarning,
                stacklevel=2,
            )

    return {
        "matrix": matrix,
        "p_matrix": p_matrix,
        "q_matrix": q_matrix,
        "labels": labels,
        "method": method,
        "n_nodes": n,
        "fdr_family_size": fdr_family_size,
        "results": results,
        "pair_seeds": recorded_seeds,
        "conditional": bool(conditional),
        "params": kwargs,
        "warnings": warnings_all,
    }


def _directed_network_granger_precomputed(
    series: List[Any],
    pairs: List[Tuple[int, int]],
    pair_kwargs: List[Dict[str, Any]],
) -> List[DirectedResult]:
    """Precompute per-node detrending, restricted VAR, lag matrix, and ADF once per node."""
    from ._granger import (
        _adf_pvalue,
        _fit_restricted_var,
        _granger_direction,
        _ljung_box_pvalue,
        _stack_lag_columns,
        granger as granger_fn,
    )
    from ._trials import _detrend_trials, as_trials
    from .._layout import require_trial_length

    kw0 = pair_kwargs[0]
    if any(k not in ("order", "ridge", "detrend", "rng", "signal_class", "device", "n_surrogates") for k in kw0):
        return [directed_connectivity(series[i], series[j], method="granger", **kw) for (i, j), kw in zip(pairs, pair_kwargs)]

    order = int(kw0.get("order", 4))
    ridge = float(kw0.get("ridge", 0.0))
    detrend = kw0.get("detrend", "demean")
    if order < 1 or not np.isfinite(ridge) or ridge < 0:
        return [granger_fn(series[i], series[j], **kw) for (i, j), kw in zip(pairs, pair_kwargs)]

    node_trials: List[np.ndarray] = []
    node_restr: List[Tuple[np.ndarray, np.ndarray, float, float]] = []
    node_lags: List[np.ndarray] = []
    node_adf: List[float] = []
    for s in series:
        arr = as_trials(s, time_axis=-1, name="X")
        require_trial_length(arr, order, "granger", history_name="order", time_axis=-1)
        arr_d = _detrend_trials(arr, detrend)
        node_trials.append(arr_d)
        restr = _fit_restricted_var(arr_d, [], order, ridge, "cpu")
        node_restr.append(restr)
        node_lags.append(_stack_lag_columns(arr_d, order))
        node_adf.append(_adf_pvalue(arr_d[0]))

    n_trials, n_times = node_trials[0].shape
    block = n_times - order
    nlags_lb = min(10, max(order * 2, 2))
    out: List[DirectedResult] = []
    for (i, j), kw in zip(pairs, pair_kwargs):
        if node_trials[i].shape != node_trials[j].shape:
            out.append(granger_fn(series[i], series[j], **kw))
            continue
        fit_xy = _granger_direction(
            node_trials[i], node_trials[j], [], order, ridge, "cpu",
            restricted=node_restr[j], src_lags=node_lags[i],
        )
        fit_yx = _granger_direction(
            node_trials[j], node_trials[i], [], order, ridge, "cpu",
            restricted=node_restr[i], src_lags=node_lags[j],
        )

        def _diag(adf_p: float, resid: np.ndarray) -> Dict[str, Any]:
            lb_p = _ljung_box_pvalue(resid[:block], nlags=nlags_lb)
            w = []
            if np.isnan(adf_p):
                w.append("stationarity_not_tested")
            elif adf_p > 0.05:
                w.append("possible_nonstationarity_adf_p>0.05")
            if np.isnan(lb_p):
                w.append("residual_whiteness_not_tested")
            elif lb_p < 0.05:
                w.append("residual_autocorrelation_ljung_box_p<0.05")
            return {
                "adf_pvalue": adf_p,
                "ljung_box_pvalue": lb_p,
                "warnings": w,
                "stationarity_ok": bool(not np.isnan(adf_p) and adf_p <= 0.05),
                "residual_whiteness_ok": bool(not np.isnan(lb_p) and lb_p >= 0.05),
            }

        diag_xy = _diag(node_adf[j], fit_xy["resid_u"])
        diag_yx = _diag(node_adf[i], fit_yx["resid_u"])
        warnings_all = list(dict.fromkeys(diag_xy["warnings"] + diag_yx["warnings"]))
        if fit_xy.get("degenerate") or fit_yx.get("degenerate"):
            warnings_all.append("degenerate_residual_variance_var_not_identifiable")
        seed = kw.get("rng", 0)
        out.append(
            DirectedResult(
                method="granger",
                x_to_y=fit_xy["gc"],
                y_to_x=fit_yx["gc"],
                net=fit_xy["gc"] - fit_yx["gc"],
                unit="log variance ratio",
                p_x_to_y=fit_xy["p_f"],
                p_y_to_x=fit_yx["p_f"],
                p_net=None,
                n_trials=n_trials,
                n_times=n_times,
                params={
                    "order_x_to_y": order,
                    "order_y_to_x": order,
                    "order_arg": order,
                    "criterion": None,
                    "max_lag": 8,
                    "order_cap": order,
                    "ridge": ridge,
                    "detrend": detrend,
                    "n_conditioning": 0,
                    "seed": None if isinstance(seed, np.random.Generator) else seed,
                    "surrogate_seed_entropy": None,
                    "surrogate_scheme": None,
                    "device_used": "cpu",
                },
                diagnostics={
                    "direction_x_to_y": diag_xy,
                    "direction_y_to_x": diag_yx,
                    "f_x_to_y": fit_xy["f_stat"],
                    "f_y_to_x": fit_yx["f_stat"],
                    "df_x_to_y": (fit_xy["df_num"], fit_xy["df_den"]),
                    "df_y_to_x": (fit_yx["df_num"], fit_yx["df_den"]),
                    "n_observations": fit_xy["n_obs"],
                    "surrogates": {"n_surrogates": 0},
                    "warnings": warnings_all,
                    "ok_for_interpretation": len(warnings_all) == 0,
                },
            )
        )
    return out
