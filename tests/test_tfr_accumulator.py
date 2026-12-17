"""merge(A, B) == summarize(A union B) is the one property the whole poolable-summary design
in nwb_tfr_storage_spec.md rests on (spec Part 4 checklist). Everything else here is secondary
correctness against a direct (non-streaming) computation.
"""
import numpy as np
import pytest

from jnwb.tfr_accumulator import TFRAccumulator, assert_mergeable

_INT64_MAX = int(np.iinfo(np.int64).max)


def _summarize(trials: np.ndarray, valid: np.ndarray = None) -> TFRAccumulator:
    """Direct, one-shot summary of a (n_trials, n_ch, n_freq, n_time) complex array."""
    acc = TFRAccumulator(trials.shape[1:])
    for i in range(trials.shape[0]):
        v = None if valid is None else valid[i]
        acc.add_trial(trials[i], valid=v)
    return acc


def _random_trials(n_trials, shape, seed):
    rng = np.random.default_rng(seed)
    re = rng.normal(size=(n_trials, *shape))
    im = rng.normal(size=(n_trials, *shape))
    # give power a realistic large-mean/small-variance profile (spec's stated failure mode
    # for naive sum/sumsq) by adding a big positive offset to the real part
    re = re * 0.05 + 5.0
    return (re + 1j * im).astype(np.complex128)


class TestMergeEquivalence:
    """The load-bearing property."""

    @pytest.mark.parametrize("shape", [(3, 4, 5), (1, 1, 1), (2, 60, 500)])
    @pytest.mark.parametrize("n_a,n_b", [(10, 15), (1, 1), (0, 10), (17, 0)])
    def test_merge_equals_summarize_union(self, shape, n_a, n_b):
        trials_a = _random_trials(n_a, shape, seed=1)
        trials_b = _random_trials(n_b, shape, seed=2)
        trials_all = np.concatenate([trials_a, trials_b], axis=0) if (n_a + n_b) else np.empty((0, *shape), np.complex128)

        acc_a = _summarize(trials_a)
        acc_b = _summarize(trials_b)
        merged = acc_a.merge(acc_b)
        direct = _summarize(trials_all)

        np.testing.assert_array_equal(merged.n, direct.n)
        # mean/M2 involve floating subtraction paths that differ in ORDER between the two-pass
        # merge and the incremental Welford pass, so exact equality is not guaranteed -- but
        # they must agree to float64 tolerance.
        valid_mask = direct.n > 0
        np.testing.assert_allclose(merged.mean[valid_mask], direct.mean[valid_mask], rtol=1e-10, atol=1e-12)
        np.testing.assert_allclose(merged.M2[valid_mask], direct.M2[valid_mask], rtol=1e-8, atol=1e-10)
        np.testing.assert_allclose(merged.sum_z, direct.sum_z, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(merged.sum_unit_z, direct.sum_unit_z, rtol=1e-12, atol=1e-12)

    def test_merge_associative_three_way(self):
        """(A merge B) merge C == A merge (B merge C) == summarize(A u B u C)."""
        shape = (2, 3, 4)
        a, b, c = (_random_trials(n, shape, seed=s) for n, s in [(5, 10), (7, 20), (3, 30)])
        acc_a, acc_b, acc_c = _summarize(a), _summarize(b), _summarize(c)

        left = acc_a.merge(acc_b).merge(acc_c)
        right = acc_a.merge(acc_b.merge(acc_c))
        direct = _summarize(np.concatenate([a, b, c], axis=0))

        for name in ("n", "mean", "M2", "sum_z", "sum_unit_z"):
            l, r, d = getattr(left, name), getattr(right, name), getattr(direct, name)
            np.testing.assert_allclose(l, r, rtol=1e-8, atol=1e-10)
            np.testing.assert_allclose(l, d, rtol=1e-8, atol=1e-10)

    def test_merge_with_masked_invalid_trials(self):
        shape = (2, 2, 2)
        trials = _random_trials(20, shape, seed=42)
        valid = np.ones((20, *shape), dtype=bool)
        # invalidate a different subset of bins on different trials -- exercises per-bin n
        rng = np.random.default_rng(0)
        valid &= rng.random((20, *shape)) > 0.3

        acc_a = _summarize(trials[:12], valid[:12])
        acc_b = _summarize(trials[12:], valid[12:])
        merged = acc_a.merge(acc_b)
        direct = _summarize(trials, valid)

        np.testing.assert_array_equal(merged.n, direct.n)
        mask = direct.n > 0
        np.testing.assert_allclose(merged.mean[mask], direct.mean[mask], rtol=1e-9, atol=1e-11)

    def test_merge_refuses_a_shape_mismatch_and_names_both_shapes(self):
        """A (1, 3, 4) accumulator broadcast against (2, 3, 4) and counted 2 in every cell."""
        acc_a = _summarize(_random_trials(1, (2, 3, 4), seed=3))
        acc_b = _summarize(_random_trials(1, (1, 3, 4), seed=4))
        assert acc_a.shape != acc_b.shape, "fixture must give the two accumulators different shapes"

        with pytest.raises(ValueError, match=r"\(2, 3, 4\).*\(1, 3, 4\)"):
            acc_a.merge(acc_b)
        with pytest.raises(ValueError, match=r"\(1, 3, 4\).*\(2, 3, 4\)"):
            acc_b.merge(acc_a)


class TestPerBinN:
    """Spec 2.4: n must be an array, not a scalar -- per-bin counts must differ correctly."""

    def test_n_varies_per_bin_with_partial_validity(self):
        shape = (2, 2)
        acc = TFRAccumulator(shape)
        z1 = np.ones(shape, dtype=complex)
        valid1 = np.array([[True, False], [True, True]])
        acc.add_trial(z1, valid1)
        z2 = np.ones(shape, dtype=complex) * 2
        valid2 = np.array([[True, True], [False, True]])
        acc.add_trial(z2, valid2)

        expected_n = np.array([[2, 1], [1, 2]])
        np.testing.assert_array_equal(acc.n, expected_n)


class TestDerivedQuantities:
    def test_power_var_sem_against_direct_formula(self):
        shape = (2, 2, 2)
        trials = _random_trials(30, shape, seed=7)
        acc = _summarize(trials)

        power = np.abs(trials) ** 2
        expected_mean = power.mean(axis=0)
        expected_var = power.var(axis=0, ddof=1)
        expected_sem = np.sqrt(expected_var / trials.shape[0])

        np.testing.assert_allclose(acc.power(), expected_mean, rtol=1e-9)
        # The trial-averaged marker changes no value, and asarray returns a plain ndarray.
        assert type(np.asarray(acc.power())) is np.ndarray
        assert np.array_equal(np.asarray(acc.power()), acc.mean)
        np.testing.assert_allclose(acc.var(), expected_var, rtol=1e-8)
        np.testing.assert_allclose(acc.sem(), expected_sem, rtol=1e-8)

    def test_evoked_and_itc_against_direct_formula(self):
        shape = (2, 3)
        trials = _random_trials(25, shape, seed=8)
        acc = _summarize(trials)

        expected_evoked = np.abs(trials.mean(axis=0)) ** 2
        unit_z = trials / np.abs(trials)
        expected_itc = np.abs(unit_z.mean(axis=0))

        np.testing.assert_allclose(acc.evoked(), expected_evoked, rtol=1e-9)
        np.testing.assert_allclose(acc.itc(), expected_itc, rtol=1e-9)
        # ITC is bounded in [0, 1] by construction
        assert np.all(acc.itc() <= 1.0 + 1e-9)
        assert np.all(acc.itc() >= 0.0)

    def test_itc_is_one_for_perfectly_phase_locked_trials(self):
        """Every trial has identical phase -> ITC must be exactly 1 (ceiling case)."""
        shape = (2, 2)
        acc = TFRAccumulator(shape)
        phase = np.exp(1j * 0.7)
        for _ in range(10):
            acc.add_trial(np.full(shape, phase * 3.0))
        np.testing.assert_allclose(acc.itc(), np.ones(shape), atol=1e-10)

    def test_itc_is_near_zero_for_uniform_random_phase(self):
        """Many trials, uniformly random phase -> ITC -> 0 (floor case, statistical)."""
        shape = (1, 1)
        acc = TFRAccumulator(shape)
        rng = np.random.default_rng(123)
        n = 5000
        phases = rng.uniform(0, 2 * np.pi, n)
        for p in phases:
            acc.add_trial(np.array([[np.exp(1j * p) * 2.0]]))
        assert acc.itc()[0, 0] < 0.05  # expected ~1/sqrt(n) ~ 0.014

    def test_a_cell_no_valid_trial_reached_has_no_estimate(self):
        """n == 0 is missing data: every derived quantity is NaN there, never 0.0, and the
        cells a trial did reach are unchanged by the mask."""
        shape = (2, 3)
        trials = _random_trials(4, shape, seed=9)
        valid = np.ones((4, *shape), bool)
        valid[:, 0, 0] = False
        acc = _summarize(trials, valid)
        empty = acc.n == 0
        assert empty.sum() == 1
        for name, value in (("power", acc.power()), ("mean", acc.mean), ("evoked", acc.evoked()),
                            ("itc", acc.itc()), ("var", acc.var()), ("sem", acc.sem())):
            assert np.all(np.isnan(value[empty])), name
            assert np.all(np.isfinite(value[~empty])), name
        np.testing.assert_allclose(acc.power()[~empty], (np.abs(trials) ** 2).mean(axis=0)[~empty])

    def test_mean_round_trip_keeps_an_empty_cell_fillable(self):
        """`acc.mean = acc.mean` must not store the NaN the getter reports at n == 0 into the
        running mean, or a later trial or merge can never fill that cell."""
        shape = (2, 3)
        trials = _random_trials(5, shape, seed=4)
        valid = np.ones((5, *shape), bool)
        valid[:4, 0, 0] = False  # only the last trial reaches (0, 0)
        expected = _summarize(trials, valid).power()

        acc = _summarize(trials[:4], valid[:4])
        acc.mean[0, 1] = -1.0  # a copy: writes nothing through
        before = acc.power()
        acc.mean = acc.mean
        np.testing.assert_array_equal(acc.power(), before)
        other = _summarize(trials[4:], valid[4:])

        merged = acc.merge(other)
        reverse = other.merge(acc)
        acc.add_trial(trials[4], valid=valid[4])
        for got in (acc.power(), merged.power(), reverse.power()):
            assert np.isfinite(got[0, 0])
            np.testing.assert_allclose(got, expected, rtol=1e-12)

    @pytest.mark.parametrize("order", [("M2", "mean", "n", "sum_unit_z", "sum_z"),
                                       ("n", "M2", "mean", "sum_unit_z", "sum_z")])
    def test_a_reload_restores_power_whatever_order_mean_and_n_are_set(self, order):
        """h5py iterates keys by name, so a restore loop sets `mean` before `n`; the setter must
        not read the fresh accumulator's zero `n` as every cell being empty. A cell with trials
        whose mean is NaN (an infinite sample declared valid) must reload as NaN, not 0.0."""
        shape = (2, 3)
        trials = _random_trials(4, shape, seed=6)
        trials[0, 0, 1] = np.inf
        valid = np.ones((4, *shape), bool)
        valid[:, 1, 2] = False
        acc = _summarize(trials, valid)
        assert np.isnan(acc.power()[0, 1]) and acc.n[0, 1] == 4
        saved = {name: np.array(getattr(acc, name)) for name in order}

        restored = TFRAccumulator(shape)
        for name in order:
            setattr(restored, name, saved[name])
        np.testing.assert_array_equal(restored.power(), acc.power())
        assert np.isnan(restored.power()[1, 2]) and np.isnan(restored.power()[0, 1])


def _baselines(n_trials, shape, seed):
    """Per-trial baseline power, unequal across trials so the two estimands differ."""
    rng = np.random.default_rng(seed)
    return rng.uniform(0.5, 3.0, size=(n_trials, *shape))


def _summarize_ratios(trials, baselines, valid=None):
    acc = TFRAccumulator(trials.shape[1:])
    for i in range(trials.shape[0]):
        v = None if valid is None else valid[i]
        acc.add_trial(trials[i], valid=v, baseline=baselines[i])
    return acc


class TestPerTrialRatios:
    """`add_trial(baseline=)` keeps the per-trial ratio sum that `mean_of_ratios()` reads."""

    def test_mean_of_ratios_against_direct_formula_under_a_mask(self):
        shape = (2, 3, 4)
        trials = _random_trials(9, shape, seed=11)
        baselines = _baselines(9, shape, seed=12)
        valid = np.random.default_rng(13).random((9, *shape)) > 0.3
        valid[:, 0, 0, 0] = False
        acc = _summarize_ratios(trials, baselines, valid)

        reached = acc.n > 0
        ratios = np.where(valid, np.abs(trials) ** 2 / baselines, np.nan)
        expected = np.nanmean(ratios[:, reached], axis=0)
        np.testing.assert_allclose(acc.mean_of_ratios()[reached], expected, rtol=1e-12)
        assert np.isnan(acc.mean_of_ratios()[0, 0, 0])
        mean_baseline = np.nanmean(np.where(valid, baselines, np.nan)[:, reached], axis=0)
        ratio_of_means = acc.power()[reached] / mean_baseline
        assert np.max(np.abs(acc.mean_of_ratios()[reached] - ratio_of_means)) > 0.05

    def test_a_broadcast_baseline_equals_the_full_one(self):
        shape = (2, 3, 4)
        trials = _random_trials(5, shape, seed=14)
        per_freq = _baselines(5, (2, 3, 1), seed=15)
        narrow = _summarize_ratios(trials, per_freq)
        full = _summarize_ratios(trials, np.broadcast_to(per_freq, (5, *shape)))
        np.testing.assert_array_equal(narrow.mean_of_ratios(), full.mean_of_ratios())

    @pytest.mark.parametrize("split", [0, 1, 6, 12])
    def test_merge_equals_summarize_union(self, split):
        shape = (2, 2, 3)
        trials = _random_trials(12, shape, seed=16)
        baselines = _baselines(12, shape, seed=17)
        valid = np.random.default_rng(18).random((12, *shape)) > 0.2
        a = _summarize_ratios(trials[:split], baselines[:split], valid[:split])
        b = _summarize_ratios(trials[split:], baselines[split:], valid[split:])
        direct = _summarize_ratios(trials, baselines, valid)
        for merged in (a.merge(b), b.merge(a)):
            mask = direct.n > 0
            np.testing.assert_allclose(
                merged.mean_of_ratios()[mask], direct.mean_of_ratios()[mask], rtol=1e-12
            )
            assert np.all(np.isnan(merged.mean_of_ratios()[~mask]))

    def test_no_baseline_means_no_estimate(self):
        acc = _summarize(_random_trials(3, (2, 2), seed=19))
        assert acc.sum_ratio is None
        with pytest.raises(ValueError, match="no trial carried a baseline"):
            acc.mean_of_ratios()

    def test_trials_must_agree_on_carrying_a_baseline(self):
        shape = (2, 2)
        trials = _random_trials(2, shape, seed=20)
        without = _summarize(trials[:1])
        before = (without.n.copy(), without.power().copy())
        with pytest.raises(ValueError, match="earlier trials were added without a baseline"):
            without.add_trial(trials[1], baseline=np.ones(shape))
        # A refused trial changes nothing.
        np.testing.assert_array_equal(without.n, before[0])
        np.testing.assert_array_equal(without.power(), before[1])

        carrying = _summarize_ratios(trials[:1], np.ones((1, *shape)))
        with pytest.raises(ValueError, match="earlier trials carried a baseline"):
            carrying.add_trial(trials[1])
        with pytest.raises(ValueError, match="refusing to merge"):
            carrying.merge(without)
        with pytest.raises(ValueError, match="refusing to merge"):
            without.merge(carrying)
        # An accumulator with no trial pools with either.
        empty = TFRAccumulator(shape)
        np.testing.assert_array_equal(
            empty.merge(carrying).mean_of_ratios(), carrying.mean_of_ratios()
        )

    @pytest.mark.parametrize("bad,match", [
        (np.full((2, 2), 1.0 + 1.0j), "complex"),
        (np.full((2, 2), -1.0), "negative"),
    ])
    def test_a_baseline_that_is_not_power_is_refused(self, bad, match):
        acc = TFRAccumulator((2, 2))
        with pytest.raises(ValueError, match=match):
            acc.add_trial(_random_trials(1, (2, 2), seed=21)[0], baseline=bad)
        assert acc.sum_ratio is None and not acc.n.any()

    def test_a_zero_baseline_raises_at_a_valid_cell_and_is_ignored_at_an_invalid_one(self):
        z = _random_trials(1, (2, 2), seed=25)[0]
        baseline = np.array([[1.0, 0.0], [2.0, 4.0]])
        acc = TFRAccumulator((2, 2))
        with pytest.raises(ValueError, match="zero at a valid cell"):
            acc.add_trial(z, baseline=baseline)
        assert acc.sum_ratio is None and not acc.n.any()

        valid = np.array([[True, False], [True, True]])
        acc.add_trial(z, valid=valid, baseline=baseline)
        expected = np.where(valid, np.abs(z) ** 2 / np.where(valid, baseline, 1.0), np.nan)
        np.testing.assert_allclose(acc.mean_of_ratios(), expected, rtol=1e-12)

    def test_an_infinite_baseline_raises_at_a_valid_cell_and_is_ignored_at_an_invalid_one(self):
        z = _random_trials(1, (2, 2), seed=25)[0]
        baseline = np.array([[1.0, np.inf], [2.0, 4.0]])
        acc = TFRAccumulator((2, 2))
        with pytest.raises(ValueError, match="baseline is infinite"):
            acc.add_trial(z, baseline=baseline)
        assert acc.sum_ratio is None and not acc.n.any()

        valid = np.array([[True, False], [True, True]])
        acc.add_trial(z, valid=valid, baseline=baseline)
        expected = np.where(valid, np.abs(z) ** 2 / np.where(valid, baseline, 1.0), np.nan)
        np.testing.assert_allclose(acc.mean_of_ratios(), expected, rtol=1e-12)

    def test_a_subnormal_baseline_whose_ratio_overflows_raises(self):
        z = np.full((2, 2), 3.0 + 0.0j)
        acc = TFRAccumulator((2, 2))
        with pytest.raises(ValueError, match="overflows"):
            acc.add_trial(z, baseline=np.array([[1.0, 5e-324], [2.0, 4.0]]))
        assert acc.sum_ratio is None and not acc.n.any()
        # A small baseline whose ratio stays in range is still a number.
        acc.add_trial(z, baseline=np.full((2, 2), 1e-300))
        assert np.all(np.isfinite(acc.mean_of_ratios()))

    def test_a_masked_zero_baseline_gives_the_stacked_omit_result_and_an_unmasked_one_raises(self):
        import jnwb

        shape = (2, 3, 4)
        trials = _random_trials(5, shape, seed=26)
        baselines = _baselines(5, shape, seed=27)
        valid = np.ones((5, *shape), bool)
        baselines[2, 0, 1, 2] = 0.0
        valid[2, 0, 1, 2] = False
        power = np.abs(trials) ** 2

        streamed = jnwb.to_db(_summarize_ratios(trials, baselines, valid).mean_of_ratios())
        stacked = jnwb.aggregate_to_db(np.where(valid, power, np.nan), baselines,
                                       how="mean_of_ratios", aggregate_over=0, nan_policy="omit")
        np.testing.assert_allclose(streamed, stacked, rtol=1e-12)

        with pytest.raises(ValueError, match="zero"):
            _summarize_ratios(trials, baselines)
        with pytest.raises(ValueError, match="zero"):
            jnwb.aggregate_to_db(power, baselines, how="mean_of_ratios", aggregate_over=0,
                                 nan_policy="omit")

    def test_a_baseline_of_fewer_dimensions_is_refused_when_the_counts_are_equal(self):
        """A per-frequency (n_freqs,) baseline would divide along time when n_freqs == n_times."""
        acc = TFRAccumulator((2, 3, 3))
        z = _random_trials(1, (2, 3, 3), seed=24)[0]
        with pytest.raises(ValueError, match=r"baseline\[:, None\]"):
            acc.add_trial(z, baseline=np.array([1.0, 2.0, 4.0]))
        assert acc.sum_ratio is None and not acc.n.any()

    def test_a_first_trial_that_raises_leaves_nothing_behind(self):
        acc = TFRAccumulator((2, 2))
        z = _random_trials(1, (2, 2), seed=22)[0]
        with pytest.raises(ValueError):
            acc.add_trial(z, valid=np.ones((3, 3), bool), baseline=np.ones((2, 2)))
        assert acc.sum_ratio is None and not acc.n.any()
        acc.add_trial(z)  # still free to run without baselines

    def test_write_stores_the_ratio_sum(self, tmp_path):
        import h5py

        shape = (2, 3, 4)
        acc = _summarize_ratios(_random_trials(6, shape, seed=22), _baselines(6, shape, seed=23))
        with h5py.File(tmp_path / "summary.h5", "w") as f:
            acc.write(f.create_group("g"), dict(TestAssertMergeable.BASE))
        with h5py.File(tmp_path / "summary.h5", "r") as f:
            assert f["g"]["sum_ratio"].dtype == np.float32
            np.testing.assert_allclose(f["g"]["sum_ratio"][:], acc.sum_ratio, rtol=1e-6)


class TestNumericalStability:
    """Spec's stated reason to prefer Chan/Welford over sum/sumsq: catastrophic cancellation
    on large-mean/small-variance power, which is the typical TFR profile."""

    def test_small_variance_large_mean_no_cancellation(self):
        rng = np.random.default_rng(99)
        true_mean = 1e6
        true_std = 1.0  # variance is ~1e-12 relative to mean^2
        n = 500
        vals = rng.normal(true_mean, true_std, n)
        # construct trials whose |z|^2 equals `vals` exactly: z = sqrt(vals) real
        z = np.sqrt(vals).reshape(n, 1).astype(complex)

        acc = _summarize(z)
        naive_var = np.sum((vals - vals.mean()) ** 2) / (n - 1)

        assert acc.var()[0] == pytest.approx(naive_var, rel=1e-6)
        assert acc.var()[0] == pytest.approx(true_std**2, rel=0.2)


class TestAssertMergeable:
    BASE = dict(
        freqs=np.array([4.0, 8.0, 14.0]), times=np.array([0.0, 0.1, 0.2]),
        baseline_window=(-0.2, 0.0), baseline_method="db_ratio",
        tfr_method="morlet", preproc_version="abc123",
        unit="dB", log_scaled=True,
    )

    def test_identical_attrs_do_not_raise(self):
        assert_mergeable(self.BASE, dict(self.BASE))

    def test_missing_required_key_raises(self):
        b = dict(self.BASE)
        del b["preproc_version"]
        with pytest.raises(KeyError):
            assert_mergeable(self.BASE, b)

    @pytest.mark.parametrize("key,other_val", [
        ("tfr_method", "hilbert"),
        ("preproc_version", "def456"),
        ("baseline_method", "zscore"),
        ("unit", "power"),
        ("log_scaled", False),
    ])
    def test_mismatched_value_raises(self, key, other_val):
        b = dict(self.BASE)
        b[key] = other_val
        with pytest.raises(ValueError, match="refusing to merge"):
            assert_mergeable(self.BASE, b)

    def test_mismatched_array_valued_attr_raises(self):
        b = dict(self.BASE)
        b["freqs"] = np.array([4.0, 8.0, 15.0])  # one value differs
        with pytest.raises(ValueError, match="refusing to merge"):
            assert_mergeable(self.BASE, b)


class TestWriteRoundTrip:
    def test_write_produces_expected_datasets_and_dtypes(self, tmp_path):
        import h5py

        shape = (2, 3, 4)
        trials = _random_trials(15, shape, seed=55)
        acc = _summarize(trials)
        meta = dict(TestAssertMergeable.BASE, session_id="sub-test_ses-1")

        with h5py.File(tmp_path / "summary.h5", "w") as f:
            g = f.create_group("test_group")
            acc.write(g, meta)

        with h5py.File(tmp_path / "summary.h5", "r") as f:
            g = f["test_group"]
            assert g["n"].dtype == np.int32
            assert g["mean"].dtype == np.float32
            assert g["M2"].dtype == np.float32
            assert g["sum_z"].dtype == np.complex64
            assert g["sum_unit_z"].dtype == np.complex64
            for name in ("n", "mean", "M2", "sum_z", "sum_unit_z"):
                assert g[name].shape == shape
                assert g[name].compression == "gzip"
                assert g[name].compression_opts == 1
                assert g[name].shuffle is True
            assert g.attrs["tfr_method"] == "morlet"
            assert g.attrs["session_id"] == "sub-test_ses-1"

            # values survive the float32/complex64 downcast to a sane tolerance
            np.testing.assert_allclose(g["mean"][:], acc.mean, rtol=1e-6)
            np.testing.assert_allclose(g["sum_z"][:], acc.sum_z, rtol=1e-6)

    def test_a_reloaded_summary_keeps_accumulating_in_double_precision(self, tmp_path):
        import h5py

        shape = (2, 3, 4)
        trials = _random_trials(4, shape, seed=56)
        baselines = _baselines(4, shape, seed=57)
        acc = _summarize_ratios(trials[:3], baselines[:3])
        with h5py.File(tmp_path / "summary.h5", "w") as f:
            acc.write(f.create_group("g"), dict(TestAssertMergeable.BASE))
        restored = TFRAccumulator(shape)
        with h5py.File(tmp_path / "summary.h5", "r") as f:
            stored = {name: f["g"][name][:] for name in f["g"]}
        for name, value in stored.items():
            setattr(restored, name, value)
        z = trials[3]
        restored.add_trial(z, baseline=baselines[3])

        # The same update formed in double precision from the stored values. A float32
        # accumulator rounds each sum near 6e-8 relative, far outside rtol=1e-12.
        p = np.abs(z) ** 2
        n1 = stored["n"].astype(np.int64) + 1
        delta = p - stored["mean"].astype(np.float64)
        mean1 = stored["mean"].astype(np.float64) + delta / n1
        np.testing.assert_allclose(
            restored.M2, stored["M2"].astype(np.float64) + delta * (p - mean1), rtol=1e-12)
        np.testing.assert_allclose(
            restored.sum_unit_z, stored["sum_unit_z"].astype(np.complex128) + z / np.abs(z),
            rtol=1e-12)
        np.testing.assert_allclose(
            restored.sum_ratio, stored["sum_ratio"].astype(np.float64) + p / baselines[3],
            rtol=1e-12)
        np.testing.assert_allclose(
            restored.sum_z, stored["sum_z"].astype(np.complex128) + z, rtol=1e-12)
        for name, dtype in (("n", np.int64), ("M2", np.float64), ("sum_z", np.complex128),
                            ("sum_unit_z", np.complex128), ("sum_ratio", np.float64)):
            assert getattr(restored, name).dtype == dtype, name

    def test_merging_reloaded_counts_does_not_overflow_int32(self):
        """write() stores n as int32; merge multiplies the two counts, 50000**2 > 2**31."""
        count = 50_000
        a, b = TFRAccumulator((1,)), TFRAccumulator((1,))
        for acc, mean, m2 in ((a, 2.0, 3.0), (b, 5.0, 7.0)):
            acc.n = np.array([count], np.int32)
            acc.mean = np.array([mean], np.float32)
            acc.M2 = np.array([m2], np.float32)
        merged = a.merge(b)
        # Chan et al. with int64 counts: M2a + M2b + delta**2 * na * nb / (na + nb).
        expected = 3.0 + 7.0 + 3.0**2 * (count * count) / (2 * count)
        np.testing.assert_allclose(merged.M2, [expected], rtol=1e-12)
        assert merged.n.dtype == np.int64 and merged.n[0] == 2 * count

    @pytest.mark.parametrize("bad", [2.7, np.array([3.0, 2.5]), np.nan, np.inf])
    def test_a_count_that_is_not_a_whole_number_is_refused(self, bad):
        acc = TFRAccumulator((2,))
        for whole in (3.0, np.array([3.0, 4.0], np.float32), 5, np.array([6, 7], np.int32)):
            acc.n = whole
            assert acc.n.dtype == np.int64
            np.testing.assert_array_equal(acc.n, np.asarray(whole).astype(np.int64))
        acc.n = np.zeros(2, np.int64)
        with pytest.raises(ValueError, match="integral"):
            acc.n = bad
        np.testing.assert_array_equal(acc.n, [0, 0])

    @pytest.mark.parametrize("bad", [
        -1, np.array([2, -3]), -1.0, True, np.array([True, False]),
        2**63, np.uint64(2**64 - 1), np.array([1, 2**63], np.uint64), 1e19,
        2.0**63, np.array([-1, 1], dtype=object), np.array([2.5], dtype=object), 2**64,
        np.array([True], dtype=object), np.array([2**63], dtype=object),
    ], ids=["neg-int", "neg-array", "neg-float", "bool", "bool-array", "int-2**63",
            "uint64-max", "uint64-array", "float-1e19", "float-2**63", "object-negative",
            "object-float", "int-2**64", "object-bool", "object-2**63"])
    def test_a_negative_boolean_or_out_of_range_count_is_refused(self, bad):
        """A cast read True as 1, wrapped uint64 2**64-1 to -1 and raised OverflowError past
        int64; each is a count no trial loop can produce."""
        acc = TFRAccumulator((2,))
        acc.n = np.array([4, 5])
        with pytest.raises(ValueError, match="integral"):
            acc.n = bad
        np.testing.assert_array_equal(acc.n, [4, 5])
        acc.n = np.array([_INT64_MAX, 0], np.uint64)
        assert acc.n.dtype == np.int64 and int(acc.n[0]) == _INT64_MAX

    def test_an_object_array_of_python_ints_is_stored_as_int64(self):
        acc = TFRAccumulator((2,))
        acc.n = np.array([_INT64_MAX, 0], dtype=object)
        assert acc.n.dtype == np.int64
        np.testing.assert_array_equal(acc.n, np.array([_INT64_MAX, 0], np.int64))

    def test_assigned_counts_are_a_copy(self):
        acc = TFRAccumulator((2,))
        counts = np.array([3, 4], np.int64)
        acc.n = counts
        assert not np.shares_memory(acc.n, counts)
        counts[0] = 99
        np.testing.assert_array_equal(acc.n, [3, 4])

    def test_an_integer_trial_is_cast_before_any_state_changes(self):
        shape = (2, 3)
        z_int = np.arange(1, 7).reshape(shape)
        as_int, as_complex = TFRAccumulator(shape), TFRAccumulator(shape)
        as_int.add_trial(z_int)
        as_complex.add_trial(z_int.astype(np.complex128))
        for name in ("n", "mean", "M2", "sum_z", "sum_unit_z"):
            np.testing.assert_array_equal(getattr(as_int, name), getattr(as_complex, name))


def _trial_mean_power():
    acc = TFRAccumulator((2, 3, 4))
    rng = np.random.default_rng(0)
    for _ in range(3):
        acc.add_trial(rng.standard_normal((2, 3, 4)) + 1j * rng.standard_normal((2, 3, 4)))
    return acc, acc.power()


class TestTrialMeanMarkReachesNesting:
    """The trial-mean check read a list one level deep: `[[P[0]], [P[1]]]` and a list of
    memoryviews passed `aggregate_to_db(how="mean_of_ratios")`."""

    @pytest.mark.parametrize("form", [
        lambda P: [[P[0]], [P[1]]],
        lambda P: [memoryview(P[0]), memoryview(P[1])],
        lambda P: ([[memoryview(P[0])]], [[memoryview(P[1])]]),
        lambda P: [[np.asarray(P)[0]], [np.asarray(P)[1]]],
    ], ids=["nested_rows", "list_of_memoryviews", "tuple_nested_memoryviews", "nested_plain_views"])
    def test_a_nested_form_is_refused(self, form):
        from jnwb.spectral import aggregate_to_db

        _, P = _trial_mean_power()
        with pytest.raises(ValueError, match="needs per-trial power"):
            aggregate_to_db(form(P), 1.0, how="mean_of_ratios")

    def test_a_nested_copy_is_not_refused(self):
        from jnwb.spectral import aggregate_to_db

        _, P = _trial_mean_power()
        copy = [[np.array(P[0], copy=True)], [np.array(P[1], copy=True)]]
        assert np.all(np.isfinite(aggregate_to_db(copy, 1.0, how="mean_of_ratios")))


class TestMeanIsACopy:
    """`TFRAccumulator.mean` returns a copy, so item assignment does not write through;
    the docstring says so."""

    def test_item_assignment_does_not_write_through(self):
        acc, before = _trial_mean_power()
        acc.mean[...] = 0.0
        np.testing.assert_array_equal(acc.power(), before)
        assert "returns a copy" in " ".join(TFRAccumulator.mean.__doc__.lower().split())


class TestFlatChunkedUniformParity:
    """1D flat L2/L3-chunked and lazy-uniform-n paths match full-tensor references."""

    @pytest.mark.parametrize("dtype", [np.complex64, np.complex128])
    def test_large_uniform_and_midstream_nan_fallback_parity(self, dtype):
        rng = np.random.default_rng(202011)
        shape = (4, 10, 2000)  # 80,000 >= 65,536 triggers _add_trial_flat_uniform
        z1 = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(dtype)
        z2 = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(dtype)
        z2[2, 3, 500] = np.nan + 0j  # trigger mid-stream fallback to materialized _n
        z2[0, 0, 0] = 0.0 + 0.0j     # zero-magnitude cell

        acc_fast = TFRAccumulator(shape)
        acc_fast.add_trial(z1)
        assert acc_fast._n_uniform == 1
        acc_fast.add_trial(z2)
        assert acc_fast._n_uniform is None

        z1_d = z1.astype(np.complex128)
        z2_d = z2.astype(np.complex128)
        v1 = np.isfinite(z1_d.real) & np.isfinite(z1_d.imag)
        v2 = np.isfinite(z2_d.real) & np.isfinite(z2_d.imag)
        p_stack = np.where(np.stack([v1, v2]), np.abs(np.stack([z1_d, z2_d])) ** 2, np.nan)
        with np.errstate(invalid="ignore"):
            ref_power = np.nanmean(p_stack, axis=0)
            ref_var = np.nanvar(p_stack, axis=0, ddof=1)

        np.testing.assert_allclose(acc_fast.power(), ref_power, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(acc_fast.var(), ref_var, rtol=1e-10, atol=1e-12)
        assert acc_fast.n[2, 3, 500] == 1 and acc_fast.n[0, 0, 0] == 2

    def test_large_with_baseline_and_non_contiguous_parity(self):
        rng = np.random.default_rng(202012)
        shape = (4, 10, 2000)
        z_base = (rng.standard_normal((4, 10, 4000)) + 1j * rng.standard_normal((4, 10, 4000)))[:, :, ::2]
        assert not z_base.flags.c_contiguous
        b = np.full((4, 10, 1), 2.5, dtype=np.float64)

        acc = TFRAccumulator(shape)
        acc.add_trial(z_base, baseline=b)
        ref_power = np.abs(z_base) ** 2 / b
        np.testing.assert_allclose(acc.mean_of_ratios(), ref_power, rtol=1e-12, atol=1e-12)
        merged = acc.merge(acc)
        np.testing.assert_allclose(merged.power(), np.abs(z_base) ** 2, rtol=1e-12, atol=1e-12)

    @pytest.mark.parametrize("shape", [(2, 2), (4, 10, 2000)])
    def test_subnormal_magnitude_itc_finite_in_direct_and_chunked_paths(self, shape):
        """Subnormal |z| must normalize cleanly without 1/mag -> inf overflow."""
        z = np.full(shape, 1e-310 + 0j, dtype=np.complex128)
        acc = TFRAccumulator(shape)
        acc.add_trial(z)
        assert np.all(np.isfinite(acc.sum_unit_z))
        np.testing.assert_allclose(acc.sum_unit_z, 1.0 + 0j, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(acc.itc(), 1.0, rtol=1e-12, atol=1e-12)


class TestTFRAccumulatorShapeAndWrite:
    def test_add_trial_rejects_mismatched_shape(self):
        acc = TFRAccumulator(shape=(4, 10))
        with pytest.raises(ValueError, match="must match accumulator shape"):
            acc.add_trial(np.ones((4, 11), dtype=np.complex128))
        with pytest.raises(ValueError, match="must match accumulator shape"):
            acc.add_trial(np.ones((2, 4, 10), dtype=np.complex128))

    @pytest.mark.parametrize("shape", [(64,), (8, 64), (3, 8, 64)])
    def test_write_supports_1d_2d_3d(self, shape):
        import io
        import h5py

        rng = np.random.default_rng(11)
        acc = TFRAccumulator(shape=shape)
        z = rng.standard_normal(shape) + 1j * rng.standard_normal(shape)
        acc.add_trial(z)

        buf = io.BytesIO()
        with h5py.File(buf, "w") as f:
            grp = f.create_group("tfr")
            acc.write(grp, {"unit": "uV"})
            assert grp["n"].shape == shape
            assert grp["mean"].shape == shape
            assert grp.attrs["unit"] == "uV"

    def test_write_volt_scale_m2_auto_preserves_variance_and_from_h5_roundtrips(self):
        """F7: small Volt-scale M2 (~1e-40) auto-selects float64 instead of underflowing to 0 in float32."""
        import io
        import h5py

        rng = np.random.default_rng(77)
        acc = TFRAccumulator(shape=(2, 3, 4))
        for _ in range(5):
            z = (rng.standard_normal((2, 3, 4)) + 1j * rng.standard_normal((2, 3, 4))) * 1e-10
            acc.add_trial(z)
        assert np.all(acc.var() > 0.0)

        buf = io.BytesIO()
        with h5py.File(buf, "w") as f:
            grp = f.create_group("tfr_v")
            acc.write(grp, {"unit": "V"})
            assert grp["M2"].dtype == np.float64
            assert grp.attrs["m2_dtype"] == "float64"
            loaded, meta = TFRAccumulator.from_h5(grp)
        assert meta["unit"] == "V"
        np.testing.assert_allclose(loaded.var(), acc.var(), rtol=1e-12)
        np.testing.assert_allclose(loaded.sem(), acc.sem(), rtol=1e-12)

        buf2 = io.BytesIO()
        with h5py.File(buf2, "w") as f:
            grp2 = f.create_group("tfr_f32")
            with pytest.warns(RuntimeWarning, match="underflow"):
                acc.write(grp2, {"unit": "V"}, m2_dtype="float32")

    def test_from_h5_refuses_negative_counts(self):
        """21-00: TFRAccumulator.from_h5 validates n via the n setter rather than bypassing it."""
        import io
        import h5py

        acc = TFRAccumulator(shape=(2, 2))
        acc.add_trial(np.ones((2, 2), dtype=np.complex128))
        buf = io.BytesIO()
        with h5py.File(buf, "w") as f:
            grp = f.create_group("bad_n")
            acc.write(grp, {"unit": "V"})
            grp["n"][...] = -1
            with pytest.raises(ValueError):
                TFRAccumulator.from_h5(grp)

    def test_chunked_baseline_failure_on_later_slice_is_atomic(self):
        """32-08: failing baseline on slice > 0 leaves accumulator state completely untouched."""
        shape = (4, 10, 2000)  # >= 65536 triggers _add_trial_chunked
        rng = np.random.default_rng(123)
        z = rng.standard_normal(shape) + 1j * rng.standard_normal(shape)
        b = np.ones(shape, dtype=np.float64)
        b[3, 5, 100] = 0.0

        acc = TFRAccumulator(shape)
        with pytest.raises(ValueError, match="baseline is zero"):
            acc.add_trial(z, baseline=b)
        assert acc._n_uniform == 0
        assert np.all(acc._mean == 0.0)
        assert np.all(acc.M2 == 0.0)
        assert np.all(acc.sum_z == 0.0)
        assert acc.sum_ratio is None

    def test_write_uniform_n_does_not_materialize_full_n_array(self):
        import io
        import h5py

        shape = (4, 10, 2000)
        acc = TFRAccumulator(shape)
        acc.add_trial(np.ones(shape, dtype=np.complex128))
        assert acc._n_uniform == 1 and acc._n is None

        buf = io.BytesIO()
        with h5py.File(buf, "w") as f:
            grp = f.create_group("tfr_u")
            acc.write(grp, {"unit": "V"})
            assert acc._n is None
            assert grp["n"].dtype == np.int32
            assert np.all(grp["n"][()] == 1)

