"""
analyzers.py — Three Canonical Analyzer Objects (`TFRAnalyzer`, `UnitAnalyzer`, `PopulationAnalyzer`)

Changes vs. previous version:
  - Unified 7-band BANDS table (deprecated alias for CANONICAL_BANDS)
  - TFRAnalyzer.compare_conditions: vectorized ttest_ind (no per-location Python loop)
  - TFRAnalyzer.average_across_channels: hard error on channel-count mismatch (was silent wrong)
  - UnitAnalyzer.quality_metrics: np.histogram Fano factor (was Python window loop)
  - Legacy private ACG helper removed.
  - All public method signatures preserved.
"""

import logging
import warnings
from typing import Any, Literal, Optional, Dict, Tuple
import numpy as np
from ._backend import CPU, CUDA, resolve_device, torch_cuda_available, warn_device_fallback
from ._bins import (_count_tolerance, bin_edges, bins_within, check_bin_label, onset_locked_counts,
                    onset_locked_counts_right,
                    onset_window, refuse_nonfinite_times, whole_bin_count)
from ._rng import DEFAULT_SEED, RNGLike
from ._units import Default, REQUIRED, resolve_unit_alias
from .trajectory import _kept_components
import pandas as pd
from scipy import stats

from .statistics import StatisticalAnalysis
from .spiking import _count_fano
from .unit_quality import isi_cv, refractory_contamination
from .spectral import CANONICAL_BANDS

log = logging.getLogger(__name__)

_TFR_DEFAULT_BANDS: Dict[str, Tuple[float, float]] = {
    'delta': (1.0, 4.0),
    **CANONICAL_BANDS,
    'broadband': (1.0, 150.0),
}


class _DeprecatedTFRBands:
    """Descriptor emitting DeprecationWarning when TFRAnalyzer.BANDS is accessed."""

    def __get__(self, obj, objtype=None) -> Dict[str, Tuple[float, float]]:
        warnings.warn(
            "TFRAnalyzer.BANDS is deprecated and will be removed in 0.4.0; "
            "use jnwb.CANONICAL_BANDS (or pass band_defs= explicitly for 'delta'/'broadband').",
            DeprecationWarning,
            stacklevel=2,
        )
        return dict(_TFR_DEFAULT_BANDS)


class TFRAnalyzer:
    """
    Time-Frequency Representation Analysis.
    """

    BANDS = _DeprecatedTFRBands()

    @staticmethod
    def extract_band(
        tfr_data: np.ndarray,
        band: str,
        freqs_hz: np.ndarray = Default(None),
        freq_axis: int = 1,
        band_defs: Optional[Dict[str, Tuple[float, float]]] = None,
        *,
        freqs: Any = Default(None),
    ) -> np.ndarray:
        """
        Extract frequency band from TFR using explicit frequency coordinates.

        Args:
            tfr_data: TFR array with a frequency axis.
            band: Band name from `CANONICAL_BANDS` (or `'delta'` / `'broadband'`, e.g. 'alpha', 'theta').
            freqs_hz: 1D array of sampled frequency coordinates (Hz). Must match
                tfr_data.shape[freq_axis], be finite, and strictly increasing.
            freq_axis: Axis index for frequency dimension (default 1).
            band_defs: Optional custom band dictionary mapping band name to (f_min, f_max).
                None uses `CANONICAL_BANDS` plus `'delta'` and `'broadband'`; an empty dictionary is refused.
            freqs: Deprecated keyword-only alias for ``freqs_hz``.

        Returns:
            Extracted band power array with frequency dimension reduced via mean.

        Raises:
            TypeError: If ``freqs_hz`` (and its deprecated alias ``freqs``) is ``None``.
            ValueError: If band is unknown, band_defs is empty, freqs_hz is invalid (not 1D,
                length mismatch, non-finite, not strictly increasing), or if no sampled
                frequencies fall within the requested band.
        """
        freqs_hz = resolve_unit_alias(
            freqs_hz, freqs, canonical_name="freqs_hz", alias_name="freqs",
            func_name="TFRAnalyzer.extract_band",
        )
        if freqs_hz is None:
            raise TypeError(
                "TFRAnalyzer.extract_band requires freqs_hz (or deprecated alias freqs)."
            )
        if band_defs is not None and len(band_defs) == 0:
            raise ValueError("band_defs must not be empty; pass None for the default bands.")
        bands_table = band_defs if band_defs is not None else _TFR_DEFAULT_BANDS
        if band not in bands_table:
            raise ValueError(f"Unknown band '{band}'. Valid: {list(bands_table.keys())}")

        f_min, f_max = bands_table[band]

        freqs_arr = np.asarray(freqs_hz)
        if freqs_arr.ndim != 1:
            raise ValueError(f"freqs_hz must be a 1D array, got shape {freqs_arr.shape}")

        n_freq_bins = tfr_data.shape[freq_axis]
        if len(freqs_arr) != n_freq_bins:
            raise ValueError(
                f"freqs_hz length ({len(freqs_arr)}) must match tfr_data.shape[{freq_axis}] ({n_freq_bins})"
            )

        if not np.all(np.isfinite(freqs_arr)):
            raise ValueError("freqs_hz must contain only finite values (no NaN or Inf)")

        if len(freqs_arr) > 1 and not np.all(np.diff(freqs_arr) > 0):
            raise ValueError("freqs_hz must be strictly increasing")

        band_mask = (freqs_arr >= f_min) & (freqs_arr <= f_max)
        idx = np.where(band_mask)[0]
        if len(idx) == 0:
            raise ValueError(
                f"No sampled frequencies fall within requested band '{band}' ({f_min}-{f_max} Hz). "
                f"Available frequency range: [{freqs_arr[0]:.2f}, {freqs_arr[-1]:.2f}] Hz."
            )

        return np.take(tfr_data, idx, axis=freq_axis).mean(axis=freq_axis)

    @staticmethod
    def average_across_channels(band_power: np.ndarray,
                                layer_mask: Optional[Dict] = None) -> np.ndarray:
        """
        Average power across channels with optional layer preservation.

        Args:
            band_power: (channels, ...) array — any trailing dimensions
            layer_mask: Optional dict with 'superficial_mask' and 'deep_mask'
                        boolean arrays whose length must equal band_power.shape[0].

        Returns:
            Global average (shape: band_power.shape[1:]) if no layer_mask.
            Layer-stacked (shape: (2, *band_power.shape[1:])) if layer_mask given.

        Raises:
            ValueError: if layer_mask is provided but mask lengths mismatch channels.
        """
        if layer_mask is None:
            return band_power.mean(axis=0)

        n_channels = band_power.shape[0]
        sup_mask = np.asarray(layer_mask.get('superficial_mask', []), dtype=bool)
        deep_mask = np.asarray(layer_mask.get('deep_mask', []), dtype=bool)

        if len(sup_mask) != n_channels or len(deep_mask) != n_channels:
            raise ValueError(
                f"layer_mask length mismatch: band_power has {n_channels} channels, "
                f"but superficial_mask has {len(sup_mask)} and deep_mask has {len(deep_mask)}"
            )

        out_dtype = np.result_type(band_power.dtype, np.float64)
        sup_avg = band_power[sup_mask].mean(axis=0) if sup_mask.any() \
                  else np.full(band_power.shape[1:], np.nan, dtype=out_dtype)
        deep_avg = band_power[deep_mask].mean(axis=0) if deep_mask.any() \
                   else np.full(band_power.shape[1:], np.nan, dtype=out_dtype)

        return np.stack([sup_avg, deep_avg], axis=0)

    @staticmethod
    def trial_average(tfr_data: np.ndarray, epochs: pd.DataFrame = None) -> Dict:
        """
        Trial-average TFR power.

        Args:
            tfr_data: TFR array (channels × freq × time × trials)
            epochs: Optional DataFrame with trial information (unused; kept for API compat)

        Returns:
            {'mean', 'std', 'sem', 'n_trials'}
        """
        mean_tfr = np.mean(tfr_data, axis=-1)
        n_trials = tfr_data.shape[-1]
        if n_trials < 2:
            std_tfr = np.full(mean_tfr.shape, np.nan, dtype=float)
            sem_tfr = np.full(mean_tfr.shape, np.nan, dtype=float)
        else:
            std_tfr = np.std(tfr_data, axis=-1, ddof=1)
            sem_tfr = std_tfr / np.sqrt(n_trials)

        return {
            'mean':     mean_tfr,
            'std':      std_tfr,
            'sem':      sem_tfr,
            'n_trials': tfr_data.shape[-1],
        }

    @staticmethod
    def compare_conditions(tfr1: np.ndarray, tfr2: np.ndarray) -> Dict:
        """
        Compare power between two conditions with statistics.

        Vectorized: runs ttest_ind across all (ch × freq × time) locations at once
        instead of a Python loop, ≈ 100× faster for large arrays.

        One t-test per location with a finite p-value is a family of ``n_tests`` tests, so
        about 5% of them pass ``p < 0.05`` on null data. ``n_significant_uncorrected``
        counts those and ``fraction_significant_uncorrected`` divides by ``n_tests`` (NaN
        when no location has a p-value); ``n_significant_fdr`` counts locations whose
        Benjamini-Hochberg adjusted p-value (:func:`jnwb.fdr_correct` over the same family)
        is below 0.05. A location without a p-value, such as one constant in both
        conditions, is in none of these.

        Args:
            tfr1: TFR from condition 1 (ch × freq × time × trials1)
            tfr2: TFR from condition 2 (ch × freq × time × trials2)

        Returns:
            Dict with ``n_tests``, ``n_significant_uncorrected``,
            ``fraction_significant_uncorrected``, ``n_significant_fdr``, ``mean_diff``,
            ``p_values``, ``q_values`` (NaN where p is NaN), ``t_statistics`` and ``summary``.

        Raises:
            ValueError: If ``tfr1`` and ``tfr2`` differ in spatial shape
                (``ch × freq × time``).
        """
        if tfr1.shape[:-1] != tfr2.shape[:-1]:
            raise ValueError("TFR spatial shapes must match (ch × freq × time)")

        # Flatten spatial dims: (space, trials)
        t1 = tfr1.reshape(-1, tfr1.shape[-1])
        t2 = tfr2.reshape(-1, tfr2.shape[-1])

        # Vectorized independent t-test across all locations simultaneously
        t_stat, p_val = stats.ttest_ind(t1, t2, axis=1)

        # A constant location has no p-value and is not a test in the family, for the
        # count, the uncorrected fraction and the FDR correction alike.
        tested = np.isfinite(p_val)
        n_total = int(tested.sum())
        n_sig = int((p_val[tested] < 0.05).sum())
        q_val = np.full(p_val.shape, np.nan)
        q_val[tested] = StatisticalAnalysis.fdr_correct(p_val[tested])
        n_fdr = int((q_val < 0.05).sum())

        mean_diff = (
            float(np.mean(tfr1, dtype=np.float64) - np.mean(tfr2, dtype=np.float64))
            if tfr1.size > 0 and tfr2.size > 0
            else float('nan')
        )
        return {
            'n_tests':             n_total,
            'n_significant_uncorrected': n_sig,
            'fraction_significant_uncorrected': n_sig / n_total if n_total > 0 else float('nan'),
            'n_significant_fdr':   n_fdr,
            'mean_diff':           mean_diff,
            'p_values':            p_val,          # (space,) array
            'q_values':            q_val,
            't_statistics':        t_stat,
            'summary': (f"{n_sig} / {n_total} locations p < 0.05 uncorrected; "
                        f"{n_fdr} with Benjamini-Hochberg q < 0.05"),
        }

    @staticmethod
    def by_layer(tfr_data: np.ndarray, layer_bounds: Dict) -> Dict:
        """
        Spectrolaminar analysis: power by cortical layer.

        Args:
            tfr_data: TFR array (channels × freq × time × trials)
            layer_bounds: {'superficial': (start_ch, end_ch), 'deep': (start_ch, end_ch)}
                          OR {'superficial_mask': bool_array, 'deep_mask': bool_array}

        Returns:
            Dict {layer_name: trial_average_dict}
        """
        results = {}
        for layer_name, bounds in layer_bounds.items():
            if isinstance(bounds, tuple) and len(bounds) == 2:
                start_ch, end_ch = int(bounds[0]), int(bounds[1])
                layer_data = tfr_data[start_ch:end_ch]
            else:
                # Boolean mask
                mask = np.asarray(bounds, dtype=bool)
                layer_data = tfr_data[mask]
            results[layer_name] = TFRAnalyzer.trial_average(layer_data)
        return results

    @staticmethod
    def correlate_areas(
        tfr1: np.ndarray,
        tfr2: np.ndarray,
        freqs_hz: np.ndarray = Default(REQUIRED),
        band: str = 'alpha',
        freq_axis: int = 1,
        band_defs: Optional[Dict[str, Tuple[float, float]]] = None,
        *,
        freqs: Any = Default(REQUIRED),
    ) -> Dict:
        """
        Inter-area TFR correlation (Pearson r + Spearman rho via StatisticalAnalysis).

        Args:
            tfr1: TFR from area 1 (ch x freq x time x trials)
            tfr2: TFR from area 2
            freqs_hz: 1D array of frequency coordinates matching frequency axis
            band: Frequency band name (default 'alpha')
            freq_axis: Frequency dimension axis (default 1)
            band_defs: Optional custom band dictionary
            freqs: Deprecated keyword-only alias for ``freqs_hz``.

        Returns:
            Dict with correlation results and interpretation

        Raises:
            TypeError: If neither ``freqs_hz`` nor ``freqs`` is provided, or if it is ``None``.
            ValueError: If ``freqs_hz`` and ``freqs`` disagree, or if band extraction fails
                (unknown band, invalid ``band_defs`` or ``freqs_hz``, or no frequencies in band).
        """
        freqs_hz = resolve_unit_alias(
            freqs_hz, freqs, canonical_name="freqs_hz", alias_name="freqs",
            func_name="TFRAnalyzer.correlate_areas",
        )
        band1 = TFRAnalyzer.extract_band(tfr1, band, freqs_hz=freqs_hz, freq_axis=freq_axis, band_defs=band_defs)
        band2 = TFRAnalyzer.extract_band(tfr2, band, freqs_hz=freqs_hz, freq_axis=freq_axis, band_defs=band_defs)

        data1 = np.mean(band1, axis=(0, 1))  # (trials,)
        data2 = np.mean(band2, axis=(0, 1))

        return {
            'band':           band,
            'correlation':    StatisticalAnalysis.exploratory_correlate(data1, data2),
            'interpretation': 'Higher = stronger trial-by-trial correlation of band power between the two areas in this band',
        }


class UnitAnalyzer:
    """
    Single-Unit Spike Analysis.
    """

    @staticmethod
    def raster(spike_times: np.ndarray, trial_onsets: np.ndarray,
               window_ms: Tuple[float, float]) -> Dict:
        """
        Prepare spike raster aligned to trial onsets.

        Args:
            spike_times: Spike times in seconds
            trial_onsets: Trial start times in seconds
            window_ms: (pre_ms, post_ms) relative to onset.

        Returns:
            Dict with raster data for plotting

        Raises:
            ValueError: If a ``trial_onsets`` entry is not finite; the message names its index.
        """
        refuse_nonfinite_times(trial_onsets, "UnitAnalyzer.raster", "trial_onsets")
        win_sec = (window_ms[0] / 1000, window_ms[1] / 1000)
        raster_data = []
        # spike - onset in [pre, post], both edges inclusive (`onset_window`); each trial keeps
        # its spikes in input order.
        spike_times = np.asarray(spike_times)
        order = np.argsort(np.asarray(spike_times, dtype=float), axis=None, kind='stable')
        st = np.asarray(spike_times, dtype=float).ravel()[order]
        lo, hi = onset_window(st, trial_onsets, win_sec[0], win_sec[1], right_closed=True)
        for trial_idx, onset in enumerate(trial_onsets):
            raster_data.append({
                'trial':       trial_idx,
                'spike_times': spike_times.ravel()[np.sort(order[lo[trial_idx]:hi[trial_idx]])] - onset,
            })

        return {
            'raster':   raster_data,
            'n_trials': len(trial_onsets),
            'n_spikes': int(sum(len(r['spike_times']) for r in raster_data)),
            'window_ms': window_ms,
        }

    @staticmethod
    def psth(spike_times: np.ndarray, trial_onsets: np.ndarray,
             bin_ms: float = Default(10), *,
             window_ms: Tuple[float, float],
             bin_size_ms: Any = Default(10),
             label: Literal["center", "right"] = "center",
             rng: RNGLike = DEFAULT_SEED) -> Dict:
        """
        Peristimulus time histogram with bootstrap CI.

        Distinct from :func:`jnwb.viz.raster_psth`, which is not a redundant duplicate but a
        different contract: that function uses ``ddof=1`` SEM vs. this method's bootstrap CI,
        and a plain-tuple return there vs. this method's dict contract. Under ``"center"``
        both select spike - onset in ``[pre, post)``, as ``bin_spikes`` does. Prefer this method when you want a
        bootstrap CI or the dict contract (e.g. alongside :meth:`UnitAnalyzer.raster`); prefer
        ``jnwb.viz.raster_psth`` for a quick trial-averaged rate curve as a plain tuple. Both
        are retained deliberately.

        Args:
            spike_times: Spike times in seconds
            trial_onsets: Trial start times in seconds
            bin_ms: Bin size in milliseconds
            window_ms: (pre_ms, post_ms) relative to onset, keyword-only. Its span must be a
                whole number of ``bin_ms`` bins.
            bin_size_ms: Deprecated keyword-only alias for ``bin_ms``.
            label: ``"center"`` labels each bin at its midpoint. ``"right"`` counts a spike in
                (t - bin, t] and labels that bin at t, so a spike on the onset lands in the bin
                labelled 0.
            rng: An int seed, a ``numpy.random.Generator``, or ``None`` for fresh OS entropy,
                for the bootstrap interval. The default is the seed the interval always used,
                so a call without ``rng`` returns the same interval as before.

        Returns:
            Dict with PSTH, CI, statistics, and ``label``, the convention used.
            ``bin_centers_ms`` holds the bin centres in ms, as ``jnwb.viz.raster_psth`` returns
            them under ``"center"``, and each bin's right edge under ``"right"``. With no onsets
            there is no trial to
            average: ``psth``, ``sem`` and the ``bootstrap_ci`` values are NaN, ``n_trials`` is
            0, and NumPy and SciPy warn about the empty mean.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
            ValueError: If the span of ``window_ms`` is not a whole multiple of
                ``bin_ms``; the message names the nearest valid windows. Also if a
                ``trial_onsets`` entry is not finite; the message names its index.
        """
        check_bin_label(label, "UnitAnalyzer.psth")
        bin_ms = resolve_unit_alias(
            bin_ms, bin_size_ms, canonical_name="bin_ms", alias_name="bin_size_ms",
            func_name="UnitAnalyzer.psth",
        )
        refuse_nonfinite_times(trial_onsets, "UnitAnalyzer.psth", "trial_onsets")
        n_bins   = whole_bin_count(window_ms, bin_ms, "UnitAnalyzer.psth", "window_ms",
                                   width_param="bin_ms")
        win_sec  = (window_ms[0] / 1000, window_ms[1] / 1000)
        bin_sec  = bin_ms / 1000
        # start + k * bin in ms, then to seconds, as jnwb.viz.raster_psth builds them. A linspace
        # in seconds put an interior edge a float off, so a spike on that edge fell in the bin before.
        edges_s = bin_edges(window_ms[0], bin_ms, n_bins) / 1000

        # spike - onset in [pre, post), as `bin_spikes`, and every selected spike is counted
        # (`onset_locked_counts`). "right" selects (pre, post] for bins (t - w, t].
        if label == "right":
            trial_counts = onset_locked_counts_right(spike_times, trial_onsets, win_sec[0],
                                                     win_sec[1], edges_s, 1.0)
            bin_centers_ms = edges_s[1:] * 1000
        else:
            trial_counts = onset_locked_counts(spike_times, trial_onsets, win_sec[0], win_sec[1],
                                               edges_s, 1.0, right_closed=False)
            bin_centers_ms = (edges_s[:-1] + edges_s[1:]) / 2 * 1000
        trial_psths = trial_counts / bin_sec
        mean_psth = np.mean(trial_psths, axis=0)
        sem_psth  = stats.sem(trial_psths, axis=0)

        return {
            'psth':          mean_psth,
            'sem':           sem_psth,
            'bin_centers_ms': bin_centers_ms,
            'label':         label,
            'bin_size_ms':   bin_ms,
            'n_trials':      len(trial_onsets),
            'bootstrap_ci':  StatisticalAnalysis.bootstrap_ci(np.mean(trial_psths, axis=1),
                                                             rng=rng),
        }

    @staticmethod
    def autocorrelogram(spike_times: np.ndarray, max_lag_ms: float = 100,
                        bin_ms: float = Default(1), device: str = 'cpu',
                        *, bin_size_ms: Any = Default(1)) -> Dict:
        """
        Autocorrelogram of one spike train.

        Bins are ``bin_ms`` wide and centred on multiples of it. With ``n`` the number
        of whole bins in ``max_lag_ms``, the histogram spans ``±(n + 1/2) * bin_ms``,
        and ``acg`` holds the ``n`` positive-lag bins centred on ``lag_times_ms``,
        ``bin_ms * (1, ..., n)``.

        There is no refractory test here. The one this returned was inverted: it took the
        Poisson upper tail of the bin covering about 5.5 to 6.5 ms (centre about 6 ms), so an
        over-filled refractory bin read as a single unit and a clean one did not. Its keys
        ``refractory_period_violation``, ``is_single_unit``, ``refr_count`` and
        ``baseline_count`` are removed. The single-unit check is :meth:`quality_metrics`,
        from inter-spike intervals under ``refractory_ms``.

        Args:
            spike_times: Spike times in seconds
            max_lag_ms: Maximum lag in ms
            bin_ms: Bin size in ms
            device: 'cpu' or 'cuda' (GPU acceleration via CuPy)
            bin_size_ms: Deprecated keyword-only alias for ``bin_ms``.

        Returns:
            Dict with ``acg``, ``lag_times_ms``, ``device_used`` (the device that computed
            the histogram).

        Raises:
            ValueError: If ``spike_times`` holds a NaN or an infinity; drop them first.
        """
        bin_ms = resolve_unit_alias(
            bin_ms, bin_size_ms, canonical_name="bin_ms", alias_name="bin_size_ms",
            func_name="UnitAnalyzer.autocorrelogram",
        )
        resolved = resolve_device(device, context='UnitAnalyzer.autocorrelogram', prefer='cupy')
        spikes = np.asarray(spike_times, dtype=float)
        n_nonfinite = int(np.count_nonzero(~np.isfinite(spikes)))
        if n_nonfinite:
            raise ValueError(
                f"UnitAnalyzer.autocorrelogram: {n_nonfinite} of {spikes.size} spike time(s) are "
                "non-finite; drop or impute the non-finite spike times first."
            )
        if len(spike_times) < 10:
            return {'error': 'Insufficient spikes for ACG', 'n_spikes': len(spike_times)}

        max_lag_sec = max_lag_ms / 1000
        bin_sec     = bin_ms / 1000

        ran_on = []
        acg, lag_times = UnitAnalyzer._acg_vectorized(
            spike_times, max_lag_sec, bin_sec, device=resolved,
            context='UnitAnalyzer.autocorrelogram', ran_on=ran_on)

        if len(acg) == 0:
            return {'error': 'ACG computation failed'}

        return {
            'acg':          acg,
            'lag_times_ms': lag_times * 1000,
            'device_used':  ran_on[0],
        }

    # Pairs held on the device at once. 4.19e6 float64 differences is 32 MiB, which
    # bounds the peak allocation whatever the firing rate: the chunk width is chosen
    # from the widest window actually present, not from a fixed spike count.
    _ACG_PAIR_BUDGET = 1 << 22

    @staticmethod
    def _acg_histogram(xp, spike_times, bin_edges):
        """Sum the in-window difference histogram, one histogram per chunk.

        The same source runs under ``numpy`` and ``cupy``. Each spike contributes the
        ragged window of spikes whose difference from it lies within the outer edges of
        ``bin_edges``, so the search window and the histogram cannot disagree; flattening the whole chunk's windows into one
        index array turns "a histogram per spike" into "a histogram per chunk".

        Both previous paths were pathological in different ways. The CPU loop
        called :func:`numpy.histogram` once per spike, which is 41x to 46x slower than
        this for the same counts. The CUDA path below 30000 spikes built the full
        ``N x N`` difference matrix -- 6.71 GiB of device memory at 29999 spikes, just
        under the threshold the code treated as safe -- and above 30000 it chunked but
        then looped in Python inside the chunk, launching one ``cupy.histogram`` per
        spike and re-uploading ``bin_edges`` every iteration. Measured at 35000 spikes:
        35001 uploads, 35000 kernel launches, 70000 forced device-to-host syncs, and
        22.4 s against 0.93 s on the CPU. The kernel launches, not the transfers, were
        76% of the accounted time.
        """
        lowest, highest = float(bin_edges[0]), float(bin_edges[-1])
        st = xp.sort(xp.asarray(spike_times))
        edges = xp.asarray(bin_edges)
        acg = xp.zeros(len(bin_edges) - 1, dtype=xp.int64)
        n = int(st.size)
        if n == 0:
            return acg

        lo_all = xp.searchsorted(st, st + lowest, side="left")
        hi_all = xp.searchsorted(st, st + highest, side="right")
        counts_all = hi_all - lo_all
        widest = int(counts_all.max())
        chunk = max(1, UnitAnalyzer._ACG_PAIR_BUDGET // max(widest, 1))

        for i in range(0, n, chunk):
            counts = counts_all[i:i + chunk]
            total = int(counts.sum())
            if total == 0:
                continue
            centre = st[i:i + chunk]
            starts = xp.cumsum(counts) - counts
            pos = xp.arange(total)
            owner = xp.searchsorted(starts, pos, side="right") - 1
            source = lo_all[i:i + chunk][owner] + (pos - starts[owner])
            hist, _ = xp.histogram(st[source] - centre[owner], bins=edges)
            acg += hist
        return acg

    @staticmethod
    def _acg_vectorized(spike_times: np.ndarray,
                        max_lag: float, bin_size: float, device: str = 'cpu',
                        context: str = 'UnitAnalyzer.acg',
                        ran_on: Optional[list] = None) -> Tuple[np.ndarray, np.ndarray]:
        """
        Vectorized autocorrelogram via searchsorted — O(N log N) instead of O(N²).

        For each spike i, find all spikes j within the binned span using searchsorted,
        then histogram the differences.  Avoids the outer Python loop over all pairs.

        Bins are ``bin_size`` wide and centred on ``k * bin_size`` for
        ``k = -n, ..., n``, where ``n`` is the number of whole bins in ``max_lag``, so the
        histogram spans ``±(n + 1/2) * bin_size``. The zero-lag bin holds every spike's
        match with itself and is dropped. Returns the positive half, ``n`` counts, and
        their lags ``bin_size * (1, ..., n)``, the bin centres.

        One implementation serves both devices, so they cannot drift apart: the CPU and
        CUDA results are bit-identical.

        ``context`` names the public caller in device warnings; ``ran_on``, when given,
        receives the device that computed the histogram.
        """
        n_bins    = bins_within(max_lag, bin_size)
        bin_edges = bin_size * (np.arange(-n_bins, n_bins + 2) - 0.5)

        acg = None
        used = CPU
        if resolve_device(device, context=context, prefer='cupy') == CUDA:
            try:
                import cupy as cp
                acg = cp.asnumpy(UnitAnalyzer._acg_histogram(cp, spike_times, bin_edges))
                used = CUDA
            except Exception as e:
                warn_device_fallback(context, e)
                log.warning(f"CUDA ACG calculation failed: {e}. Falling back to CPU.")
                acg = None

        if acg is None:
            acg = UnitAnalyzer._acg_histogram(np, spike_times, bin_edges)
        if ran_on is not None:
            ran_on.append(used)

        # Positive-lag half only (the ACG is symmetric); index n_bins is the zero-lag bin.
        lag_times = bin_size * np.arange(1, n_bins + 1)
        return acg[n_bins + 1:], lag_times

    @staticmethod
    def quality_metrics(spike_times: np.ndarray, waveform_duration_us: float,
                        firing_rate: float, *, refractory_ms: float = 2.0,
                        max_violation_pct: float = 5.0, max_fano: float = 2.0) -> Dict:
        """
        Unit quality metrics: ISI, refractory period, Fano factor.

        The Fano factor is the variance over the mean of the spike counts in whole 1-s
        windows from the first spike, by the rule of :func:`jnwb.fano_factor`: the unbiased
        (``ddof=1``) variance. Up to 0.2.8 it was the population variance (``ddof=0``),
        ``(n - 1) / n`` of this over ``n`` windows, half at two windows. The variance rule is
        shared and the windowing is not: here the windows are the whole seconds
        ``[t0 + k, t0 + k + 1)`` from the first spike ``t0``, ``k < floor(t_last - t0)``,
        with the last one closed, where the trial windows of :func:`jnwb.fano_factor`
        are right-open. Spikes after the last whole second are not counted, so the train's
        last spike counts only when its span is a whole number of seconds: spikes at 0,
        0.5, 1.2 and 2.5 s give counts 2 and 1 and a Fano factor of 1/3.

        ``cv_isi`` is :func:`jnwb.isi_cv`, with the unbiased (``ddof=1``) standard deviation
        of the intervals. Up to 0.2.8 it used ``ddof=0`` and read lower by
        ``sqrt((n - 1) / n)`` for ``n`` intervals.

        Each default is a convention with no cited source: ``refractory_ms=2.0``,
        ``max_violation_pct=5.0`` and ``max_fano=2.0``. Set them for the recording at hand.

        Args:
            spike_times: Spike times in seconds, in any order; they are sorted first.
                Unsorted, a backward step read as a negative interval, counted as a
                refractory violation, and the first and last entries were taken as the
                recording's span.
            waveform_duration_us: Trough-to-peak duration (µs)
            firing_rate: Mean firing rate (Hz)
            refractory_ms: An inter-spike interval shorter than this, in ms, is a
                refractory violation, by the rule of :func:`jnwb.refractory_contamination`:
                an interval within 1 ns of it counts as equal to it.
            max_violation_pct: The verdict needs a violation rate, in percent of
                intervals, below this.
            max_fano: The verdict needs a Fano factor below this.

        Returns:
            Dict with quality scores. ``refr_violations_pct`` is NaN with fewer than two
            spikes (no interval). ``fano_factor`` is NaN with fewer than two whole 1-s
            windows. ``is_good_single_unit`` is ``None`` when either is
            NaN, else a ``bool``: ``True`` when both are strictly below their cut-offs.

        Raises:
            ValueError: If ``spike_times`` is not 1-D or holds a NaN or an infinity. A NaN
                sorted last, made the mean interval NaN and still read as a good single
                unit; a 2-D array was pooled into one train. Also if a cut-off is not
                finite and positive.
        """
        for name, value in (("refractory_ms", refractory_ms),
                            ("max_violation_pct", max_violation_pct),
                            ("max_fano", max_fano)):
            if not (np.isfinite(value) and value > 0):
                raise ValueError(
                    f"UnitAnalyzer.quality_metrics: {name} must be finite and positive; "
                    f"got {value!r}."
                )
        spike_times = np.asarray(spike_times, dtype=float)
        if spike_times.ndim != 1:
            raise ValueError(
                "UnitAnalyzer.quality_metrics: spike_times must be one 1-D train; got shape "
                f"{spike_times.shape}. Call it once per unit."
            )
        if not np.all(np.isfinite(spike_times)):
            raise ValueError(
                "UnitAnalyzer.quality_metrics: spike_times holds "
                f"{int(np.sum(~np.isfinite(spike_times)))} NaN or infinite value(s); drop "
                "them first."
            )
        spike_times = np.sort(spike_times)
        isis    = np.diff(spike_times)
        isis_ms = isis * 1000

        refr_violations = refractory_contamination(
            spike_times, duration_s=float(spike_times[-1] - spike_times[0]) if isis.size else 0.0,
            refractory_ms=refractory_ms, censored_ms=0.0)["n_violations"]
        refr_violation_pct = 100.0 * refr_violations / len(isis) if len(isis) > 0 else np.nan

        # Fano factor via histogram (vectorized); a variance needs two windows.
        if len(spike_times) > 1:
            t_start, t_end = spike_times[0], spike_times[-1]
            duration = t_end - t_start
            n_windows = bins_within(duration, 1.0)      # whole 1-s windows, rounding-tolerant
            if n_windows >= 2:
                edges = bin_edges(t_start, 1.0, n_windows)
                # A span of whole seconds up to rounding closes on its last spike, which the
                # edge t_start + n_windows can miss by an ulp.
                if 0.0 < t_end - edges[-1] <= _count_tolerance(t_start, t_end, 1.0):
                    edges[-1] = t_end
                counts, _  = np.histogram(spike_times, bins=edges)
                # The first window holds the first spike, so the mean is positive.
                fano_factor = float(_count_fano(counts[None, :])[0])
            else:
                fano_factor = np.nan
        else:
            fano_factor = np.nan

        mean_isi = float(np.mean(isis_ms)) if len(isis_ms) > 0 else np.nan
        cv_isi   = isi_cv(spike_times)

        if np.isnan(refr_violation_pct) or np.isnan(fano_factor):
            verdict = None
        else:
            verdict = bool(refr_violation_pct < max_violation_pct and fano_factor < max_fano)

        return {
            'firing_rate_hz':       float(firing_rate),
            'n_spikes':             len(spike_times),
            'n_isis':               len(isis),
            'mean_isi_ms':          mean_isi,
            'cv_isi':               cv_isi,
            'refr_violations_pct':  refr_violation_pct,
            'fano_factor':          fano_factor,
            'waveform_duration_us': float(waveform_duration_us),
            'is_good_single_unit':  verdict,
        }


class PopulationAnalyzer:
    """
    Population-Level Statistics.
    """

    @staticmethod
    def compare_criteria(units1: pd.DataFrame, units2: pd.DataFrame,
                         metric: str = 'firing_rate', *, rng: RNGLike = DEFAULT_SEED) -> Dict:
        """
        Compare two unit populations on a metric (t-test + Mann-Whitney U + Cohen's d).

        ``rng`` seeds the bootstrap interval of the mean difference, as in ``exploratory_compare``.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
        """
        data1 = pd.to_numeric(units1[metric], errors='coerce').dropna().values
        data2 = pd.to_numeric(units2[metric], errors='coerce').dropna().values

        return {
            'metric':          metric,
            'group1_size':     len(units1),
            'group2_size':     len(units2),
            'group1_n_valid':  len(data1),
            'group2_n_valid':  len(data2),
            'group1_mean':     float(np.mean(data1)) if len(data1) > 0 else np.nan,
            'group2_mean':     float(np.mean(data2)) if len(data2) > 0 else np.nan,
            'statistics':      StatisticalAnalysis.exploratory_compare(data1, data2, rng=rng),
        }

    @staticmethod
    def distribution_by_area(units: pd.DataFrame, metric: str = 'firing_rate') -> Dict:
        """
        Compare metric distribution across areas (ANOVA + Kruskal-Wallis + effect sizes).
        """
        areas       = units['area'].dropna().unique()
        area_groups = {
            area: pd.to_numeric(units.loc[units['area'] == area, metric],
                                errors='coerce').dropna().values
            for area in areas
        }

        per_area = {
            area: {
                'n':      len(d),
                'mean':   float(np.mean(d))   if len(d) > 0 else np.nan,
                'std':    float(np.std(d, ddof=1)) if len(d) > 1 else np.nan,
                'median': float(np.median(d)) if len(d) > 0 else np.nan,
            }
            for area, d in area_groups.items()
        }

        return {
            'metric':     metric,
            'areas':      list(areas),
            'per_area':   per_area,
            'comparison': StatisticalAnalysis.compare_multiple_groups(area_groups),
        }

    @staticmethod
    def pie_chart_data(units: pd.DataFrame, criteria: Dict = None) -> Dict:
        """
        Generate pie chart data by criteria.

        Args:
            units: Units DataFrame
            criteria: Dict of filtering criteria, applied by :func:`jnwb.filter_by_criteria`.

        Returns:
            Dict with counts and percentages

        Raises:
            ValueError: If a ``criteria`` key names a column ``units`` does not have. The
                filter used to be skipped, so the counts covered every unit.
        """
        # Imported here: jnwb.metadata imports pynwb, which this module otherwise never needs.
        from .metadata import filter_by_criteria

        absent = [k for k in (criteria or {}) if k not in units.columns]
        if absent:
            raise ValueError(f"pie_chart_data: criteria name column(s) absent from units: {absent!r}")
        filtered = filter_by_criteria(units, criteria or {}, unknown="raise")

        found = False
        for col in ('quality_category', 'quality_label'):
            if col in filtered.columns:
                counts = filtered[col].value_counts()
                found = True
                break
        if not found:
            if 'is_stable_plus' in filtered.columns or 'stable_plus' in filtered.columns:
                sp_col = 'stable_plus' if 'stable_plus' in filtered.columns else 'is_stable_plus'
                counts = filtered[sp_col].map({True: 'Stable+', False: 'Other'}).value_counts()
            else:
                counts = pd.Series({'All': len(filtered)})

        total = int(counts.sum())
        return {
            'counts':      counts.to_dict(),
            'percentages': (100 * counts / total).round(1).to_dict() if total > 0 else {},
            'total':       total,
        }

    @staticmethod
    def network_connectivity(correlation_matrix: np.ndarray,
                             threshold: float = 0.3) -> Dict:
        """
        Analyse network connectivity from a correlation matrix.

        Args:
            correlation_matrix: Square pairwise correlation matrix
            threshold: |r| > threshold counts as a connection

        Returns:
            Dict with graph metrics (n_nodes, n_edges, density, degree distribution).
            ``n_edges`` counts undirected edges, half the directed count of
            :func:`jnwb.network_topology`, which thresholds the matrix and supplies the
            degrees.

        Raises:
            ValueError: As :func:`jnwb.network_topology` does, for a matrix that is not
                square 2-D, a NaN or Inf off the diagonal, or a threshold that is not finite.
        """
        from .connectivity import network_topology

        # The threshold is on |r|. network_topology refuses a complex matrix, so take the
        # modulus here.
        if np.iscomplexobj(correlation_matrix):
            correlation_matrix = np.abs(correlation_matrix)
        topology = network_topology(correlation_matrix, threshold=threshold)
        n_nodes  = topology['n_nodes']
        n_edges  = topology['n_edges'] // 2
        density  = 2 * n_edges / (n_nodes * (n_nodes - 1)) if n_nodes > 1 else 0.0

        return {
            'n_nodes':              n_nodes,
            'n_edges':              n_edges,
            'density':              float(density),
            'mean_degree':          topology['mean_degree'],
            'degree_distribution':  topology['in_degrees'],
            'threshold':            threshold,
        }

    @staticmethod
    def population_trajectory(
        X: np.ndarray,
        n_components: int = 3,
        device: str = 'cpu'
    ) -> Dict[str, np.ndarray]:
        """
        Compute population trajectories using covariance PCA (SVD on centered data).
        Supports GPU acceleration via PyTorch/CuPy or falls back to SciPy/NumPy SVD.

        .. note::
            This method computes unstandardized covariance PCA (centering only,
            ``X - mean(X)``). Units with larger spike count variances dominate
            the principal components. This contrasts with
            :func:`jnwb.compute_population_trajectory` which standardizes features
            (correlation PCA via z-scoring).

        Args:
            X: Data matrix of shape (n_time_bins, n_units)
            n_components: Number of principal components to extract
            device: 'cpu' or 'cuda' (GPU acceleration via torch or cupy)

        Returns:
            Dict containing:
                'projection': shape (n_time_bins, n_components)
                'components': shape (n_components, n_units)
                'explained_variance': shape (n_components,)
                'explained_variance_ratio': shape (n_components,)
                'device_used': 'cpu' or 'cuda' -- device that performed the SVD

            Each component's largest-magnitude loading is positive, the lowest-index one
            among loadings tied in magnitude
            (:func:`jnwb.trajectory.pin_component_signs`). An SVD fixes a component only up to
            sign, and cuSOLVER and LAPACK pick each component's sign independently, so
            without the pin a CUDA component and its projection could have the opposite sign
            to the CPU one.

            As in :func:`jnwb.compute_population_trajectory`, a component beyond
            ``min(n_time_bins, n_units)`` does not exist, so its projection column,
            component row and variances are NaN, and with exactly zero total variance the
            projection, both variance arrays and every component are NaN. Centring a constant
            unit can leave rounding residue (a constant 0.1 does), which is variance here.
            Its note on components whose singular values nearly coincide, whose agreement between devices is undefined, applies here too, and float32
            input is decomposed in float32.

        Raises:
            ValueError: If ``X`` is not 2-D.
        """
        X = np.asarray(X)
        if X.ndim != 2:
            raise ValueError(
                f"PopulationAnalyzer.population_trajectory: X must be 2-D "
                f"(n_time_bins, n_units), got shape {X.shape}. A single unit is X[:, None]."
            )
        X_mean = np.mean(X, axis=0)
        X_centered = X - X_mean
        n_samples = X.shape[0]

        def _result(s: np.ndarray, vt: np.ndarray, device_used: str) -> Dict[str, np.ndarray]:
            vt = vt[:n_components, :]
            projection, vt, explained_variance, explained_variance_ratio, _ = _kept_components(
                s, vt, X_centered @ vt.T, n_samples, n_components,
                nan_projection_without_variance=True)
            return {
                'projection': projection,
                'components': vt,
                'explained_variance': explained_variance,
                'explained_variance_ratio': explained_variance_ratio,
                'device_used': device_used,
            }

        if resolve_device(device, context='PopulationAnalyzer.population_trajectory',
                          prefer=None) == CUDA:
            last_exc = None
            try:
                import cupy as cp
                X_gpu = cp.asarray(X_centered)
                u, s, vt = cp.linalg.svd(X_gpu, full_matrices=False)
                return _result(cp.asnumpy(s), cp.asnumpy(vt), CUDA)
            except Exception as e:
                last_exc = e
                log.warning(f"GPU trajectory SVD via cupy failed: {e}. Trying PyTorch...")
                try:
                    import torch
                    if torch_cuda_available():
                        X_gpu = torch.as_tensor(X_centered, device='cuda')
                        if not X_gpu.is_floating_point():
                            X_gpu = X_gpu.to(torch.float64)
                        u, s, vt = torch.linalg.svd(X_gpu, full_matrices=False)
                        return _result(s.cpu().numpy(), vt.cpu().numpy(), CUDA)
                except Exception as e2:
                    last_exc = e2
                    log.warning(f"GPU trajectory SVD via PyTorch failed: {e2}. Falling back to CPU SVD.")

            if last_exc is not None:
                warn_device_fallback("PopulationAnalyzer.population_trajectory", last_exc)

        u, s, vt = np.linalg.svd(X_centered, full_matrices=False)
        return _result(s, vt, CPU)
