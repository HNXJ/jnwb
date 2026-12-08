"""Unit tests for the population trajectory analysis module."""

import warnings

import numpy as np
import pandas as pd
import pytest
from jnwb import (
    build_time_resolved_matrix,
    compute_population_trajectory,
)


class MockSession:
    """Mock matching the real OmissionSession identity convention: 'unit_id' is a per-probe
    kilosort cluster id that can have gaps relative to the row index (deliberately offset here,
    e.g. row 0 -> unit_id 5, not 1), while get_spike_times's real primary lookup is by raw
    units_df row-index position. This mirrors the real, confirmed bug found in
    jnwb.trajectory.build_time_resolved_matrix (fixed 2026-07-12): it used to pass the 'unit_id'
    column to get_spike_times instead of the row index, which silently fetched the wrong unit's
    spikes whenever kilosort ids had gaps (verified on sub-C31o_ses-230816_rec)."""
    def __init__(self):
        self.units_df = pd.DataFrame({
            'unit_id': [5, 8, 12],  # deliberately NOT equal to row index 0, 1, 2
            'area': ['V1', 'V1', 'V4'],
            'quality': ['stable_plus', 'stable', 'stable_plus']
        })
        self.epochs_df = pd.DataFrame({
            'start_time': [1.0, 2.0, 3.0, 4.0],
            'condition': ['AAAB', 'BBBA', 'AAAB', 'BBBA']
        })
        # Mock spike times, keyed by row-index position (the real identity convention),
        # NOT by the 'unit_id' column.
        self.spikes = {
            0: np.array([1.01, 1.05, 2.02, 3.01, 3.05, 4.02]),
            1: np.array([1.02, 2.03, 3.02, 4.03]),
            2: np.array([1.03, 2.04, 3.03, 4.04])
        }

    def get_units(self, quality=None, area=None):
        df = self.units_df.copy()
        if quality:
            df = df[df['quality'] == quality]
        if area:
            df = df[df['area'] == area]
        return df

    def get_spike_times(self, unit_id):
        return self.spikes.get(unit_id, np.array([]))


def test_build_time_resolved_matrix():
    session = MockSession()
    
    # Extract time resolved spike matrix for V1
    X, unit_ids, bin_centers = build_time_resolved_matrix(
        session,
        area='V1',
        epochs_df=session.epochs_df,
        time_window_ms=(0.0, 100.0),
        bin_size_ms=20.0
    )
    
    # 4 trials, 2 V1 units, 5 bins (0-20, 20-40, 40-60, 60-80, 80-100 ms)
    assert X.shape == (4, 2, 5)
    assert len(unit_ids) == 2
    # unit_ids must be the raw row-index positions (0, 1), NOT the 'unit_id' column (5, 8) --
    # regression test for the real misattribution bug fixed 2026-07-12.
    assert unit_ids == [0, 1]
    assert len(bin_centers) == 5
    assert np.allclose(bin_centers, [10.0, 30.0, 50.0, 70.0, 90.0])
    # The fetched spike counts must match each unit's OWN mocked spike train (keyed by index),
    # not another unit's -- this is exactly what the bug silently corrupted.
    assert X[:, 0, :].sum() == 6  # unit at row 0 has 6 mock spikes
    assert X[:, 1, :].sum() == 4  # unit at row 1 has 4 mock spikes


def test_build_time_resolved_matrix_refuses_a_window_that_is_not_whole_bins():
    """110 ms at 20 ms made six bins 18.3 ms wide, reported as 20 ms bins."""
    session = MockSession()
    with pytest.raises(ValueError, match=r"time_window_ms=\(0, 100\) or time_window_ms=\(0, 120\)") as err:
        build_time_resolved_matrix(session, area='V1', epochs_df=session.epochs_df,
                                   time_window_ms=(0.0, 110.0), bin_size_ms=20.0)
    # It returns counts, so the refusal names the partial bin rather than a wrong rate.
    assert "the last bin would be partial" in str(err.value) and "rate" not in str(err.value)


def test_build_time_resolved_matrix_bins_are_right_open_like_bin_spikes():
    """A spike exactly on the window end is outside ``[start, end)``; the last bin was
    closed on the right and counted it. Both boundaries are exact in binary."""
    session = MockSession()
    session.spikes = {0: np.array([1.0, 1.125]), 1: np.array([2.0625])}
    X, _, _ = build_time_resolved_matrix(session, area='V1', epochs_df=session.epochs_df,
                                         time_window_ms=(0.0, 125.0), bin_size_ms=25.0)
    assert X[0, 0].tolist() == [1, 0, 0, 0, 0]
    assert X[1, 1].tolist() == [0, 0, 1, 0, 0]
    # A one-bin window still gives a trials-by-units count matrix.
    X1, _, centers = build_time_resolved_matrix(session, area='V1', epochs_df=session.epochs_df,
                                                time_window_ms=(0.0, 125.0), bin_size_ms=125.0)
    assert X1.shape == (4, 2, 1) and X1[0, 0, 0] == 1 and centers.tolist() == [62.5]


def test_build_time_resolved_matrix_refuses_a_nan_start_time():
    """A NaN start_time made its trial count zero spikes on every unit, with no error."""
    session = MockSession()
    epochs = session.epochs_df.copy()
    epochs.loc[2, 'start_time'] = np.nan
    with pytest.raises(ValueError, match=r"build_time_resolved_matrix: start_time\[2\] is nan"):
        build_time_resolved_matrix(session, area='V1', epochs_df=epochs,
                                   time_window_ms=(0.0, 100.0), bin_size_ms=20.0)
    X, _, _ = build_time_resolved_matrix(session, area='V1', epochs_df=session.epochs_df,
                                         time_window_ms=(0.0, 100.0), bin_size_ms=20.0)
    assert X.shape == (4, 2, 5) and X[:, 0, :].sum() == 6


def test_compute_population_trajectory():
    session = MockSession()
    
    # Compute PCA trajectory
    res = compute_population_trajectory(
        session,
        area='V1',
        epochs_df=session.epochs_df,
        time_window_ms=(0.0, 100.0),
        bin_size_ms=20.0,
        n_components=2
    )
    
    assert 'trajectory' in res
    assert 'explained_variance' in res
    assert 'unit_ids' in res
    assert 'bin_centers' in res
    
    # Check shape: (n_trials, n_components, n_bins) -> (4, 2, 5)
    assert res['trajectory'].shape == (4, 2, 5)
    assert res['explained_variance_ratio'].shape == (2,)
    assert res['explained_variance_per_component'].shape == (2,)
    assert np.all((res['explained_variance_ratio'] >= 0.0) & (res['explained_variance_ratio'] <= 1.0))


def _spread_session():
    session = MockSession()
    for k in session.spikes:
        session.spikes[k] = np.sort(np.random.default_rng(k).uniform(1.0, 4.1, 40))
    session.units_df['area'] = 'V1'
    return session


def _reference_singular_values(session):
    """The z-scored matrix, built independently of the library's helpers."""
    X, _, _ = build_time_resolved_matrix(session, area='V1', epochs_df=session.epochs_df,
                                         time_window_ms=(0.0, 100.0), bin_size_ms=20.0)
    flat = X.transpose(0, 2, 1).reshape(-1, X.shape[1])
    scaled = (flat - flat.mean(axis=0)) / flat.std(axis=0)
    return np.linalg.svd(scaled, compute_uv=False), flat.shape[0]


def test_the_new_keys_carry_scikit_learns_values():
    """`explained_variance_per_component` is sklearn's `explained_variance_` and
    `explained_variance_ratio` its `explained_variance_ratio_`."""
    session = _spread_session()
    with warnings.catch_warnings():
        warnings.simplefilter("error")          # reading the new keys warns about nothing
        res = compute_population_trajectory(session, area='V1', epochs_df=session.epochs_df,
                                            time_window_ms=(0.0, 100.0), bin_ms=20.0,
                                            n_components=2)
        per_component = res['explained_variance_per_component']
        ratio = res['explained_variance_ratio']
    s, n_samples = _reference_singular_values(session)
    np.testing.assert_allclose(per_component, s[:2] ** 2 / (n_samples - 1), rtol=1e-12)
    np.testing.assert_allclose(ratio, s[:2] ** 2 / np.sum(s ** 2), rtol=1e-12)


def test_explained_variance_carries_the_per_component_variance_without_a_warning():
    """The deprecation completed in 0.2.10: `explained_variance` was the kept components'
    summed fraction and warned that it would become scikit-learn's per-component
    `explained_variance_`. It is now those values, and reading it warns about nothing."""
    session = _spread_session()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        res = compute_population_trajectory(session, area='V1', epochs_df=session.epochs_df,
                                            time_window_ms=(0.0, 100.0), bin_ms=20.0,
                                            n_components=2)
        value = res['explained_variance']
        via_get = res.get('explained_variance')
    s, n_samples = _reference_singular_values(session)
    assert value.shape == (2,) and via_get is value
    np.testing.assert_allclose(value, s[:2] ** 2 / (n_samples - 1), rtol=1e-12)
    np.testing.assert_array_equal(value, res['explained_variance_per_component'])
    # Two arrays, so changing one in place does not change the other.
    assert not np.shares_memory(value, res['explained_variance_per_component'])


def test_compute_population_trajectory_empty():
    """An explicitly requested population with no observations yields an
    *unavailable* estimate, never zero. Zeros are a point in state space like any other, so
    the fabricated version put the population at the origin and reported
    `explained_variance == 0.0` -- "PCA ran and explained nothing" rather than "PCA did not
    run". `TFRAnalyzer.average_across_channels` already answers NaN for the same condition
    (`test_analyzers_coverage.py::test_empty_layer_mask_returns_nan_not_zeros`); this is
    the package-wide policy: missing data fails loudly rather than reading as a value.
    """
    session = MockSession()

    # Area with no units
    res = compute_population_trajectory(
        session,
        area='NONEXISTENT',
        epochs_df=session.epochs_df,
        time_window_ms=(0.0, 100.0),
        bin_size_ms=20.0,
        n_components=2
    )

    assert res['trajectory'].shape == (4, 2, 5)
    assert np.all(np.isnan(res['trajectory']))
    for key in ('explained_variance', 'explained_variance_ratio',
                'explained_variance_per_component'):
        assert res[key].shape == (2,) and np.all(np.isnan(res[key]))
    assert res['unit_ids'] == []
    # Every return names its device; nothing was decomposed, so on no GPU.
    assert res['device_used'] == 'cpu'
    # The bins themselves were requested, not estimated, so they stay real.
    assert np.all(np.isfinite(res['bin_centers']))


def test_compute_population_trajectory_with_no_trials_is_nan_with_the_requested_shape():
    """No epochs is an empty trial axis, not an empty population: the trajectory keeps its
    (n_trials, n_components, n_bins) shape with no trials, and every variance is NaN."""
    session = MockSession()
    no_trials = session.epochs_df.iloc[:0]
    assert len(no_trials) == 0, "fixture must have no trials"

    res = compute_population_trajectory(
        session,
        area='V1',
        epochs_df=no_trials,
        time_window_ms=(0.0, 100.0),
        bin_size_ms=20.0,
        n_components=2,
    )

    assert res['trajectory'].shape == (0, 2, 5)
    assert res['explained_variance'].shape == (2,) and np.all(np.isnan(res['explained_variance']))
    assert res['explained_variance_ratio'].shape == (2,)
    assert np.all(np.isnan(res['explained_variance_ratio']))
    assert res['unit_ids'] == []
    assert res['device_used'] == 'cpu'
    assert np.all(np.isfinite(res['bin_centers'])) and res['bin_centers'].shape == (5,)


def test_components_that_could_not_be_estimated_are_not_zero():
    """Padding to `n_components` with 0.0 made a component that does not exist look like a
    component whose projection was measured to be zero. One unit supports one component.
    """
    session = MockSession()
    res = compute_population_trajectory(
        session,
        area='V1',
        epochs_df=session.epochs_df,
        time_window_ms=(0.0, 100.0),
        bin_size_ms=20.0,
        n_components=8,
    )
    n_real = len(res['unit_ids'])
    assert 0 < n_real < 8
    assert np.all(np.isfinite(res['trajectory'][:, :n_real, :]))
    assert np.all(np.isnan(res['trajectory'][:, n_real:, :]))
    for key in ('explained_variance', 'explained_variance_per_component',
                'explained_variance_ratio'):
        assert res[key].shape == (8,)
        assert np.all(np.isfinite(res[key][:n_real])) and np.all(np.isnan(res[key][n_real:]))


def test_a_population_with_no_variance_has_no_explained_variance_ratio():
    """`total_var == 0` is not a ratio of zero; there is no ratio."""
    session = MockSession()
    session.spikes = {k: np.array([]) for k in session.spikes}
    res = compute_population_trajectory(
        session,
        area='V1',
        epochs_df=session.epochs_df,
        time_window_ms=(0.0, 100.0),
        bin_size_ms=20.0,
        n_components=2,
    )
    for key in ('explained_variance', 'explained_variance_per_component',
                'explained_variance_ratio'):
        assert np.all(np.isnan(res[key]))


@pytest.mark.parametrize("dtype", [np.float64, np.float32])
def test_a_constant_population_has_a_nan_trajectory(dtype, monkeypatch):
    """A projection on components that do not exist is NaN, as in
    `PopulationAnalyzer.population_trajectory`; it was zero. 0.3 has a nonzero computed std."""
    import jnwb.trajectory as traj
    for c in (0.0, 0.3):
        X = np.full((4, 3, 5), c, dtype=dtype)
        monkeypatch.setattr(traj, "build_time_resolved_matrix",
                            lambda *a, _X=X, **k: (_X, [0, 1, 2], np.arange(5.0)))
        res = traj.compute_population_trajectory(None, "A", None, time_window_ms=(-1000, 2000),
                                                 n_components=2)
        assert res['trajectory'].shape == (4, 2, 5)
        assert res['trajectory'].dtype == dtype
        assert np.all(np.isnan(res['trajectory']))
        for key in ('explained_variance', 'explained_variance_per_component',
                    'explained_variance_ratio'):
            assert np.all(np.isnan(res[key]))


@pytest.mark.parametrize("dtype", [np.float64, np.float32])
def test_a_population_with_variance_keeps_its_trajectory(dtype, monkeypatch):
    """The NaN rule applies only without variance: with variance the trajectory is the one
    the decomposition gave before the rule, bit for bit."""
    import jnwb.trajectory as traj
    from jnwb._spread import zscore
    X = np.random.default_rng(0).poisson(5.0, size=(4, 3, 5)).astype(dtype)
    monkeypatch.setattr(traj, "build_time_resolved_matrix",
                        lambda *a, **k: (X, [0, 1, 2], np.arange(5.0)))
    res = traj.compute_population_trajectory(None, "A", None, time_window_ms=(-1000, 2000),
                                             n_components=2)
    Z = zscore(X.transpose(0, 2, 1).reshape(20, 3), axis=0)
    _, S, Vt = np.linalg.svd(Z, full_matrices=False)
    assert np.sum(S ** 2) > 0, "fixture must have variance"
    proj, *_ = traj._kept_components(S, Vt[:2], Z @ Vt[:2].T, 20, 2)
    want = proj.reshape(4, 5, 2).transpose(0, 2, 1)
    assert np.all(np.isfinite(want)), "fixture must project finitely"
    assert res['trajectory'].dtype == want.dtype
    np.testing.assert_array_equal(res['trajectory'], want)


def test_kept_components_leaves_the_projection_by_default():
    """Without the switch the helper returns the projection it was given, even with no
    variance; NaN is each caller's choice."""
    from jnwb.trajectory import _kept_components
    proj = np.zeros((6, 2))
    out, *_ = _kept_components(np.zeros(3), np.eye(3)[:2], proj, 6, 2)
    np.testing.assert_array_equal(out, proj)


class TestPopulationTrajectoryEstimandDivergence:
    """Discriminating tests between covariance PCA (centering only) and correlation PCA (standardization)."""

    def test_divergence_on_unequal_variance_features(self):
        """Verify that covariance PCA and correlation PCA produce mathematically distinct components and variance ratios."""
        from jnwb.analyzers import PopulationAnalyzer
        rng = np.random.default_rng(42)
        # 100 samples with 3 features of drastically different scales: 100.0, 1.0, 0.01
        X = np.column_stack([
            rng.normal(0, 100.0, 100),
            rng.normal(0, 1.0, 100),
            rng.normal(0, 0.01, 100),
        ])

        # PopulationAnalyzer.population_trajectory uses unstandardized covariance PCA
        res_cov = PopulationAnalyzer.population_trajectory(X, n_components=2)
        # Covariance PCA: feature 0 dominates first component (>99.9% of variance)
        assert res_cov['explained_variance_ratio'][0] > 0.99
        assert abs(res_cov['components'][0, 0]) > 0.99

        # Standardized correlation PCA, the recipe compute_population_trajectory applies to its
        # matrix. That function takes a session, not a matrix, so the recipe is restated here.
        from jnwb.trajectory import pin_component_signs
        scaled = (X - X.mean(axis=0)) / X.std(axis=0)
        _, S, Vt = np.linalg.svd(scaled, full_matrices=False)
        comp_corr, proj_corr = pin_component_signs(Vt[:2], scaled @ Vt[:2].T)
        ev_ratio_corr = float(np.sum(S[:2] ** 2) / np.sum(S ** 2))
        # Correlation PCA: features are standardized, so feature 0 does NOT dominate (>90%)
        # All 3 features have comparable variance (~33% each)
        assert ev_ratio_corr < 0.85
        assert abs(comp_corr[0, 0]) < 0.85

        # Projections are mathematically distinct and not equivalent
        # Standardizing changes the subspace orientation
        assert not np.allclose(res_cov['projection'], proj_corr)


class TestComputePopulationTrajectoryDeviceFallback:
    """Verify that device='cuda' on denied GPU warns via resolve_device and produces CPU results."""

    def test_denied_gpu_warns_and_computes(self, monkeypatch):
        import jnwb._backend as backend
        monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: False)

        session = MockSession()
        with pytest.warns(RuntimeWarning, match="device='cuda' was requested but no usable CUDA device was found"):
            res = compute_population_trajectory(
                session,
                area='V1',
                epochs_df=session.epochs_df,
                time_window_ms=(0.0, 100.0),
                bin_size_ms=20.0,
                n_components=2,
                device="cuda",
            )
        assert res['trajectory'].shape == (4, 2, 5)
        assert np.all((res['explained_variance_ratio'] >= 0.0) & (res['explained_variance_ratio'] <= 1.0))

    def test_a_library_that_fails_to_load_is_named_as_the_cause(self, monkeypatch):
        """After CuPy loaded its CUDA libraries, `import torch` raised the Windows
        loader's OSError and the warning said no CUDA device was found. The probe's import
        is made to raise that error here."""
        import sys

        loader_error = OSError('[WinError 127] The specified procedure could not be found. '
                               'Error loading "torch\\lib\\cusparse64_12.dll" or one of its '
                               'dependencies.')

        class _FailingTorch:
            def find_spec(self, name, path=None, target=None):
                if name == "torch":
                    raise loader_error
                return None

        monkeypatch.delitem(sys.modules, "torch", raising=False)
        monkeypatch.setattr(sys, "meta_path", [_FailingTorch(), *sys.meta_path])
        session = MockSession()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            res = compute_population_trajectory(session, area='V1', epochs_df=session.epochs_df,
                                                time_window_ms=(0.0, 100.0), bin_size_ms=20.0,
                                                n_components=2, device="cuda")
        messages = [str(w.message) for w in caught if issubclass(w.category, RuntimeWarning)]
        assert len(messages) == 1, messages
        assert "PyTorch could not load its libraries (OSError: [WinError 127]" in messages[0]
        assert "DLL conflict" in messages[0] and "import torch first" in messages[0]
        assert "no usable CUDA device" not in messages[0]
        assert res['device_used'] == 'cpu'

    def test_a_non_loader_oserror_is_shown_without_the_conflict_advice(self, monkeypatch):
        """A PermissionError on the library got the DLL-conflict advice too."""
        import sys

        class _DeniedTorch:
            def find_spec(self, name, path=None, target=None):
                if name == "torch":
                    raise PermissionError(13, "Permission denied", "libcuda.so")
                return None

        monkeypatch.delitem(sys.modules, "torch", raising=False)
        monkeypatch.setattr(sys, "meta_path", [_DeniedTorch(), *sys.meta_path])
        session = MockSession()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            res = compute_population_trajectory(session, area='V1', epochs_df=session.epochs_df,
                                                time_window_ms=(0.0, 100.0), bin_size_ms=20.0,
                                                n_components=2, device="cuda")
        messages = [str(w.message) for w in caught if issubclass(w.category, RuntimeWarning)]
        assert len(messages) == 1, messages
        assert "PyTorch raised PermissionError: [Errno 13] Permission denied: 'libcuda.so'" in messages[0]
        assert "DLL conflict" not in messages[0] and "import torch first" not in messages[0]
        assert res['device_used'] == 'cpu'


def test_trajectory_center_matches_right_open_counts_with_boundaries():
    from jnwb._bins import right_open_counts

    class _Sess:
        def __init__(self, trains):
            self._trains = trains
            self._units = pd.DataFrame({"area": ["V1"] * len(trains)}, index=list(range(len(trains))))

        def get_units(self, quality=None, area=None):
            return self._units

        def get_spike_times(self, uid):
            return self._trains[uid]

    onsets = np.array([1.0, 2.0, 3.0])
    trains = {
        0: np.array([0.9, 1.0, 1.02, 1.1, 2.05, 2.9, 3.1]),
        1: np.array([]),
    }
    sess = _Sess(trains)
    epochs_df = pd.DataFrame({"start_time": onsets})
    X, uids, centers = build_time_resolved_matrix(
        sess, "V1", epochs_df, (-100.0, 100.0), bin_size_ms=20.0, label="center"
    )
    assert uids == [0, 1]
    assert centers.shape == (10,)
    expected_u0 = right_open_counts(
        (trains[0] - o for o in onsets), -0.1, 0.1, 0.02, 10
    )
    np.testing.assert_array_equal(X[:, 0, :], expected_u0)
    np.testing.assert_array_equal(X[:, 1, :], 0.0)


