"""Unit tests for jnwb.permutation.permute_labels -- the canonical exchangeability-scheme
primitive added 2026-08-10 to fix the naive-global-permutation-null bug found in
decode_identity_cycle_deconfound (harness audit receipt, 2026-08-10).

Added to jnwb.__all__ 2026-08-22 (normalization Batch 2, item 1) after independent
verification: experiment-independent semantics, no embedded omission condition
names/constants, stable signature since 2026-08-10, and every existing caller already
uses the intended `from jnwb.permutation import permute_labels` interface."""
from __future__ import annotations

import numpy as np
import pytest

from jnwb.permutation import permute_labels, build_permutation_plan
import jnwb
from jnwb.statistics import (StatisticalAnalysis, shuffle_r2_ci)


class TestPublicImport:
    def test_importable_from_top_level_jnwb(self):
        """The public surface is `from jnwb import permute_labels`, not just the submodule path."""
        from jnwb import permute_labels as public_permute_labels

        assert public_permute_labels is permute_labels

    def test_listed_in_jnwb_all(self):
        import jnwb

        assert "permute_labels" in jnwb.__all__
        assert "build_permutation_plan" in jnwb.__all__

    def test_build_permutation_plan_importable_from_top_level_jnwb(self):
        import jnwb

        assert jnwb.build_permutation_plan is build_permutation_plan

class TestPermuteLabelsContract:
    def test_requires_explicit_scheme(self):
        rng = np.random.default_rng(0)
        with pytest.raises(TypeError):
            permute_labels(np.array([0, 1, 0, 1]), rng=rng)  # missing scheme, keyword-only

    def test_rejects_unknown_scheme(self):
        rng = np.random.default_rng(0)
        with pytest.raises(ValueError, match="scheme"):
            permute_labels(np.array([0, 1]), scheme="bogus", rng=rng)

    def test_within_group_requires_groups(self):
        rng = np.random.default_rng(0)
        with pytest.raises(ValueError, match="groups"):
            permute_labels(np.array([0, 1, 0, 1]), scheme="within_group", rng=rng)

    @pytest.mark.parametrize("bad", [2.5, True, np.random.SeedSequence(0), [1, 2]])
    def test_takes_an_int_generator_or_none_and_refuses_the_rest(self, bad):
        y = np.arange(20)
        np.testing.assert_array_equal(
            permute_labels(y, scheme="global", rng=42),
            permute_labels(y, scheme="global", rng=np.random.default_rng(42)),
        )
        assert sorted(permute_labels(y, scheme="global", rng=None)) == list(y)
        with pytest.raises(TypeError, match="rng"):
            permute_labels(y, scheme="global", rng=bad)

    def test_a_generator_or_none_base_seed_is_returned_and_reproduces_the_plan(self):
        labels, groups = [0, 1, 0, 1, 0, 1], [0, 0, 0, 1, 1, 1]
        for rng in (None, np.random.default_rng(3)):
            plan = build_permutation_plan(labels, groups, n_permutations=4, rng=rng)
            assert type(plan["seed"]) is int
            again = build_permutation_plan(labels, groups, n_permutations=4, rng=plan["seed"])
            assert again["draw_manifest"].equals(plan["draw_manifest"])

    def test_rng_none_draws_a_fresh_base_seed_per_call(self):
        """A fixed base seed standing in for None would still replay above."""
        labels, groups = [0, 1, 0, 1, 0, 1], [0, 0, 0, 1, 1, 1]
        seeds = {build_permutation_plan(labels, groups, n_permutations=1, rng=None)["seed"]
                 for _ in range(3)}
        assert len(seeds) == 3

    def test_groups_length_mismatch_raises(self):
        rng = np.random.default_rng(0)
        with pytest.raises(ValueError, match="length"):
            permute_labels(
                np.array([0, 1, 0, 1]), groups=np.array([0, 0, 1]), scheme="within_group", rng=rng
            )


class TestMissingGroupLabelIsRefused:
    """A missing group id matches no group, so its samples would keep their labels unpermuted
    and no call would say so."""

    def test_permute_labels_refuses_a_nan_group_and_counts_it(self):
        labels = np.array([0, 1, 0, 1, 0, 1])
        groups = np.array([0.0, 0.0, 1.0, 1.0, 1.0, np.nan])
        assert int(np.isnan(groups).sum()) == 1, "fixture must hold one NaN group"
        with pytest.raises(ValueError, match=r"permute_labels.*groups.*1 missing"):
            permute_labels(labels, groups=groups, scheme="within_group", rng=np.random.default_rng(0))

    def test_permute_labels_refuses_a_none_group_in_an_object_array(self):
        labels = np.array([0, 1, 0, 1, 0, 1])
        groups = np.array([0, 0, 1, 1, None, 1], dtype=object)
        assert sum(g is None for g in groups) == 1, "fixture must hold one None group"
        with pytest.raises(ValueError, match=r"permute_labels.*groups.*1 missing"):
            permute_labels(labels, groups=groups, scheme="within_group", rng=np.random.default_rng(0))

    def test_build_permutation_plan_refuses_missing_groups_and_counts_them(self):
        labels, groups = [0, 1, 0, 1, 0, 1], [0.0, 0.0, 1.0, 1.0, np.nan, np.nan]
        with pytest.raises(ValueError, match=r"build_permutation_plan.*groups.*2 missing"):
            build_permutation_plan(labels, groups, n_permutations=2, rng=0)

    def test_all_finite_groups_are_unchanged(self):
        labels = np.array([0, 1, 0, 1, 0, 1])
        groups = np.array([0.0, 0.0, 1.0, 1.0, 1.0, 1.0])
        out = permute_labels(labels, groups=groups, scheme="within_group",
                             rng=np.random.default_rng(0))
        # Pinned on the unmodified code: the finite-group path is untouched.
        assert out.tolist() == [0, 1, 0, 0, 1, 1]


class TestWithinGroupPreservesGroupComposition:
    def test_per_group_label_counts_unchanged(self):
        rng = np.random.default_rng(42)
        labels = np.array([0, 0, 1, 1, 0, 1, 1, 1])
        groups = np.array([0, 0, 0, 0, 1, 1, 1, 1])
        perm = permute_labels(labels, groups=groups, scheme="within_group", rng=rng)
        for g in np.unique(groups):
            m = groups == g
            assert sorted(perm[m].tolist()) == sorted(labels[m].tolist())

    def test_output_differs_from_input_with_high_probability(self):
        rng = np.random.default_rng(1)
        labels = np.arange(20) % 2
        groups = np.zeros(20, dtype=int)
        perm = permute_labels(labels, groups=groups, scheme="within_group", rng=rng)
        assert not np.array_equal(perm, labels)

    def test_single_member_group_is_a_no_op_for_that_group(self):
        rng = np.random.default_rng(0)
        labels = np.array([0, 1, 1, 0])
        groups = np.array([0, 1, 1, 1])
        perm = permute_labels(labels, groups=groups, scheme="within_group", rng=rng)
        assert perm[0] == labels[0]  # only member of group 0 -- nothing to permute against

    def test_deterministic_given_seed(self):
        labels = np.arange(12) % 3
        groups = np.repeat([0, 1, 2], 4)
        perm_a = permute_labels(labels, groups=groups, scheme="within_group", rng=np.random.default_rng(7))
        perm_b = permute_labels(labels, groups=groups, scheme="within_group", rng=np.random.default_rng(7))
        np.testing.assert_array_equal(perm_a, perm_b)


class TestGlobalScheme:
    def test_global_ignores_groups_argument(self):
        rng = np.random.default_rng(3)
        labels = np.arange(10)
        perm = permute_labels(labels, groups=np.zeros(10), scheme="global", rng=rng)
        assert sorted(perm.tolist()) == sorted(labels.tolist())

    def test_global_can_move_labels_across_group_boundaries(self):
        """The whole point of 'global' vs 'within_group': unlike within_group, global
        permutation is not constrained to preserve each group's own label composition."""
        rng = np.random.default_rng(2)
        labels = np.array([0] * 10 + [1] * 10)
        groups = np.array([0] * 10 + [1] * 10)
        perm = permute_labels(labels, groups=groups, scheme="global", rng=rng)
        # overall multiset is preserved (still a valid permutation)...
        assert sorted(perm.tolist()) == sorted(labels.tolist())
        # ...but group 0's slice is not guaranteed to still be all-0s the way within_group
        # would force it to be -- with this seed it demonstrably is not.
        assert sorted(perm[:10].tolist()) != sorted(labels[:10].tolist())


class TestBuildPermutationPlan:
    def test_rejects_mismatched_lengths(self):
        with pytest.raises(ValueError, match="equally sized"):
            build_permutation_plan([0, 1, 0], [0, 0], n_permutations=2, seed=0)

    def test_rejects_nonpositive_n_permutations(self):
        with pytest.raises(ValueError, match="positive"):
            build_permutation_plan([0, 1], [0, 0], n_permutations=0, seed=0)

    def test_groups_none_is_refused_by_name(self):
        # It raised a bare "'NoneType' object is not iterable".
        with pytest.raises(TypeError, match="build_permutation_plan: groups is required"):
            build_permutation_plan([0, 1, 0, 1], None, n_permutations=3, rng=0)

    def test_draw_manifest_has_one_row_per_permutation(self):
        plan = build_permutation_plan(
            [0, 0, 1, 1, 0, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], n_permutations=5, seed=1
        )
        assert len(plan["draw_manifest"]) == 5
        assert plan["scheme"] == "within_group"
        assert plan["n_permutations"] == 5
        assert plan["group_composition_preserved"] is True

    def test_seeds_are_sequential_from_base(self):
        plan = build_permutation_plan([0, 1, 0, 1], [0, 0, 1, 1], n_permutations=3, seed=100)
        assert plan["draw_manifest"]["seed"].tolist() == [100, 101, 102]

    def test_deterministic_digests_given_seed(self):
        labels, groups = [0, 0, 1, 1, 0, 1], [0, 0, 0, 1, 1, 1]
        plan_a = build_permutation_plan(labels, groups, n_permutations=3, seed=7)
        plan_b = build_permutation_plan(labels, groups, n_permutations=3, seed=7)
        assert (
            plan_a["draw_manifest"]["label_digest"].tolist()
            == plan_b["draw_manifest"]["label_digest"].tolist()
        )

    def test_manifest_records_sample_and_group_counts(self):
        # Groups [0, 0, 1, 1] with labels [0, 0, 1, 1] is a nested design: each group holds
        # one condition, so every within-group draw is the identity. The fixture used to be
        # exactly that, and asserted only the bookkeeping columns, so it passed on a plan
        # whose 'null' was a point mass. Both labels now appear inside each group.
        plan = build_permutation_plan([0, 1, 0, 1], [0, 0, 1, 1], n_permutations=1, seed=0)
        row = plan["draw_manifest"].iloc[0]
        assert row["n_samples"] == 4
        assert row["n_groups"] == 2

    def test_the_plan_reports_how_much_null_it_actually_has(self):
        plan = build_permutation_plan([0, 1, 0, 1], [0, 0, 1, 1], n_permutations=50, seed=0)
        assert plan["n_permutable_groups"] == 2
        assert plan["n_distinct_draws"] > 1

    def test_a_nested_design_is_refused_rather_than_returning_a_vacuous_null(self):
        """Labels nested within groups leave within-group permutation no freedom at all:
        1000 of 1000 draws came back identical and a 500-row manifest carried a single
        distinct digest, so any p-value built on it was 1.0 by construction."""
        with pytest.raises(ValueError, match="no exchangeability"):
            build_permutation_plan([0, 0, 1, 1], [0, 0, 1, 1], n_permutations=10, seed=0)
        with pytest.raises(ValueError, match="no exchangeability"):
            permute_labels(
                np.array([0, 0, 1, 1]),
                groups=np.array([0, 0, 1, 1]),
                scheme="within_group",
                rng=np.random.default_rng(0),
            )

    def test_partially_permutable_designs_still_work(self):
        """Only some groups need internal label variation; the rest are simply left alone."""
        y = np.array([0, 1, 0, 1, 1, 1])
        g = np.array([0, 0, 1, 1, 2, 2])
        seen = {
            tuple(permute_labels(y, groups=g, scheme="within_group",
                                 rng=np.random.default_rng(i)))
            for i in range(50)
        }
        assert len(seen) > 1
        for draw in seen:
            assert draw[4:] == (1, 1)
            assert sorted(draw[:2]) == [0, 1] and sorted(draw[2:4]) == [0, 1]


PINNED_DIGESTS = [
    "bec1dd85c215d41388e8e833a18c55e8da5e03f9a5f37da4a43af8fda7afe0f3",
    "829cd95f8f1c19c1379090b96272d2725a8f122b21dc81488ac6832a10c620c7",
    "2cf957cd4274e9510653480c3a5bbd2ddd00cb11390826d3ad89651ca60ad5bd",
]


class TestBlocksNoneKeepsEveryDraw:
    def test_manifest_digests_match_the_pinned_draws(self):
        """Pinned on the code before `blocks` existed. Without blocks, each draw must still
        hash to the same bytes for the same seed."""
        plan = build_permutation_plan(
            [0, 0, 1, 1, 0, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], n_permutations=3, seed=1
        )
        assert plan["draw_manifest"]["label_digest"].tolist() == PINNED_DIGESTS

    def test_explicit_blocks_none_gives_the_pinned_draws(self):
        plan = build_permutation_plan(
            [0, 0, 1, 1, 0, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], n_permutations=3, seed=1,
            blocks=None,
        )
        assert plan["draw_manifest"]["label_digest"].tolist() == PINNED_DIGESTS


def _block_fixture():
    """Eight blocks of two samples. Blocks 0 to 3 sit in group 0 with block labels
    [0, 0, 1, 1]; blocks 4 to 7 sit in group 1 with [0, 1, 1, 1]."""
    blocks = np.repeat(np.arange(8), 2)
    groups = np.repeat([0, 1], 8)
    block_labels = np.array([0, 0, 1, 1, 0, 1, 1, 1])
    return block_labels[blocks], groups, blocks


class TestBlockConstantPermutation:
    def test_labels_stay_constant_inside_each_block_in_every_draw(self):
        from jnwb.permutation import _block_structure, _permute_blocks

        labels, groups, blocks = _block_fixture()
        codes, first = _block_structure(labels, groups, blocks)
        draws = [_permute_blocks(labels, groups, codes, first, np.random.default_rng(i))
                 for i in range(50)]
        assert len({tuple(d) for d in draws}) > 1, "the fixture must permute"
        for draw in draws:
            for block in range(8):
                assert len(np.unique(draw[codes == block])) == 1

    def test_each_group_keeps_the_multiset_of_its_block_labels(self):
        from jnwb.permutation import _block_structure, _permute_blocks

        labels, groups, blocks = _block_fixture()
        codes, first = _block_structure(labels, groups, blocks)
        block_groups = groups[first]
        for i in range(50):
            draw = _permute_blocks(labels, groups, codes, first, np.random.default_rng(i))
            for group in (0, 1):
                before = sorted(labels[first][block_groups == group].tolist())
                after = sorted(draw[first][block_groups == group].tolist())
                assert after == before

    def test_a_block_holding_two_labels_is_refused_by_name(self):
        with pytest.raises(ValueError,
                           match="build_permutation_plan: blocks=0 holds more than one label"):
            build_permutation_plan(
                [0, 1, 1, 1, 0, 0, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], n_permutations=2, seed=0,
                blocks=[0, 0, 1, 1, 2, 2, 3, 3],
            )

    def test_a_block_spanning_two_groups_is_refused_by_name(self):
        with pytest.raises(ValueError,
                           match="build_permutation_plan: blocks=0 spans more than one group"):
            build_permutation_plan(
                [0, 0, 1, 1], [0, 1, 0, 0], n_permutations=2, seed=0, blocks=[0, 0, 1, 1]
            )

    def test_blocks_of_the_wrong_length_are_refused_by_name(self):
        with pytest.raises(ValueError, match="build_permutation_plan: blocks"):
            build_permutation_plan(
                [0, 0, 1, 1], [0, 0, 1, 1], n_permutations=2, seed=0, blocks=[0, 0, 1]
            )

    def test_manifest_digests_are_the_block_draws_and_its_columns_are_unchanged(self):
        import hashlib
        from jnwb.permutation import _block_structure, _permute_blocks

        labels, groups, blocks = _block_fixture()
        plan = build_permutation_plan(labels, groups, n_permutations=5, seed=11, blocks=blocks)
        codes, first = _block_structure(labels, groups, blocks)
        expected = [
            hashlib.sha256(np.ascontiguousarray(
                _permute_blocks(labels, groups, codes, first, np.random.default_rng(11 + i))
            )).hexdigest()
            for i in range(5)
        ]
        assert plan["draw_manifest"]["label_digest"].tolist() == expected
        assert list(plan["draw_manifest"].columns) == [
            "permutation", "seed", "label_digest", "n_samples", "n_groups"]

    def test_blocks_is_keyword_only_and_defaults_to_none(self):
        import inspect

        param = inspect.signature(build_permutation_plan).parameters["blocks"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default is None


class TestMonteCarloPValueConvention:
    def test_permutation_test_uses_one_plus_k_over_b_plus_one(self):
        rng = np.random.default_rng(0)
        g1 = np.array([0.0, 0.1, 0.2, 0.3])
        g2 = np.array([1.0, 1.1, 1.2, 1.3])
        res = StatisticalAnalysis.permutation_test(g1, g2, n_permutations=99, rng=rng)
        # Exact rational arithmetic: a float recomputation of a split in shuffled order can
        # land an ulp either side of the observed statistic and miscount the extreme draws.
        from fractions import Fraction

        combined = [Fraction(float(v)) for v in np.concatenate([g1, g2])]
        n_x = len(g1)

        def diff(idx):
            left = [combined[i] for i in idx[:n_x]]
            right = [combined[i] for i in idx[n_x:]]
            return sum(left) / len(left) - sum(right) / len(right)

        obs = diff(np.arange(len(combined)))
        local_rng = np.random.default_rng(0)
        draws = [diff(local_rng.permutation(len(combined))) for _ in range(99)]
        # Two-sided: twice the smaller tail's (1 + k) / (B + 1), capped at 1.
        k = min(sum(d >= obs for d in draws), sum(d <= obs for d in draws))
        expected = min(1.0, 2 * (1 + k) / (99 + 1))
        assert res["pval"] == pytest.approx(expected)

    def test_shuffle_r2_ci_uses_one_plus_k_over_b_plus_one(self):
        y_true = np.array([0, 1, 0, 1, 0, 1, 0, 1])
        y_score = np.linspace(0.0, 1.0, len(y_true))
        n_shuffle = 99
        out = shuffle_r2_ci(y_true, y_score, n_shuffle=n_shuffle, random_state=0)
        r2_obs = out["r2_observed"]
        rng = np.random.default_rng(0)
        null = []
        for _ in range(n_shuffle):
            y_perm = jnwb.permute_labels(y_true, scheme="global", rng=rng)
            r = np.corrcoef(y_perm, y_score)[0, 1]
            null.append(float(r ** 2))
        # Binary labels: a draw can reproduce r2_obs in another summation order, so a draw
        # counts within 100 eps of it, as scipy.stats.permutation_test counts.
        tol = 100 * np.finfo(float).eps * abs(r2_obs)
        k = int(np.sum(np.asarray(null) >= r2_obs - tol))
        assert out["p_val"] == pytest.approx((1 + k) / (n_shuffle + 1))

    def test_jrsa_p_from_null_uses_one_plus_k_over_b_plus_one(self):
        from jnwb.jrsa import _p_from_null

        p = _p_from_null(0.5, np.array([0.0, 0.0, 0.0, 0.0, 1.0]), "two-sided")
        # `float(p)`, not `float(p[0])`. `_p_from_null` returns a 0-d array, matching
        # `value`, `statistic` and `effect`; it used to return shape ``(1,)`` and the
        # subscript was unwrapping that stray axis. The assertion is about the
        # Monte-Carlo convention, not about `p` being indexable -- the sibling test
        # above asserts the same convention on a plain scalar.
        # Two-sided: the upper tail holds 1 of the 5 draws, the lower tail 4; the smaller
        # tail gives 2 (1 + 1) / (5 + 1).
        assert float(p) == pytest.approx(2.0 * (1 + 1) / (5 + 1))


class TestSchemeNamedInResult:
    """Fact S10: a result names the exchangeability scheme of the null it drew."""

    def test_permutation_test_names_its_flat_scheme(self):
        g1 = np.array([0.0, 0.1, 0.2, 0.3])
        g2 = np.array([1.0, 1.1, 1.2, 1.3])
        res = StatisticalAnalysis.permutation_test(g1, g2, n_permutations=50, rng=1)
        assert np.isfinite(res["pval"]), "the fixture must draw a null"
        assert res["scheme"] == "global"

    def test_permutation_test_names_its_scheme_when_no_null_is_drawn(self):
        res = StatisticalAnalysis.permutation_test(np.array([1.0]), np.array([2.0, 3.0]), rng=1)
        assert np.isnan(res["pval"]), "the fixture must return before the null"
        assert res["scheme"] == "global"

    def test_shuffle_r2_ci_names_the_scheme_it_shuffled_under(self):
        rng = np.random.default_rng(3)
        y = np.repeat([0.0, 1.0], 20)
        score = y + rng.normal(scale=0.8, size=40)
        flat = shuffle_r2_ci(y, score, n_shuffle=20, rng=1)
        grouped = shuffle_r2_ci(y, score, groups=np.tile([0, 1], 20), n_shuffle=20, rng=1)
        assert np.isfinite(flat["p_val"]), "the fixture must draw a null"
        assert flat["scheme"] == "global"
        assert grouped["scheme"] == "within_group"


class TestCircularShiftTrials:
    def test_preserves_within_trial_circular_autocorrelation_and_honors_shift_bounds(self):
        from jnwb.permutation import circular_shift_trials

        rng = np.random.default_rng(123)
        data = rng.normal(size=(5, 40))
        shifted = circular_shift_trials(data, rng=7, min_shift=4, max_shift=12, axis=-1)
        assert shifted.shape == data.shape

        # Circular autocorrelation at all lags is invariant under circular shift per trial.
        for i in range(data.shape[0]):
            ac_orig = np.fft.ifft(np.abs(np.fft.fft(data[i])) ** 2).real
            ac_shift = np.fft.ifft(np.abs(np.fft.fft(shifted[i])) ** 2).real
            np.testing.assert_allclose(ac_shift, ac_orig, rtol=1e-12, atol=1e-12)

            # Verify the shift applied to row i is in [4, 12).
            matches = [k for k in range(4, 12) if np.array_equal(np.roll(data[i], k), shifted[i])]
            assert len(matches) == 1

    def test_1d_and_seed_reproducibility(self):
        from jnwb.permutation import circular_shift_trials

        x = np.arange(20, dtype=float)
        a = circular_shift_trials(x, rng=11)
        b = circular_shift_trials(x, rng=11)
        c = circular_shift_trials(x, rng=12)
        np.testing.assert_array_equal(a, b)
        assert not np.array_equal(a, c)

    def test_validation_errors(self):
        from jnwb.permutation import circular_shift_trials

        with pytest.raises(TypeError, match="rng"):
            circular_shift_trials(np.arange(10.0))
        with pytest.raises(ValueError, match="finite"):
            circular_shift_trials(np.array([1.0, np.nan, 3.0]), rng=0)
        with pytest.raises(ValueError, match="finite"):
            circular_shift_trials(np.array([1.0, np.inf, 3.0]), rng=0)
        with pytest.raises(ValueError):
            circular_shift_trials(np.empty((2, 0)), rng=0, axis=-1)
        with pytest.raises(ValueError):
            circular_shift_trials(np.arange(5.0), rng=0, min_shift=-1)
        with pytest.raises(ValueError):
            circular_shift_trials(np.arange(5.0), rng=0, min_shift=3, max_shift=3)
        with pytest.raises(ValueError):
            circular_shift_trials(np.arange(5.0), rng=0, min_shift=0, max_shift=6)


class TestTrialBlockPermutation:
    def test_preserves_block_membership_and_within_group_counts(self):
        from jnwb.permutation import trial_block_permutation

        labels = np.array([0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1])
        blocks = np.array([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5])
        groups = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1])

        out = trial_block_permutation(labels, blocks, groups=groups, rng=9)
        assert out.shape == labels.shape

        # Each block remains constant-valued after permutation.
        for b in np.unique(blocks):
            vals = out[blocks == b]
            assert np.all(vals == vals[0])

        # Within each group, label counts are preserved.
        for g in np.unique(groups):
            np.testing.assert_array_equal(np.sort(out[groups == g]), np.sort(labels[groups == g]))

        # Different seeds differ; same seed reproduces.
        np.testing.assert_array_equal(
            out, trial_block_permutation(labels, blocks, groups=groups, rng=9)
        )
        out2 = trial_block_permutation(labels, blocks, groups=groups, rng=10)
        assert not np.array_equal(out, out2)

    def test_groups_none_permutes_across_all_blocks(self):
        from jnwb.permutation import trial_block_permutation

        labels = np.array([0, 0, 1, 1, 0, 0, 1, 1])
        blocks = np.array([0, 0, 1, 1, 2, 2, 3, 3])
        out = trial_block_permutation(labels, blocks, rng=4)
        for b in np.unique(blocks):
            vals = out[blocks == b]
            assert np.all(vals == vals[0])
        np.testing.assert_array_equal(np.sort(out), np.sort(labels))

    def test_refuses_mixed_label_or_cross_group_or_invalid_inputs(self):
        from jnwb.permutation import trial_block_permutation

        with pytest.raises(TypeError, match="rng"):
            trial_block_permutation([0, 0, 1, 1], [0, 0, 1, 1])
        with pytest.raises(ValueError, match="more than one label"):
            trial_block_permutation([0, 1, 1, 1], [0, 0, 1, 1], rng=0)
        with pytest.raises(ValueError, match="more than one group"):
            trial_block_permutation([0, 0, 1, 1], [0, 0, 1, 1], groups=[0, 1, 0, 0], rng=0)
        with pytest.raises(ValueError):
            trial_block_permutation([], [], rng=0)
        with pytest.raises(ValueError):
            trial_block_permutation([0, 0, 1], [0, 0], rng=0)
        with pytest.raises(ValueError):
            trial_block_permutation([0, 0, 1, 1], [0, None, 1, 1], rng=0)
        with pytest.raises(ValueError):
            trial_block_permutation([0, 0, 1, 1], [0, 0, 1, 1], groups=[0, 0, np.nan, 1], rng=0)
        with pytest.raises(ValueError):
            trial_block_permutation([0, 0, 1, 1], [0, 0, 1, 1], rng=float("nan"))


class TestMatchedEmptyTimeNull:
    def test_exact_count_sorted_inside_span_outside_exclusions(self):
        from jnwb.permutation import matched_empty_time_null

        events = np.array([1.0, 2.5, 4.0, 7.5, 9.0, 12.0, 15.0, 18.0])
        excludes = [(2.0, 5.0), (4.5, 6.0), (10.0, 14.0)]
        out = matched_empty_time_null(
            events, (0.0, 20.0), exclude_windows=excludes, rng=42
        )
        assert out.shape == (len(events),)
        assert np.all(np.diff(out) >= 0.0)
        assert np.all((out >= 0.0) & (out <= 20.0))
        for w0, w1 in excludes:
            assert not np.any((out > w0) & (out < w1))

        # Reproducibility and seed sensitivity.
        np.testing.assert_array_equal(
            out,
            matched_empty_time_null(events, (0.0, 20.0), exclude_windows=excludes, rng=42),
        )
        other = matched_empty_time_null(events, (0.0, 20.0), exclude_windows=excludes, rng=43)
        assert not np.array_equal(out, other)

    def test_min_gap_s_and_n_events(self):
        from jnwb.permutation import matched_empty_time_null

        events = np.array([0.5, 1.5])
        out = matched_empty_time_null(
            events,
            (10.0, 20.0),
            exclude_windows=[(12.0, 13.0)],
            n_events=15,
            min_gap_s=0.25,
            rng=5,
        )
        assert out.shape == (15,)
        assert np.all(np.diff(out) >= 0.25)
        assert not np.any((out > 12.0) & (out < 13.0))

    def test_validation_errors(self):
        from jnwb.permutation import matched_empty_time_null

        with pytest.raises(TypeError, match="rng"):
            matched_empty_time_null(np.array([1.0, 2.0]), (0.0, 10.0))
        with pytest.raises(ValueError, match="event_times"):
            matched_empty_time_null(np.array([1.0, np.nan]), (0.0, 10.0), rng=0)
        with pytest.raises(ValueError):
            matched_empty_time_null(np.array([1.0]), (5.0, 5.0), rng=0)
        with pytest.raises(ValueError):
            matched_empty_time_null(np.array([1.0]), (0.0, 10.0), exclude_windows=[(4.0, 2.0)], rng=0)
        with pytest.raises(ValueError):
            matched_empty_time_null(np.array([1.0]), (0.0, 10.0), min_gap_s=-0.1, rng=0)
        with pytest.raises(ValueError):
            matched_empty_time_null(
                np.array([1.0, 2.0]), (0.0, 10.0), exclude_windows=[(0.0, 10.0)], rng=0
            )
        with pytest.raises(ValueError):
            matched_empty_time_null(
                np.array([1.0, 2.0, 3.0]), (0.0, 1.0), min_gap_s=0.6, rng=0
            )

    def test_physical_time_min_gap_across_long_exclusion_and_bounds(self):
        """F15: two 0.4 s windows separated by a 5 s excluded block fit 2 events with min_gap_s=1.0."""
        from jnwb.permutation import matched_empty_time_null

        excludes = [(0.4, 5.4)]
        for seed in range(25):
            out = matched_empty_time_null(
                np.array([0.1, 5.6]),
                (0.0, 5.8),
                exclude_windows=excludes,
                min_gap_s=1.0,
                rng=seed,
            )
            assert out.shape == (2,)
            assert np.all(np.diff(out) >= 1.0)
            assert np.all(((out >= 0.0) & (out <= 0.4)) | ((out >= 5.4) & (out <= 5.8)))


class TestPrivateCallersBitIdentical:
    def test_surrogate_source_circular_shift_bit_identical(self):
        from jnwb.connectivity._common import _surrogate_source

        a = np.arange(5 * 30, dtype=float).reshape(5, 30)
        got = _surrogate_source(a, np.random.default_rng(17))
        ref_rng = np.random.default_rng(17)
        lo = max(1, 30 // 10)
        expected = np.empty_like(a)
        for i in range(5):
            expected[i] = np.roll(a[i], int(ref_rng.integers(lo, max(lo + 1, 30 - lo))))
        np.testing.assert_array_equal(got, expected)

    def test_null_index_circular_shift_bit_identical(self):
        from jnwb.jrsa._inference import _null_index

        got = _null_index(np.random.default_rng(23), 25, "circular_shift", None)
        ref_rng = np.random.default_rng(23)
        expected = np.roll(np.arange(25), int(ref_rng.integers(0, 25)))
        np.testing.assert_array_equal(got, expected)

    def test_cross_modal_comparison_bit_identical(self):
        from jnwb.statistics._regression import cross_modal_comparison

        gen = np.random.default_rng(99)
        tfr = gen.normal(size=100)
        spk = gen.normal(size=100)
        res = cross_modal_comparison(
            tfr, spk, bin_ms=10.0, lag_range_ms=(-100.0, 100.0), n_permutations=25, seed=7
        )
        # Pinned pre-refactor values for seed=7 on this fixture.
        assert res["lag_corrected_pvalue"] == pytest.approx(0.8846153846153846, rel=0, abs=0)
        assert res["lag_ms"] == pytest.approx(-10.0, rel=0, abs=0)
        assert res["surrogate_seed_entropy"] == 7


def test_permutation_plan_matches_permute_labels():
    import hashlib

    rng = np.random.default_rng(123)
    labels = rng.integers(0, 3, size=60)
    groups = np.repeat(np.arange(5), 12)
    plan = build_permutation_plan(labels, groups, n_permutations=10, rng=17)
    for _, row in plan["draw_manifest"].iterrows():
        p = permute_labels(
            labels, groups=groups, scheme="within_group", rng=np.random.default_rng(int(row["seed"]))
        )
        digest = hashlib.sha256(np.ascontiguousarray(p).tobytes()).hexdigest()
        assert digest == row["label_digest"]


def test_matched_empty_time_null_tight_fallback_stays_admissible():
    """R4-01: tight multi-window fallback must never emit timestamps inside excluded windows."""
    excl = [(0.7, 1.5), (1.51, 2.0)]
    for seed in range(15):
        out = jnwb.matched_empty_time_null(
            np.array([0.1, 0.2, 0.3, 0.4]),
            recording_span=(0.0, 2.7),
            exclude_windows=excl,
            n_events=4,
            min_gap_s=0.6,
            rng=seed,
        )
        assert out.shape == (4,)
        assert np.all(np.diff(out) >= 0.6 - 1e-12)
        for t in out:
            assert not (0.7 < t < 1.5), f"seed={seed} emitted excluded timestamp {t}"
            assert not (1.51 < t < 2.0), f"seed={seed} emitted excluded timestamp {t}"

