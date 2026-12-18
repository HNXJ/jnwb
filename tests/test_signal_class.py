"""Per-call signal class: the generic-input operations take it, refuse a mix, and warn when it is omitted."""

from __future__ import annotations

import inspect
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

import jnwb
from jnwb import _declarations
from jnwb.connectivity import _network
from jnwb.spectral import _coupling

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))
from scripts import build_fact_graph  # noqa: E402

FS = 500.0
BAND = (8.0, 14.0)
COUPLING = "jnwb.spectral._coupling.imaginary_coherency"
NETWORK = "jnwb.connectivity._network.directed_network"


def _call(fn, *args, **kwargs):
    """Run ``fn``; return its result and the messages of the FutureWarnings it raised."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = fn(*args, **kwargs)
    return result, [str(w.message) for w in caught if issubclass(w.category, FutureWarning)]


def _signals(seed: int = 3, n: int = 600):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    y = 0.6 * np.roll(x, 2) + rng.normal(size=n)
    assert np.std(x) > 0 and np.std(y) > 0, "fixture must vary"
    return x, y


def _coherent_pair(seed: int = 4, n: int = 4000):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    y = np.roll(x, 5) + 0.5 * rng.normal(size=n)
    assert np.std(x) > 0 and np.std(y) > 0, "fixture must vary"
    return x, y


def _network_signals(n: int = 400):
    rng = np.random.default_rng(5)
    base = rng.normal(size=(3, n))
    base[1] += 0.8 * np.roll(base[0], 1)
    signals = {"A": base[0], "B": base[1], "C": base[2]}
    assert all(np.std(v) > 0 for v in signals.values()), "fixture must vary"
    return signals


# ---------------------------------------------------------------- granger


@pytest.mark.parametrize("bad", ["spike", "LFP", None, 3])
def test_granger_refuses_a_value_outside_the_two_classes(bad):
    x, y = _signals()
    with pytest.raises(ValueError, match="'spikes' or 'lfp'"):
        jnwb.granger(x, y, order=2, signal_class=bad)


def test_granger_accepts_an_equal_pair_with_the_single_class_numbers():
    x, y = _signals()
    pair, future = _call(jnwb.granger, x, y, order=2, signal_class=("lfp", "lfp"))
    single, _ = _call(jnwb.granger, x, y, order=2, signal_class="lfp")
    assert np.isfinite(single.x_to_y), "fixture must give a finite statistic"
    assert future == [], future
    assert pair.x_to_y == single.x_to_y
    assert pair.y_to_x == single.y_to_x


# ---------------------------------------------------------------- granger


def test_granger_omitted_class_warns_naming_the_keyword_and_still_runs():
    x, y = _signals()
    result, future = _call(jnwb.granger, x, y, order=2)
    assert len(future) == 1 and "signal_class=" in future[0], future
    assert np.isfinite(result.x_to_y), "the call must still compute"


def test_granger_refuses_a_pair_that_mixes_spikes_and_lfp():
    x, y = _signals()
    with pytest.raises(ValueError, match="never pooled") as info:
        jnwb.granger(x, y, order=2, signal_class=("spikes", "lfp"))
    assert "granger" in str(info.value)


def test_granger_explicit_class_is_silent_and_keeps_the_numbers():
    x, y = _signals()
    omitted, _ = _call(jnwb.granger, x, y, order=2)
    explicit, future = _call(jnwb.granger, x, y, order=2, signal_class="lfp")
    assert future == [], future
    assert explicit.x_to_y == omitted.x_to_y
    assert explicit.y_to_x == omitted.y_to_x


# ---------------------------------------------------------------- granger_time_reversed


def test_granger_time_reversed_omitted_class_warns_once_naming_it_and_still_runs():
    x, y = _signals()
    result, future = _call(jnwb.granger_time_reversed, x, y, order=2)
    assert len(future) == 1, future
    assert "granger_time_reversed" in future[0] and "signal_class=" in future[0], future
    assert np.isfinite(result.x_to_y), "the call must still compute"


def test_granger_time_reversed_refuses_a_pair_that_mixes_spikes_and_lfp():
    x, y = _signals()
    with pytest.raises(ValueError, match="never pooled") as info:
        jnwb.granger_time_reversed(x, y, order=2, signal_class=("spikes", "lfp"))
    assert "granger_time_reversed" in str(info.value)


def test_granger_time_reversed_explicit_class_is_silent_and_bit_identical():
    x, y = _signals()
    omitted, _ = _call(jnwb.granger_time_reversed, x, y, order=2)
    explicit, future = _call(jnwb.granger_time_reversed, x, y, order=2, signal_class="lfp")
    assert future == [], future
    assert explicit.x_to_y == omitted.x_to_y
    assert explicit.y_to_x == omitted.y_to_x
    assert explicit.net == omitted.net
    assert explicit.diagnostics == omitted.diagnostics


def test_granger_time_reversed_class_leaves_the_surrogate_p_values_unchanged():
    x, y = _signals()
    omitted, _ = _call(jnwb.granger_time_reversed, x, y, order=2, n_surrogates=19, rng=3)
    explicit, future = _call(jnwb.granger_time_reversed, x, y, order=2, n_surrogates=19, rng=3,
                             signal_class=("lfp", "lfp"))
    assert future == [], future
    assert omitted.p_net is not None, "fixture must reach the surrogate test"
    assert explicit.p_net == omitted.p_net
    assert explicit.diagnostics["p_net_reversed"] == omitted.diagnostics["p_net_reversed"]


# ---------------------------------------------------------------- granger_spectral


def test_granger_spectral_omitted_class_warns_naming_the_keyword_and_still_runs():
    x, y = _signals()
    result, future = _call(jnwb.granger_spectral, x, y, fs=FS, order=2)
    assert len(future) == 1 and "signal_class=" in future[0], future
    assert np.isfinite(result.x_to_y), "the call must still compute"


def test_granger_spectral_refuses_a_pair_that_mixes_spikes_and_lfp():
    x, y = _signals()
    with pytest.raises(ValueError, match="never pooled") as info:
        jnwb.granger_spectral(x, y, fs=FS, order=2, signal_class=("lfp", "spikes"))
    assert "granger_spectral" in str(info.value)


def test_granger_spectral_explicit_class_is_silent_and_keeps_the_numbers():
    x, y = _signals()
    omitted, _ = _call(jnwb.granger_spectral, x, y, fs=FS, order=2)
    explicit, future = _call(jnwb.granger_spectral, x, y, fs=FS, order=2, signal_class="lfp")
    assert future == [], future
    assert explicit.x_to_y == omitted.x_to_y
    assert explicit.y_to_x == omitted.y_to_x


def test_granger_spectral_order_probe_receives_the_class():
    x, y = _signals()
    _, omitted_future = _call(jnwb.granger_spectral, x, y, fs=FS, order="auto", max_lag=4)
    assert any(m.startswith("granger:") for m in omitted_future), (
        "fixture must reach the granger order probe", omitted_future)
    _, future = _call(jnwb.granger_spectral, x, y, fs=FS, order="auto", max_lag=4,
                      signal_class="lfp")
    assert future == [], future


# ---------------------------------------------------------------- phase_slope_index


def test_phase_slope_index_omitted_class_warns_naming_the_keyword_and_still_runs():
    x, y = _coherent_pair()
    result, future = _call(jnwb.phase_slope_index, x, y, fs=FS, bands=BAND)
    assert len(future) == 1 and "signal_class=" in future[0], future
    assert np.isfinite(result.x_to_y), "the call must still compute"


def test_phase_slope_index_refuses_a_pair_that_mixes_spikes_and_lfp():
    x, y = _coherent_pair()
    with pytest.raises(ValueError, match="never pooled") as info:
        jnwb.phase_slope_index(x, y, fs=FS, bands=BAND, signal_class=("spikes", "lfp"))
    assert "phase_slope_index" in str(info.value)


def test_phase_slope_index_explicit_class_is_silent_and_keeps_the_numbers():
    x, y = _coherent_pair()
    omitted, _ = _call(jnwb.phase_slope_index, x, y, fs=FS, bands=BAND)
    explicit, future = _call(jnwb.phase_slope_index, x, y, fs=FS, bands=BAND,
                             signal_class=("spikes", "spikes"))
    assert future == [], future
    assert explicit.x_to_y == omitted.x_to_y


# ---------------------------------------------------------------- transfer_entropy


def test_transfer_entropy_omitted_class_warns_naming_the_keyword_and_still_runs():
    x, y = _signals()
    result, future = _call(jnwb.transfer_entropy, x, y, n_surrogates=0)
    assert len(future) == 1 and "signal_class=" in future[0], future
    assert np.isfinite(result.x_to_y), "the call must still compute"


def test_transfer_entropy_refuses_a_pair_that_mixes_spikes_and_lfp():
    x, y = _signals()
    with pytest.raises(ValueError, match="never pooled") as info:
        jnwb.transfer_entropy(x, y, n_surrogates=0, signal_class=("spikes", "lfp"))
    assert "transfer_entropy" in str(info.value)


def test_transfer_entropy_explicit_class_is_silent_and_keeps_the_numbers():
    x, y = _signals()
    omitted, _ = _call(jnwb.transfer_entropy, x, y, n_surrogates=0)
    explicit, future = _call(jnwb.transfer_entropy, x, y, n_surrogates=0, signal_class="spikes")
    assert future == [], future
    assert explicit.x_to_y == omitted.x_to_y
    assert explicit.y_to_x == omitted.y_to_x


# ---------------------------------------------------------------- directed_connectivity

ESTIMATOR_KWARGS = {
    "granger": {"order": 2},
    "granger_spectral": {"fs": FS, "order": 2},
    "psi": {"fs": FS, "bands": BAND},
    "te": {"n_surrogates": 0},
}


@pytest.mark.parametrize("method", sorted(ESTIMATOR_KWARGS))
def test_directed_connectivity_passes_signal_class_to_each_estimator(method):
    x, y = _coherent_pair()
    kwargs = ESTIMATOR_KWARGS[method]
    _, future = _call(jnwb.directed_connectivity, x, y, method=method, signal_class="lfp", **kwargs)
    assert future == [], future
    _, omitted = _call(jnwb.directed_connectivity, x, y, method=method, **kwargs)
    assert any("signal_class=" in m for m in omitted), (
        "fixture must reach the estimator's omitted-class warning", omitted)
    with pytest.raises(ValueError, match="never pooled"):
        jnwb.directed_connectivity(x, y, method=method, signal_class=("spikes", "lfp"), **kwargs)


# ---------------------------------------------------------------- directed_network


def test_directed_network_explicit_class_is_silent_and_keeps_the_matrix():
    signals = _network_signals()
    omitted, _ = _call(jnwb.directed_network, signals, method="granger", order=2, fdr=False)
    explicit, future = _call(jnwb.directed_network, signals, method="granger", order=2,
                             fdr=False, signal_class="lfp")
    assert np.isfinite(omitted["matrix"][0, 1]), "fixture must give a finite edge"
    assert future == [], future
    np.testing.assert_array_equal(explicit["matrix"], omitted["matrix"])


def test_directed_network_omitted_class_warns_and_keeps_the_matrix():
    signals = _network_signals()
    explicit, _ = _call(jnwb.directed_network, signals, method="granger", order=2, fdr=False,
                        signal_class="spikes")
    omitted, future = _call(jnwb.directed_network, signals, method="granger", order=2, fdr=False)
    assert any(m.startswith("directed_network:") for m in future), future
    assert all("signal_class=" in m for m in future), future
    np.testing.assert_array_equal(omitted["matrix"], explicit["matrix"])


def test_directed_network_refuses_a_pair_where_one_class_is_expected():
    signals = _network_signals()
    with pytest.raises(ValueError, match="takes one class"):
        jnwb.directed_network(signals, method="granger", order=2, fdr=False,
                              signal_class=("spikes", "lfp"))


def test_directed_network_passes_the_class_to_each_pairwise_estimator():
    rng = np.random.default_rng(6)
    signals = {k: v for k, v in zip("ABC", rng.normal(size=(3, 2000)))}
    out, future = _call(jnwb.directed_network, signals, method="psi", fs=FS, jackknife=False,
                        fdr=False, signal_class="lfp")
    assert out["method"] == "psi", "fixture must run the phase-slope estimator"
    assert future == [], future
    assert out["matrix"].shape == (3, 3)


def test_directed_network_forwards_the_omitted_sentinel_to_each_pair(monkeypatch):
    """Each pair's job carries the sentinel when the caller omitted the class, so a worker
    process gets the same argument the serial path does."""
    from jnwb import _units

    jobs = []

    def record(fn, items, n_jobs=1, **kwargs):
        jobs.extend(kw for _, kw in items)
        return [fn(item) for item in items]

    monkeypatch.setattr(_network, "parallel_map", record)
    _call(jnwb.directed_network, _network_signals(), method="granger", order=2, fdr=False,
          n_jobs=2)
    assert len(jobs) == 3, "fixture must give three pairs"
    assert all(kw.get("signal_class") is _units._OMITTED for kw in jobs), jobs


def test_directed_network_two_workers_with_the_class_omitted_keep_the_matrix_and_the_warning():
    signals = _network_signals()
    serial, serial_future = _call(jnwb.directed_network, signals, method="granger", order=2,
                                  fdr=False, n_jobs=1)
    parallel, future = _call(jnwb.directed_network, signals, method="granger", order=2, fdr=False,
                             n_jobs=2)
    assert [m.split(":")[0] for m in serial_future] == ["directed_network"], serial_future
    assert future == serial_future, (future, serial_future)
    np.testing.assert_array_equal(parallel["matrix"], serial["matrix"])


def test_the_omitted_sentinel_pickles_as_the_module_singleton():
    import pickle

    from jnwb import _units

    assert pickle.loads(pickle.dumps(_units._OMITTED)) is _units._OMITTED


# ---------------------------------------------------------------- imaginary_coherency


def test_imaginary_coherency_explicit_class_is_silent_and_keeps_the_numbers():
    x, y = _coherent_pair()
    omitted, _ = _call(jnwb.imaginary_coherency, x, y, fs=FS, freq_range=BAND)
    explicit, future = _call(jnwb.imaginary_coherency, x, y, fs=FS, freq_range=BAND,
                             signal_class="lfp")
    assert abs(omitted["icoh_mean"]) > 1e-3, "fixture must carry a lagged coupling"
    assert future == [], future
    assert explicit["icoh_mean"] == omitted["icoh_mean"]
    assert explicit["coh_mag_mean"] == omitted["coh_mag_mean"]


def test_imaginary_coherency_omitted_class_warns_naming_the_keyword_and_still_runs():
    x, y = _coherent_pair()
    result, future = _call(jnwb.imaginary_coherency, x, y, fs=FS, freq_range=BAND)
    assert len(future) == 1 and "signal_class=" in future[0], future
    assert np.isfinite(result["icoh_mean"]), "the call must still compute"


@pytest.mark.parametrize("bad", ["spike", "LFP", None, 3])
def test_imaginary_coherency_refuses_a_value_outside_the_two_classes(bad):
    x, y = _coherent_pair()
    with pytest.raises(ValueError, match="'spikes' or 'lfp'"):
        jnwb.imaginary_coherency(x, y, fs=FS, freq_range=BAND, signal_class=bad)


def test_imaginary_coherency_refuses_a_pair_that_mixes_spikes_and_lfp():
    x, y = _coherent_pair()
    with pytest.raises(ValueError, match="never pooled") as info:
        jnwb.imaginary_coherency(x, y, fs=FS, freq_range=BAND, signal_class=("lfp", "spikes"))
    assert "imaginary_coherency" in str(info.value)


def test_imaginary_coherency_accepts_an_equal_pair_with_the_single_class_numbers():
    x, y = _coherent_pair()
    pair, future = _call(jnwb.imaginary_coherency, x, y, fs=FS, freq_range=BAND,
                         signal_class=("spikes", "spikes"))
    single, _ = _call(jnwb.imaginary_coherency, x, y, fs=FS, freq_range=BAND,
                      signal_class="spikes")
    assert future == [], future
    assert pair["icoh_mean"] == single["icoh_mean"]


# ---------------------------------------------------------------- the fact I4 scan


def test_the_live_tree_holds_the_signal_class_scan():
    examined, found = build_fact_graph.signal_class_scan()
    assert examined == len(build_fact_graph.I4_OPERATIONS) == 3, examined
    assert found == [], found


def test_a_stand_in_without_the_keyword_is_reported(monkeypatch):
    def stand_in(signals, method="granger", labels=None, fdr=True, fdr_method="bh", n_jobs=1,
                 *, conditional=False, **kwargs):
        return {}

    assert "signal_class" not in inspect.signature(stand_in).parameters, "fixture must lack it"
    monkeypatch.setattr(_network, "directed_network", stand_in)
    _, found = build_fact_graph.signal_class_scan()
    assert [NETWORK, "signature has no keyword-only signal_class"] in found, found


def test_a_stand_in_with_a_positional_signal_class_is_reported(monkeypatch):
    def stand_in(x, y, fs=None, signal_class=None):
        return {}

    kind = inspect.signature(stand_in).parameters["signal_class"].kind
    assert kind is inspect.Parameter.POSITIONAL_OR_KEYWORD, "fixture must not be keyword-only"
    monkeypatch.setattr(_coupling, "imaginary_coherency", stand_in)
    _, found = build_fact_graph.signal_class_scan()
    assert [COUPLING, "signature has no keyword-only signal_class"] in found, found


def test_an_operation_with_no_declaration_is_reported(monkeypatch):
    assert COUPLING in _declarations.DECLARATIONS, "fixture must start declared"
    trimmed = {k: v for k, v in _declarations.DECLARATIONS.items() if k != COUPLING}
    monkeypatch.setattr(_declarations, "DECLARATIONS", trimmed)
    _, found = build_fact_graph.signal_class_scan()
    assert [COUPLING, "declares no input class in jnwb/_declarations.py"] in found, found


def test_the_signature_types_scan_does_not_report_the_three_as_stale():
    examined, found = build_fact_graph.signature_types_scan(jnwb)
    assert examined > 0, "the scan must examine callables"
    named = {key for key, _ in found}
    for key in build_fact_graph.I4_OPERATIONS:
        assert key not in named, found


@pytest.mark.parametrize("sig_cls", ["ieeg", "eeg", "meg", "muae", "generic"])
def test_signal_agnostic_classes_accepted_across_operations(sig_cls):
    x, y = _signals()
    res_g, fut_g = _call(jnwb.granger, x, y, order=2, signal_class=sig_cls)
    assert fut_g == [] and np.isfinite(res_g.x_to_y)
    cx, cy = _coherent_pair()
    res_psi, fut_psi = _call(jnwb.phase_slope_index, cx, cy, fs=FS, bands_hz=BAND, signal_class=sig_cls)
    assert fut_psi == [] and np.isfinite(res_psi.net)
    res_te, fut_te = _call(jnwb.transfer_entropy, x, y, n_surrogates=0, signal_class=sig_cls)
    assert fut_te == [] and np.isfinite(res_te.x_to_y)
    res_icoh, fut_icoh = _call(jnwb.imaginary_coherency, cx, cy, fs=FS, signal_class=sig_cls)
    assert fut_icoh == [] and np.isfinite(res_icoh["icoh_mean"])
    res_net, fut_net = _call(
        jnwb.directed_network, _network_signals(), method="granger", order=1, fdr=False, signal_class=sig_cls
    )
    assert fut_net == [] and res_net["labels"] == ["A", "B", "C"]
    rng = np.random.default_rng(0)
    gx = np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0])
    gy = np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0])
    rf = jnwb.map_rf_grid(
        rng.normal(size=gx.size), gx, gy, coord_unit="deg", signal_class=sig_cls, baseline=None, n_permutations=9, rng=0
    )
    assert rf.signal_class == sig_cls


@pytest.mark.parametrize(
    "mixed",
    [("spikes", "lfp"), ("ieeg", "lfp"), ("eeg", "meg"), ("spikes", "generic"), ("muae", "ieeg")],
)
def test_mixed_signal_class_pairs_always_refused(mixed):
    x, y = _signals()
    with pytest.raises(ValueError, match="never pooled"):
        jnwb.granger(x, y, order=2, signal_class=mixed)
