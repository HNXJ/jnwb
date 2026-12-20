"""Tests for jnwb._parallel: n_jobs is a speed knob that never changes a number."""
from __future__ import annotations

import os

import numpy as np
import pytest

from jnwb._parallel import parallel_map, resolve_n_jobs, spawn_seeds


def _square(x):
    return x * x


class TestResolveNJobs:
    def test_none_and_one_are_serial(self):
        assert resolve_n_jobs(None) == 1
        assert resolve_n_jobs(1) == 1

    def test_negative_one_is_all_cpus(self):
        assert resolve_n_jobs(-1) == (os.cpu_count() or 1)

    def test_negative_two_leaves_one_core(self):
        assert resolve_n_jobs(-2) == max(1, (os.cpu_count() or 1) - 1)

    def test_zero_rejected(self):
        with pytest.raises(ValueError, match="n_jobs=0"):
            resolve_n_jobs(0)

    def test_absurd_negative_clamps_to_serial(self):
        assert resolve_n_jobs(-10_000) == 1

    def test_bool_and_float_rejected(self):
        for bad in (True, False, 1.5, 2.0, "2"):
            with pytest.raises((TypeError, ValueError), match="n_jobs"):
                resolve_n_jobs(bad)

    def test_require_positive_fs_rejects_bool_and_check_signal_class_names_mixed_pair(self):
        from jnwb._units import _check_signal_class, require_positive_fs

        for bad_fs in (True, False, np.bool_(True), "1000.0", b"1000.0", 0.0, -10.0, float("nan")):
            with pytest.raises(ValueError, match="fs"):
                require_positive_fs(bad_fs, "probe_fn")
        with pytest.raises(ValueError, match="spikes and LFP are never pooled"):
            _check_signal_class("probe_fn", ("spikes", "lfp"), 2)
        with pytest.raises(ValueError, match="eeg.*meg"):
            _check_signal_class("probe_fn", ("eeg", "meg"), 2)


class TestParallelMap:
    def test_serial_and_parallel_agree_and_preserve_order(self):
        items = list(range(50))
        expected = [_square(i) for i in items]
        assert parallel_map(_square, items, n_jobs=1) == expected
        assert parallel_map(_square, items, n_jobs=4) == expected

    def test_empty_and_single_item(self):
        assert parallel_map(_square, [], n_jobs=4) == []
        assert parallel_map(_square, [7], n_jobs=4) == [49]

    def test_chunking_covers_every_item_exactly_once(self):
        """Chunk boundaries must not drop or duplicate work."""
        for n in (1, 2, 3, 7, 8, 9, 33, 100):
            items = list(range(n))
            assert parallel_map(_square, items, n_jobs=8) == [i * i for i in items]

    def test_more_workers_than_items(self):
        assert parallel_map(_square, [1, 2], n_jobs=32) == [1, 4]


class TestSpawnSeeds:
    def test_returns_requested_count(self):
        assert len(spawn_seeds(np.random.default_rng(0), 5)) == 5

    def test_same_parent_seed_gives_same_children(self):
        a = spawn_seeds(np.random.default_rng(3), 4)
        b = spawn_seeds(np.random.default_rng(3), 4)
        assert [s.entropy for s in a] == [s.entropy for s in b]
        assert [s.spawn_key for s in a] == [s.spawn_key for s in b]

    def test_different_parent_seeds_give_different_children(self):
        a = spawn_seeds(np.random.default_rng(3), 4)
        b = spawn_seeds(np.random.default_rng(4), 4)
        assert [s.entropy for s in a] != [s.entropy for s in b]

    def test_children_are_independent_of_each_other(self):
        seeds = spawn_seeds(np.random.default_rng(0), 6)
        draws = [np.random.default_rng(s).integers(0, 2**31, size=4).tolist() for s in seeds]
        assert len({tuple(d) for d in draws}) == len(draws)


class TestNJobsDoesNotChangeResults:
    """The contract that makes n_jobs safe to expose at all."""

    def test_cluster_permutation_test_is_invariant_to_n_jobs(self):
        from jnwb.statistics import cluster_permutation_test

        gen = np.random.default_rng(3)
        X = gen.normal(size=(30, 40))
        Y = gen.normal(size=(30, 40))
        Y[:, 10:18] += 1.0

        def run(n_jobs):
            out = cluster_permutation_test(
                X, Y, n_permutations=64, rng=np.random.default_rng(11), n_jobs=n_jobs
            )
            return [c["p_value"] for c in out["clusters"]]

        serial = run(1)
        assert serial, "need at least one cluster for this to test anything"
        assert run(4) == serial

    def test_cross_area_coherence_is_invariant_to_n_jobs(self):
        from jnwb.spectral import cross_area_coherence

        gen = np.random.default_rng(7)
        base = gen.normal(size=4096)
        x = base + 0.3 * gen.normal(size=4096)
        y = base + 0.3 * gen.normal(size=4096)

        def run(n_jobs):
            return cross_area_coherence(
                x, y, fs=1000.0, n_surrogates=32, n_jobs=n_jobs, freq_bands="canonical"
            )["band_significance"]

        assert run(4) == run(1)

    def test_partial_coherence_is_invariant_to_n_jobs(self, monkeypatch):
        """The only new export with an n_jobs argument: its surrogate loop runs through
        parallel_map. Eight surrogates give the pool eight items. The recording asserts that
        the serial run built no pool and the two-worker run built one at n_jobs=2."""
        import joblib

        from jnwb.spectral import partial_coherence

        built = []
        original = joblib.Parallel

        class _Recording(original):
            def __init__(self, *args, **kwargs):
                built.append(kwargs.get("n_jobs"))
                super().__init__(*args, **kwargs)

        monkeypatch.setattr(joblib, "Parallel", _Recording)

        gen = np.random.default_rng(7)
        base = gen.normal(size=4096)
        x = base + 0.5 * gen.normal(size=4096)
        y = base + 0.5 * gen.normal(size=4096)
        z = gen.normal(size=4096)

        def run(n_jobs):
            return partial_coherence(
                x, y, z, fs=1000.0, freq_bands="canonical", n_surrogates=8, rng=7, n_jobs=n_jobs,
            )

        serial = run(1)
        assert built == [], f"a serial run built a pool: {built}"
        workers = run(2)
        assert built == [2], f"the parallel path did not run: pools built {built}"
        assert serial.keys() == workers.keys()
        for key, value in serial.items():
            if isinstance(value, np.ndarray):
                np.testing.assert_array_equal(workers[key], value, err_msg=key)
            else:
                assert workers[key] == value, key

    def test_directed_network_is_invariant_to_n_jobs(self):
        """This asserted the invariance of a constant.

        It left ``n_surrogates`` at its default of 0, so ``p_matrix`` was analytic F-test
        output with no randomness drawn at all -- measured, ``rng=7`` and ``rng=99`` returned
        identical matrices. An ``n_jobs`` invariance assertion over that cannot fail whatever
        the parallel path does, because there are no per-worker random streams to get wrong,
        which is the only thing ``n_jobs`` could plausibly change here.

        Surrogates are now requested, so the quantity under test carries drawn randomness.
        The seed-sensitivity leg below is not decoration: it is what stops this test silently
        reverting to asserting a constant if a future default, or a change in how surrogate
        kwargs are threaded, makes the draws inert again. Without it the repair would swap one
        vacuous assertion for another.
        """
        from jnwb.connectivity import directed_network

        gen = np.random.default_rng(4)
        sig = gen.normal(size=(4, 6, 400))
        sig[1, :, 3:] += 0.6 * sig[0, :, :-3]

        def run(n_jobs, seed=7):
            out = directed_network(
                sig, method="granger", n_jobs=n_jobs, n_surrogates=32, rng=seed
            )
            return out["matrix"], out["p_matrix"]

        m1, p1 = run(1)
        m4, p4 = run(4)
        np.testing.assert_array_equal(m4, m1)
        np.testing.assert_array_equal(p4, p1)

        # The randomness is load-bearing: a different seed must move `p_matrix`. `matrix` is
        # the Granger statistic and stays deterministic, so only the surrogate-derived half
        # can carry this, and comparing the wrong half would restore the original defect.
        _, p_other = run(1, seed=99)
        assert not np.array_equal(p1, p_other, equal_nan=True), (
            "p_matrix did not move when the seed changed, so no randomness is being drawn "
            "and the n_jobs assertions above cannot fail -- the exact defect on record"
        )

    def test_directed_network_is_invariant_to_worker_and_blas_thread_count(self):
        """Bit identity at a length where the BLAS dot product threads.

        The test above uses 6 trials of 400 samples, so every sum in the fit runs over
        about 2400 rows and BLAS keeps it on one thread. At 12000 samples the residual sums
        crossed the threshold of about ten thousand: their rounding followed the BLAS thread
        count, which differs between the parent and each worker, and ``matrix`` moved by
        about 1e-9 relative with ``n_jobs`` and with the thread count of a serial call. The
        Ljung-Box p-values in each pair's diagnostics moved the same way, so every numeric
        leaf of the result is compared, not only the two matrices.

        On this fixture the case arises only where BLAS threads the dot product; elsewhere
        the assertions hold trivially and lose nothing.
        """
        threadpoolctl = pytest.importorskip("threadpoolctl")
        from jnwb.connectivity import directed_network

        gen = np.random.default_rng(3)
        sig = gen.standard_normal((4, 12000))
        sig[1, 3:] += 0.5 * sig[0, :-3]

        def leaves(value, path):
            if isinstance(value, dict):
                for key, item in value.items():
                    yield from leaves(item, f"{path}.{key}")
            elif isinstance(value, (list, tuple)):
                for i, item in enumerate(value):
                    yield from leaves(item, f"{path}[{i}]")
            elif isinstance(value, (float, int, np.number, np.ndarray)) and not isinstance(
                value, (bool, np.bool_)
            ):
                yield path, np.asarray(value)

        def run(n_jobs):
            out = directed_network(sig, method="granger", n_jobs=n_jobs)
            found = {
                name: out[name] for name in ("matrix", "p_matrix", "q_matrix")
            }
            for pair, res in out["results"].items():
                for attr in ("x_to_y", "y_to_x", "net", "p_x_to_y", "p_y_to_x"):
                    found[f"{pair}.{attr}"] = np.asarray(getattr(res, attr), dtype=float)
                found.update(leaves(res.diagnostics, f"{pair}.diagnostics"))
            return found

        serial = run(1)
        assert any("ljung_box_pvalue" in key for key in serial)
        with threadpoolctl.threadpool_limits(limits=1):
            one_thread = run(1)
        runs = {"BLAS threads=1": one_thread}
        for n_jobs in (2, 4, 8, -1):
            runs[f"n_jobs={n_jobs}"] = run(n_jobs)
        for label, got in runs.items():
            assert got.keys() == serial.keys(), label
            for key, ref in serial.items():
                np.testing.assert_array_equal(got[key], ref, err_msg=f"{label}: {key}")

    def test_directed_network_granger_fixed_order_and_unequal_lengths(self):
        from jnwb.connectivity import directed_network, granger

        rng = np.random.default_rng(11)
        sig = rng.standard_normal((3, 500))
        sig[1, 2:] += 0.6 * sig[0, :-2]
        out1 = directed_network(sig, method="granger", order=2, n_jobs=1)
        out2 = directed_network(sig, method="granger", order=2, n_jobs=2)
        np.testing.assert_allclose(out1["matrix"], out2["matrix"], rtol=1e-12)
        np.testing.assert_allclose(out1["p_matrix"], out2["p_matrix"], rtol=1e-12, equal_nan=True)
        for pair in out1["results"]:
            assert out1["results"][pair].params == out2["results"][pair].params

        short0 = rng.standard_normal(200)
        long1 = rng.standard_normal(400)
        long2 = np.roll(long1, 2) + 0.3 * rng.standard_normal(400)
        from jnwb.connectivity._network import _directed_network_granger_precomputed
        net_res = _directed_network_granger_precomputed(
            [short0, long1, long2], [(1, 2)], [{"order": 2}]
        )
        ref = granger(long1, long2, order=2)
        got = net_res[0]
        assert got.n_times == 400
        assert got.params["order_cap"] == ref.params["order_cap"]
        assert got.params["max_lag"] == ref.params["max_lag"]
        np.testing.assert_allclose(got.x_to_y, ref.x_to_y, rtol=1e-12)
        np.testing.assert_allclose(got.p_x_to_y, ref.p_x_to_y, rtol=1e-12)

    def test_defaults_are_serial(self):
        """A library that saturates every core by default fights the caller's own pool."""
        import inspect

        from jnwb.connectivity import directed_network
        from jnwb.spectral import cross_area_coherence
        from jnwb.statistics import cluster_permutation_test

        for fn in (cluster_permutation_test, cross_area_coherence, directed_network):
            default = inspect.signature(fn).parameters["n_jobs"].default
            assert default == 1, f"{fn.__name__} defaults to n_jobs={default}"


class TestTheDefaultIsSerialEverywhere:
    """`jrsa` defaulted to `n_jobs=-1`, the only public function in the package
    that did, and it made an unqualified call slower rather than faster.

    The first parallel call in a process costs about 4.5 s. Only 0.77 s of that is
    joblib starting 24 workers; the rest is each worker running `import jnwb` -- 1.79 s
    in a fresh interpreter -- before it can unpickle the callable. Every parallel call
    site in this library passes such a callable, so no small input can repay it. A
    40x6 input with the default 1000 permutations took 0.47 s serial and 4.87 s on all
    cores, measured one call per interpreter.

    A benchmark that calls twice in one process hides this: the second call reuses the
    pool and costs 0.04 s. That is why the ratio has to be measured cold.
    """

    @staticmethod
    def _public_n_jobs_defaults():
        import inspect

        import jnwb
        from jnwb._lazy_exports import OPTIONAL_SUBMODULES

        found = {}
        for name in jnwb.__all__:
            # An optional submodule is a module, not a function with an n_jobs default, and
            # importing it without its extra raises.
            if name in OPTIONAL_SUBMODULES:
                continue
            obj = getattr(jnwb, name, None)
            if not callable(obj):
                continue
            try:
                sig = inspect.signature(obj)
            except ValueError:
                continue
            param = sig.parameters.get("n_jobs")
            if param is not None and param.default is not inspect.Parameter.empty:
                found[name] = param.default
        return found

    def test_every_public_n_jobs_default_is_serial(self):
        """Discovered from `jnwb.__all__` rather than listed, so a new function that
        reintroduces `-1` fails here instead of being found by a user."""
        defaults = self._public_n_jobs_defaults()

        assert defaults, "no public function exposes n_jobs; the scan found nothing"
        offenders = {name: default for name, default in defaults.items()
                     if resolve_n_jobs(default) != 1}
        assert not offenders, f"public defaults that start a pool: {offenders}"

    def test_the_scan_actually_reaches_jrsa(self):
        """Without this, the test above passes if the scan silently finds nothing
        interesting -- `jrsa` is the function the scan must reach."""
        assert "jrsa" in self._public_n_jobs_defaults()

    def test_a_default_call_does_not_start_a_process_pool(self, monkeypatch):
        """The discriminator. `parallel_map` imports joblib only when it has decided to
        parallelise, so a `Parallel` that refuses to be constructed is enough."""
        import joblib

        class _Refuses:
            def __init__(self, *args, **kwargs):
                raise AssertionError(f"a process pool was started: {args}, {kwargs}")

        monkeypatch.setattr(joblib, "Parallel", _Refuses)

        from jnwb import jrsa

        rng = np.random.default_rng(0)
        res = jrsa(rng.standard_normal((20, 4)), rng.standard_normal((20, 4)),
                   metric="cka", permutations=20, null="iid", rng=np.random.default_rng(0))

        assert np.isfinite(np.asarray(res.statistic)).all()

    def test_a_bootstrap_without_workers_does_not_start_one_either(self, monkeypatch):
        """`bootstrap` defaults to 0, so the default call above never reaches the
        bootstrap's own `parallel_map`. Asking for a confidence interval is not asking
        for workers."""
        import joblib

        class _Refuses:
            def __init__(self, *args, **kwargs):
                raise AssertionError(f"a process pool was started: {args}, {kwargs}")

        monkeypatch.setattr(joblib, "Parallel", _Refuses)

        from jnwb import jrsa

        rng = np.random.default_rng(0)
        res = jrsa(rng.standard_normal((20, 4)), rng.standard_normal((20, 4)),
                   metric="cka", permutations=0, bootstrap=20,
                   rng=np.random.default_rng(0))

        assert np.isfinite(np.asarray(res.statistic)).all()

    def test_asking_for_workers_still_parallelises(self, monkeypatch):
        """The guard against fixing the default by breaking the knob."""
        import joblib

        built = []
        original = joblib.Parallel

        class _Recording(original):
            def __init__(self, *args, **kwargs):
                built.append(kwargs.get("n_jobs"))
                super().__init__(*args, **kwargs)

        monkeypatch.setattr(joblib, "Parallel", _Recording)

        out = parallel_map(_square, list(range(50)), n_jobs=2)

        assert out == [_square(i) for i in range(50)]
        assert built == [2], f"expected one pool for two workers, got {built}"

    def test_jrsa_gives_the_same_numbers_with_and_without_workers(self):
        """`n_jobs` is a speed knob and never changes a number. This is the invariant that lets the
        default change at all, and it was not covered anywhere before."""
        from jnwb import jrsa

        rng = np.random.default_rng(0)
        x1, x2 = rng.standard_normal((30, 5)), rng.standard_normal((30, 5))

        serial = jrsa(x1, x2, metric="cka", permutations=100, null="iid", n_jobs=1,
                      rng=np.random.default_rng(7))
        workers = jrsa(x1, x2, metric="cka", permutations=100, null="iid", n_jobs=2,
                       rng=np.random.default_rng(7))

        assert np.array_equal(np.asarray(serial.statistic),
                              np.asarray(workers.statistic))
        assert np.array_equal(np.asarray(serial.p), np.asarray(workers.p))


def test_parallel_map_worker_blas_pinning_runs_cleanly():
    def _dot(n: int) -> float:
        a = np.ones(n, dtype=float)
        return float(a @ a)

    out_proc = parallel_map(_dot, [64, 128, 256], n_jobs=2)
    out_thr = parallel_map(_dot, [64, 128, 256], n_jobs=2, prefer="threads")
    assert out_proc == [64.0, 128.0, 256.0]
    assert out_thr == [64.0, 128.0, 256.0]
