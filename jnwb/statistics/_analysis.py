"""``StatisticalAnalysis`` and the module-level FDR correction that forwards to it."""

from __future__ import annotations

import warnings
from typing import Dict, Optional, Sequence, Tuple, Union
import numpy as np
from .._bins import refuse_nonfinite_times
from .._rng import DEFAULT_SEED, RNGLike, surrogate_rng
from .._spread import is_constant as _is_constant, percentile_interval
from scipy import stats
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ._tests import clopper_pearson, mann_whitney_p_floor, exact_sign_flip, _tie_tolerance, _zero_spread_t


def fdr_correct(
    p_values: Union[Sequence[float], np.ndarray],
    method: str = "bh",
) -> np.ndarray:
    """Benjamini-Hochberg (or compatible) FDR across a hypothesis family.

    This one forwards the other way: `StatisticalAnalysis.fdr_correct` holds the
    implementation and this module-level name delegates to it. The other three
    module/class pairs in this file run class -> module.

    Args:
        p_values: 1-D array of raw p-values (one per hypothesis).
        method: Passed to ``scipy.stats.false_discovery_control``. Default "bh".

    Returns:
        np.ndarray: FDR-adjusted q-values, a 1-D array of ``p_values.size`` entries. A 2-D
        input is flattened in C order first, so the result is not the input's shape.

    Raises:
        ValueError: If ``p_values`` contains a non-finite entry (NaN or Inf).

    References:
        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate. J. R.
        Stat. Soc. B. doi:10.1111/j.2517-6161.1995.tb02031.x -- the step-up procedure,
        returned as adjusted p-values (``method='bh'``).
        Benjamini, Y., & Yekutieli, D. (2001). The control of the false discovery rate in
        multiple testing under dependency. Ann. Stat. doi:10.1214/aos/1013699998
        -- ``method='by'``, valid under arbitrary dependence.
    """
    return StatisticalAnalysis.fdr_correct(p_values, method=method)


_TEST_CHOICES = ("both", "parametric", "nonparametric")


_CORRELATION_METHODS = ("both", "pearson", "spearman")

#: Values drawn per `bootstrap_ci` block: 2**22 float64 values, 32 MiB.
_BOOTSTRAP_BLOCK_ELEMENTS = 1 << 22


def _resolve_test_choice(test: str, func_name: str) -> Tuple[bool, bool]:
    """Map a ``test=`` argument to ``(run_parametric, run_nonparametric)``.

    Callers use this to declare one primary test. The unselected test is then not
    computed at all, rather than computed and filtered out of the return: a pre-registered
    family budget is a statement about how many tests were performed, and filtering a dual
    result afterwards leaves that count outside the caller's control.
    """
    if not isinstance(test, str) or test not in _TEST_CHOICES:
        raise ValueError(
            f"{func_name}: test must be one of {_TEST_CHOICES}; got {test!r}. "
            f"Use 'both' (the default) for the dual exploratory report."
        )
    return test in ("both", "parametric"), test in ("both", "nonparametric")


def _require_draws(count, func_name: str, name: str) -> None:
    """Refuse a bootstrap or permutation count below 1, naming the function and the argument."""
    if isinstance(count, bool) or not np.isfinite(count) or count < 1:
        raise ValueError(f"{func_name}: {name} must be finite and >= 1, got {count}")


class StatisticalAnalysis:
    """
    Dual statistical testing with honest multiple-comparison handling.

    Workflow:
        result = StatisticalAnalysis.compare_groups(group1, group2, paired=False)

    Family-wise FDR (across many hypotheses):
        q = StatisticalAnalysis.fdr_correct(p_values)
    """

    ALPHA = 0.05

    @staticmethod
    def fdr_correct(
        p_values: Union[Sequence[float], np.ndarray],
        method: str = "bh",
    ) -> np.ndarray:
        """
        Benjamini-Hochberg (or compatible) FDR across a hypothesis family.

        Args:
            p_values: 1-D array of raw p-values (one per hypothesis)
            method: passed to ``scipy.stats.false_discovery_control``

        Returns:
            FDR-adjusted q-values, a 1-D array of ``p_values.size`` entries. A 2-D input is
            flattened in C order first, so the result is not the input's shape.

        Raises:
            ValueError: If ``p_values`` contains a non-finite entry (NaN or Inf).

        References:
            Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate. J. R.
            Stat. Soc. B. doi:10.1111/j.2517-6161.1995.tb02031.x -- the step-up
            procedure, returned as adjusted p-values (``method='bh'``).
            Benjamini, Y., & Yekutieli, D. (2001). The control of the false discovery rate
            in multiple testing under dependency. Ann. Stat. doi:10.1214/aos/1013699998
            -- ``method='by'``, valid under arbitrary dependence.
        """
        p = np.asarray(p_values, dtype=float).ravel()
        if p.size == 0:
            return p
        refuse_nonfinite_times(p, "fdr_correct", "p_values")
        return np.asarray(stats.false_discovery_control(p, method=method), dtype=float)

    @staticmethod
    def _uncorrected_flags(
        param_p: Optional[float] = None,
        nonparam_p: Optional[float] = None,
        selector: str = "test",
    ) -> Dict:
        """Single-comparison unadjusted significance flags; not family-wise FDR.

        A test that was not run contributes no flag, so ``n_tests`` is the number of tests
        actually performed rather than the number the function is capable of performing.
        That is the number a pre-registered family budget is spent against. ``selector`` is
        the caller's argument that chose the test, named in the note.
        """
        flags: Dict = {}
        if param_p is not None:
            flags["significant_parametric"] = float(param_p) < StatisticalAnalysis.ALPHA
        if nonparam_p is not None:
            flags["significant_nonparametric"] = float(nonparam_p) < StatisticalAnalysis.ALPHA

        n_tests = len(flags)
        dual = n_tests == 2
        flags["multiple_comparison"] = {
            "applied": False,
            "method": None,
            "reason": "single_comparison_dual_report" if dual else "single_comparison_one_test",
            "n_tests": n_tests,
            "note": (
                (
                    "Parametric and nonparametric tests are dual exploratory reports. "
                    if dual
                    else f"One test was performed, as selected by {selector}=. "
                )
                + "Use StatisticalAnalysis.fdr_correct(p_values) across a hypothesis family."
            ),
        }
        return flags

    @staticmethod
    def _bootstrap_mean_diff_ci(
        a: np.ndarray,
        b: np.ndarray,
        paired: bool,
        n_bootstrap: int = 2000,
        ci: float = 0.95,
        rng: RNGLike = DEFAULT_SEED,
    ) -> Dict:
        _require_draws(n_bootstrap, "_bootstrap_mean_diff_ci", "n_bootstrap")
        rng, seed_entropy = surrogate_rng(rng, "_bootstrap_mean_diff_ci")
        if paired and len(a) == len(b) and len(a) > 1:
            diffs = a - b
            n = len(diffs)
            rows_per_block = max(1, _BOOTSTRAP_BLOCK_ELEMENTS // max(n, 1))
            blocks = []
            for start in range(0, n_bootstrap, rows_per_block):
                rows = min(rows_per_block, n_bootstrap - start)
                idx = rng.integers(0, n, size=(rows, n))
                blocks.append(diffs[idx].mean(axis=1))
            stats_boot = np.concatenate(blocks) if blocks else np.array([])
            observed = float(np.mean(diffs))
        else:
            if len(a) < 1 or len(b) < 1:
                return {
                    "observed_mean_diff": float("nan"),
                    "bootstrap_ci": (float("nan"), float("nan")),
                    "n_bootstrap": int(n_bootstrap),
                    "surrogate_seed_entropy": seed_entropy,
                }
            na, nb = len(a), len(b)
            if na == nb:
                rows_per_block = max(1, _BOOTSTRAP_BLOCK_ELEMENTS // max(2 * na, 1))
                blocks = []
                for start in range(0, n_bootstrap, rows_per_block):
                    rows = min(rows_per_block, n_bootstrap - start)
                    idx = rng.integers(0, na, size=(rows, 2, na))
                    blocks.append(a[idx[:, 0]].mean(axis=1) - b[idx[:, 1]].mean(axis=1))
                stats_boot = np.concatenate(blocks) if blocks else np.array([])
            else:
                rows_per_block = max(1, _BOOTSTRAP_BLOCK_ELEMENTS // max(na + nb, 1))
                blocks = []
                for start in range(0, n_bootstrap, rows_per_block):
                    rows = min(rows_per_block, n_bootstrap - start)
                    idx_a = np.empty((rows, na), dtype=np.intp)
                    idx_b = np.empty((rows, nb), dtype=np.intp)
                    for r in range(rows):
                        idx_a[r] = rng.integers(0, na, size=na)
                        idx_b[r] = rng.integers(0, nb, size=nb)
                    blocks.append(a[idx_a].mean(axis=1) - b[idx_b].mean(axis=1))
                stats_boot = np.concatenate(blocks) if blocks else np.array([])
            observed = float(np.mean(a) - np.mean(b))

        lo, hi = percentile_interval(stats_boot, ci)
        return {
            "observed_mean_diff": observed,
            "bootstrap_ci": (float(lo), float(hi)),
            "n_bootstrap": int(n_bootstrap),
            "ci": float(ci),
            "surrogate_seed_entropy": seed_entropy,
        }

    @staticmethod
    def compare_groups(
        group1: np.ndarray,
        group2: np.ndarray,
        paired: bool = False,
        n_bootstrap: int = 2000,
        rng: RNGLike = DEFAULT_SEED,
        *,
        test: str = "both",
    ) -> Dict:
        """
        Compare two groups: parametric (t-test) + non-parametric (Mann-Whitney / Wilcoxon).

        Effect sizes are named explicitly:
        - paired: Cohen's dz = mean(diff) / std(diff)
        - independent: Cohen's d (pooled within-group SD)

        Does **not** apply FDR to the two dual-test p-values.

        A test the data cannot support -- an empty group, one observation per group, two
        identical constant groups, or paired groups whose every difference is zero -- reports
        its ``statistic`` and ``pval`` as NaN, a t-test's ``df`` as float NaN, and its
        ``significant_*`` flag is False. An effect size whose SD is zero or undefined is NaN.
        Constant groups at different values, or paired groups whose differences are one
        non-zero constant, have no spread: the t-test's ``statistic`` is -inf or +inf and its
        ``pval`` 0.0. Constancy is tested by exact equality, so 0.3 and 0.5 behave alike, and
        paired differences constant only up to round-off (``[1.1, 2.1, 3.1, 4.1]`` against
        ``[1, 2, 3, 4]``) give a finite, huge ``statistic`` (about 9e14) and a ``pval``
        near 0.

        Non-finite values are dropped before the test, with a RuntimeWarning that counts them
        per group; with ``paired=True`` a pair holding one is dropped whole and counted as a pair.

        The result carries ``surrogate_seed_entropy``: the entropy the resamples ran on
        (the seed for an int ``rng``, the fresh OS entropy drawn for ``rng=None``, None
        for a ``Generator``).

        Args:
            test: Which test to perform -- ``"both"`` (default), ``"parametric"`` or
                ``"nonparametric"``. Naming one runs only that test: the other is not
                computed and its keys are absent from the result. Declare the primary test
                here when a pre-registered analysis budgets one test per hypothesis;
                leaving the default runs two and spends two.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
            ValueError: If ``n_bootstrap < 1`` (or non-finite/bool), ``test`` is not
                ``"both"``, ``"parametric"``, or ``"nonparametric"``, or ``paired=True``
                with unequal group lengths or fewer than 2 finite pairs.
        """
        _require_draws(n_bootstrap, "compare_groups", "n_bootstrap")
        run_param, run_nonparam = _resolve_test_choice(test, "compare_groups")

        # Resolved here so the result names the entropy it ran on; the generator is
        # what `_bootstrap_mean_diff_ci` draws from. An int draws the stream
        # `resolve_rng` always drew; a Generator is used in place (entropy None).
        rng, seed_entropy = surrogate_rng(rng, "compare_groups")

        group1 = np.asarray(group1).flatten()
        group2 = np.asarray(group2).flatten()

        if paired:
            if len(group1) != len(group2):
                raise ValueError(
                    "compare_groups(paired=True) requires equal group lengths; "
                    f"got n1={len(group1)}, n2={len(group2)}"
                )
            mask = np.isfinite(group1) & np.isfinite(group2)
            valid1 = group1[mask]
            valid2 = group2[mask]
            if len(valid1) < 2:
                raise ValueError(
                    "compare_groups(paired=True) requires at least two paired observations "
                    f"after excluding non-finite values; got n={len(valid1)}"
                )
        else:
            valid1 = group1[np.isfinite(group1)]
            valid2 = group2[np.isfinite(group2)]
        n_dropped1 = len(group1) - len(valid1)
        n_dropped2 = len(group2) - len(valid2)
        if paired and n_dropped1:
            warnings.warn(
                f"compare_groups: dropped {n_dropped1} pair(s) holding a non-finite value. "
                "The test is on the remaining pairs.",
                RuntimeWarning,
                stacklevel=2,
            )
        elif n_dropped1 or n_dropped2:
            warnings.warn(
                f"compare_groups: dropped {n_dropped1 + n_dropped2} non-finite sample(s) "
                f"({n_dropped1} from group1, {n_dropped2} from group2). The test is on the "
                "remaining samples.",
                RuntimeWarning,
                stacklevel=2,
            )

        result: Dict = {
            "n1": len(valid1),
            "n2": len(valid2),
            "mean1": np.mean(valid1) if len(valid1) > 0 else np.nan,
            "mean2": np.mean(valid2) if len(valid2) > 0 else np.nan,
            "std1": np.std(valid1, ddof=1) if len(valid1) > 1 else np.nan,
            "std2": np.std(valid2, ddof=1) if len(valid2) > 1 else np.nan,
            "sem1": stats.sem(valid1) if len(valid1) > 0 else np.nan,
            "sem2": stats.sem(valid2) if len(valid2) > 0 else np.nan,
            "median1": np.median(valid1) if len(valid1) > 0 else np.nan,
            "median2": np.median(valid2) if len(valid2) > 0 else np.nan,
            "iqr1": stats.iqr(valid1) if len(valid1) > 0 else np.nan,
            "iqr2": stats.iqr(valid2) if len(valid2) > 0 else np.nan,
            "mad1": stats.median_abs_deviation(valid1) if len(valid1) > 0 else np.nan,
            "mad2": stats.median_abs_deviation(valid2) if len(valid2) > 0 else np.nan,
            "surrogate_seed_entropy": seed_entropy,
        }

        if paired:
            if run_param:
                t_stat, t_pval = stats.ttest_rel(valid1, valid2)
                df = len(valid1) - 1
                diff = valid1 - valid2
                if _is_constant(diff):
                    # Zero spread, tested exactly; scipy sees it only when the computed SD is 0.
                    t_stat, t_pval = _zero_spread_t(valid1[0], valid2[0])
                    cohens_dz = float("nan")
                else:
                    sd_diff = np.std(diff, ddof=1)
                    cohens_dz = float(np.mean(diff) / sd_diff) if sd_diff > 0 else float("nan")
                # An undefined test (e.g. identical groups) stays NaN rather than reading as
                # statistic 0.0 and p 1.0, which is a measured null result.
                result["parametric"] = {
                    "test": "paired_t_test",
                    "statistic": float(t_stat),
                    "pval": float(t_pval),
                    # A test with no estimate has no degrees of freedom either.
                    "df": float("nan") if np.isnan(t_stat) else int(df),
                    "effect_size": cohens_dz,
                    "effect_size_name": "cohens_dz",
                }
            if run_nonparam:
                w_stat, w_pval = stats.wilcoxon(valid1, valid2)
                # The default zero_method drops zero differences; with none left there is no
                # rank to test, yet scipy returns statistic 0.0 and p 1.0.
                if not np.any(valid1 != valid2):
                    w_stat, w_pval = float("nan"), float("nan")
                result["non_parametric"] = {
                    "test": "wilcoxon",
                    "statistic": float(w_stat),
                    "pval": float(w_pval),
                }
            paired_flag = True
        else:
            df = len(valid1) + len(valid2) - 2
            if run_param:
                t_stat, t_pval = stats.ttest_ind(valid1, valid2)
                both_constant = bool(len(valid1) and len(valid2)
                                     and _is_constant(valid1) and _is_constant(valid2))
                if both_constant and df > 0:
                    t_stat, t_pval = _zero_spread_t(valid1[0], valid2[0])
                # A one-observation group adds nothing to the pooled sum of squares; its
                # ddof=1 variance is NaN, and 0 * NaN made the pooled SD NaN and d read 0.0.
                ss1 = (len(valid1) - 1) * np.var(valid1, ddof=1) if len(valid1) > 1 else 0.0
                ss2 = (len(valid2) - 1) * np.var(valid2, ddof=1) if len(valid2) > 1 else 0.0
                pooled_std = np.sqrt((ss1 + ss2) / df) if df > 0 else 0.0
                cohens_d = (
                    (np.mean(valid1) - np.mean(valid2)) / pooled_std
                    if not both_constant and len(valid1) and len(valid2) and pooled_std > 0
                    else float("nan")
                )
                result["parametric"] = {
                    "test": "independent_t_test",
                    "statistic": float(t_stat),
                    "pval": float(t_pval),
                    "df": float("nan") if np.isnan(t_stat) else int(df),
                    "effect_size": float(cohens_d),
                    "effect_size_name": "cohens_d_pooled",
                }
            if run_nonparam:
                u_stat, u_pval = stats.mannwhitneyu(valid1, valid2, alternative="two-sided")
                # Every value tied: the ranks carry no order, scipy 1.17 returns p 1.0 and 1.18
                # NaN. The p reads NaN on both, as the Wilcoxon branch above does.
                if (len(valid1) and len(valid2) and _is_constant(valid1) and _is_constant(valid2)
                        and valid1[0] == valid2[0]):
                    u_pval = float("nan")
                result["non_parametric"] = {
                    "test": "mann_whitney_u",
                    "statistic": float(u_stat),
                    "pval": float(u_pval),
                }
            paired_flag = False

        result.update(
            StatisticalAnalysis._uncorrected_flags(
                result["parametric"]["pval"] if run_param else None,
                result["non_parametric"]["pval"] if run_nonparam else None,
            )
        )
        result["mean_diff_ci"] = StatisticalAnalysis._bootstrap_mean_diff_ci(
            valid1, valid2, paired=paired_flag, n_bootstrap=n_bootstrap, rng=rng
        )
        return result

    @staticmethod
    def compare_multiple_groups(
        groups: Dict[str, np.ndarray],
        *,
        test: str = "both",
    ) -> Dict:
        """Compare multiple groups: ANOVA + Kruskal-Wallis (no 2-test FDR).

        A test the data cannot support -- an empty group, one observation per group for the
        ANOVA, or identical constant groups -- reports its ``statistic`` and ``pval`` as NaN,
        and its ``significant_*`` flag is False; an ANOVA with no estimate reports
        ``df_between`` and ``df_within`` as float NaN, and ``group_sizes`` keeps the counts.
        ``eta_squared`` is NaN when a group is empty or the data have no variance. It is 1.0
        when every group is constant and the groups differ, including one observation per
        group: all the variance then lies between groups, although the ANOVA, with no
        within-group degrees of freedom, has no statistic or p-value.

        Args:
            test: Which test to perform -- ``"both"`` (default), ``"parametric"``
                (one-way ANOVA) or ``"nonparametric"`` (Kruskal-Wallis). Naming one runs
                only that test; the other is not computed and its keys are absent.

        Raises:
            ValueError: If ``test`` is not ``"both"``, ``"parametric"``, or
                ``"nonparametric"``.
        """
        run_param, run_nonparam = _resolve_test_choice(test, "compare_multiple_groups")

        group_data = [np.asarray(g).flatten() for g in groups.values()]
        group_data = [g[np.isfinite(g)] for g in group_data]
        group_names = list(groups.keys())

        k = len(group_data)
        n_total = sum(len(g) for g in group_data)
        df_between = k - 1
        df_within = n_total - k

        result = {
            "n_groups": len(group_names),
            "group_names": group_names,
            "group_sizes": [len(g) for g in group_data],
            "group_means": [np.mean(g) if len(g) > 0 else np.nan for g in group_data],
            "group_stds": [np.std(g, ddof=1) if len(g) > 1 else np.nan for g in group_data],
            "group_sems": [stats.sem(g) if len(g) > 0 else np.nan for g in group_data],
            "group_medians": [np.median(g) if len(g) > 0 else np.nan for g in group_data],
            "group_iqrs": [stats.iqr(g) if len(g) > 0 else np.nan for g in group_data],
            "group_mads": [
                stats.median_abs_deviation(g) if len(g) > 0 else np.nan for g in group_data
            ],
        }

        if run_param:
            f_stat, f_pval = stats.f_oneway(*group_data)
            grand_mean = np.concatenate(group_data).mean() if len(group_data) > 0 else 0
            ss_between = sum(len(g) * (np.mean(g) - grand_mean) ** 2 for g in group_data)
            ss_total = sum(np.sum((g - grand_mean) ** 2) for g in group_data)
            # No variance at all leaves no share of it to explain: 0/0, not 0.
            eta_squared = ss_between / ss_total if ss_total > 0 else float("nan")
            # The sums of squares of constant data are rounding residue, not zero; decide the
            # two degenerate cases exactly. An empty group, or a non-finite value, keeps the NaN
            # computed above.
            if group_data and all(len(g) and np.all(np.isfinite(g)) for g in group_data):
                if _is_constant(np.concatenate(group_data)):
                    eta_squared = float("nan")
                elif all(_is_constant(g) for g in group_data):
                    eta_squared = 1.0
            result["parametric"] = {
                "test": "one_way_anova",
                "statistic": float(f_stat),
                "pval": float(f_pval),
                # A test with no estimate has no degrees of freedom; group_sizes keeps the counts.
                "df_between": float("nan") if np.isnan(f_stat) else int(df_between),
                "df_within": float("nan") if np.isnan(f_stat) else int(df_within),
                "effect_size": float(eta_squared),
                "effect_size_name": "eta_squared",
            }
        if run_nonparam:
            h_stat, h_pval = stats.kruskal(*group_data)
            result["non_parametric"] = {
                "test": "kruskal_wallis",
                "statistic": float(h_stat),
                "pval": float(h_pval),
            }

        result.update(
            StatisticalAnalysis._uncorrected_flags(
                result["parametric"]["pval"] if run_param else None,
                result["non_parametric"]["pval"] if run_nonparam else None,
            )
        )
        return result

    @staticmethod
    def correlate(x: np.ndarray, y: np.ndarray, *, method: str = "both") -> Dict:
        """Correlate two variables: Pearson r + Spearman rho (no 2-test FDR).

        A constant input has no correlation: that block reports ``statistic``, ``pval``,
        ``effect_size`` and ``df`` as float NaN, and its ``significant_*`` flag is False. A
        defined correlation keeps its integer ``df``. A pair with a NaN or infinite value in
        either variable is dropped, and ``n`` counts the pairs kept.

        Args:
            method: Which correlation to compute -- ``"both"`` (default), ``"pearson"``
                (returned under ``parametric``) or ``"spearman"`` (under ``non_parametric``).
                Naming one computes only that one; the other is not computed and its keys
                are absent. Name the correlation before seeing the data when the analysis
                budgets one test per hypothesis; the default runs two and spends two.

        Raises:
            ValueError: If ``method`` is not ``"both"``, ``"pearson"``, or ``"spearman"``.
        """
        if not isinstance(method, str) or method not in _CORRELATION_METHODS:
            raise ValueError(
                f"correlate: method must be one of {_CORRELATION_METHODS}; got {method!r}."
            )
        run_pearson = method in ("both", "pearson")
        run_spearman = method in ("both", "spearman")

        x = np.asarray(x).flatten()
        y = np.asarray(y).flatten()

        valid = np.isfinite(x) & np.isfinite(y)
        x_valid = x[valid]
        y_valid = y[valid]

        if len(x_valid) < 3:
            return {"error": "Insufficient valid samples"}

        df = len(x_valid) - 2
        result: Dict = {"n": len(x_valid)}
        if run_pearson:
            r_pearson, p_pearson = stats.pearsonr(x_valid, y_valid)
            result["parametric"] = {
                "test": "pearson_r",
                # NaN (e.g. zero-variance input) is propagated, not rewritten to 0.0/1.0 --
                # "undefined" and "measured zero correlation" are different claims.
                "statistic": float(r_pearson),
                "pval": float(p_pearson),
                # A correlation with no estimate has no degrees of freedom either.
                "df": float("nan") if np.isnan(r_pearson) else int(df),
                "effect_size": float(r_pearson**2),
                "effect_size_name": "r_squared",
            }
        if run_spearman:
            rho_spearman, p_spearman = stats.spearmanr(x_valid, y_valid)
            result["non_parametric"] = {
                "test": "spearman_rho",
                "statistic": float(rho_spearman),
                "pval": float(p_spearman),
                "df": float("nan") if np.isnan(rho_spearman) else int(df),
                "effect_size": float(rho_spearman**2),
                "effect_size_name": "rho_squared",
            }
        result.update(
            StatisticalAnalysis._uncorrected_flags(
                result["parametric"]["pval"] if run_pearson else None,
                result["non_parametric"]["pval"] if run_spearman else None,
                selector="method",
            )
        )
        return result

    @staticmethod
    def bootstrap_ci(
        data: np.ndarray,
        statistic_func=np.mean,
        n_bootstrap: int = 10000,
        ci: float = 0.95,
        rng: RNGLike = DEFAULT_SEED,
    ) -> Dict:
        """Bootstrap confidence intervals + parametric CI.

        ``rng`` defaults to the seed this function used to hide in its body; pass ``None``
        for fresh entropy, or a ``Generator`` to keep one stream across calls.
        ``surrogate_seed_entropy`` is the entropy the resamples ran on: the seed for an
        int ``rng``, the fresh OS entropy drawn for ``rng=None``, None for a ``Generator``.

        Non-finite values are dropped with a RuntimeWarning that counts them.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
            ValueError: If ``n_bootstrap < 1`` (or non-finite/bool), or if fewer than
                2 finite samples remain in ``data``.
        """
        _require_draws(n_bootstrap, "bootstrap_ci", "n_bootstrap")
        rng, seed_entropy = surrogate_rng(rng, "bootstrap_ci")

        data = np.asarray(data).flatten()
        n_in = len(data)
        data = data[np.isfinite(data)]
        if len(data) < n_in:
            warnings.warn(
                f"bootstrap_ci: dropped {n_in - len(data)} non-finite sample(s). The interval "
                "is on the remaining samples.",
                RuntimeWarning,
                stacklevel=2,
            )
        if len(data) < 2:
            raise ValueError(
                f"bootstrap_ci: need at least 2 finite samples for CI; got {len(data)}."
            )

        mean = np.mean(data)
        sem = stats.sem(data)
        t_crit = stats.t.ppf((1 + ci) / 2, len(data) - 1)
        parametric_ci = (mean - t_crit * sem, mean + t_crit * sem)

        # Resamples are drawn a block of rows per call. One call for r rows draws the same
        # numbers as r calls of one row, so a seed gives the resamples the per-row loop gave.
        n = len(data)
        rows_per_block = max(1, _BOOTSTRAP_BLOCK_ELEMENTS // max(n, 1))
        blocks = []
        for start in range(0, n_bootstrap, rows_per_block):
            rows = min(rows_per_block, n_bootstrap - start)
            resamples = rng.choice(data, size=(rows, n), replace=True)
            if statistic_func is np.mean:
                blocks.append(np.mean(resamples, axis=1))
            else:
                blocks.append(np.array([statistic_func(r) for r in resamples]))
        bootstrap_stats = np.concatenate(blocks) if blocks else np.array([])
        bootstrap_ci = tuple(percentile_interval(bootstrap_stats, ci))

        return {
            "statistic": float(statistic_func(data)),
            "parametric_ci": tuple(float(x) for x in parametric_ci),
            "bootstrap_ci": tuple(float(x) for x in bootstrap_ci),
            "bootstrap_std": float(np.std(bootstrap_stats)),
            "surrogate_seed_entropy": seed_entropy,
        }

    @staticmethod
    def permutation_test(
        x: np.ndarray,
        y: np.ndarray,
        n_permutations: int = 5000,
        rng: RNGLike = DEFAULT_SEED,
    ) -> Dict:
        """Permutation test for the difference in means between two samples.

        **This is a flat shuffle. Do not use it on grouped or nested data.** Every
        observation is treated as exchangeable with every other, so trials nested in
        sessions, blocks, subjects or cycles are shuffled across that structure and the
        null absorbs the between-group differences the design confounds the effect with.
        The resulting p-value is anticonservative, and nothing here detects the nesting or
        warns: the two samples are the only structure this function is given.

        Measured on a confounded design whose true condition effect is zero -- two sessions
        with baselines 0.0 and 6.0, 12 vs 4 trials in one and 4 vs 12 in the other -- the
        flat null has standard deviation 1.07 and returns p = 0.0025, while a within-group
        null over the same data has standard deviation 0.17 and returns p = 0.24. The flat
        shuffle reports a significant effect that does not exist.

        For grouped data use ``jnwb.permute_labels(labels, groups=..., scheme=
        "within_group", rng=...)``, which takes the exchangeability structure explicitly,
        or ``jnwb.cluster_permutation_test(X, Y, groups=..., scheme="within_group")`` when
        the comparison is over time or frequency. Grouping arguments are deliberately not
        accepted here; ``permute_labels`` already implements the schemes.

        Non-finite samples are dropped with a warning. ``pval`` and every statistic are NaN,
        and ``significant`` False, when either sample keeps fewer than two values or the
        pooled values are not finite once centred on their mean (a sum that overflows).

        ``rng`` defaults to the seed this function used to hide in its body; pass ``None``
        for fresh entropy, or a ``Generator`` to keep one stream across calls.

        ``scheme`` in the result is always ``'global'``: the flat shuffle is the scheme it draws.
        ``surrogate_seed_entropy`` is the entropy the permutations ran on: the seed for an
        int ``rng``, the fresh OS entropy drawn for ``rng=None``, None for a ``Generator``.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
            ValueError: If ``n_permutations < 1`` (or non-finite/bool) or if ``x`` or ``y``
                is invalid.
        """
        _require_draws(n_permutations, "permutation_test", "n_permutations")
        rng, seed_entropy = surrogate_rng(rng, "permutation_test")

        x = np.asarray(x, dtype=float).flatten()
        y = np.asarray(y, dtype=float).flatten()

        n_x_in, n_y_in = len(x), len(y)
        x = x[np.isfinite(x)]
        y = y[np.isfinite(y)]
        n_dropped = (n_x_in - len(x)) + (n_y_in - len(y))
        if n_dropped:
            warnings.warn(
                f"permutation_test: dropped {n_dropped} non-finite sample(s) "
                f"({n_x_in - len(x)} from x, {n_y_in - len(y)} from y). The test is on the "
                "remaining samples.",
                RuntimeWarning,
                stacklevel=2,
            )
        combined = np.concatenate([x, y])
        if len(x) >= 2 and len(y) >= 2:
            with np.errstate(over="ignore", invalid="ignore"):
                combined = combined - np.mean(combined)  # see _tie_tolerance
        # Every comparison against a NaN observed difference was False, so the exceedance
        # count was 0 and the p-value came out at its floor, 1/(B+1): two all-NaN groups,
        # or finite values whose sum overflows, reported significant=True.
        if len(x) < 2 or len(y) < 2 or not np.all(np.isfinite(combined)):
            return {
                "observed_difference": float("nan"),
                "pval": float("nan"),
                "perm_mean": float("nan"),
                "perm_std": float("nan"),
                "significant": False,
                "n_x": len(x),
                "n_y": len(y),
                "scheme": "global",
                "surrogate_seed_entropy": seed_entropy,
            }

        n_x = len(x)
        n_total = len(combined)
        obs_diff = np.mean(combined[:n_x]) - np.mean(combined[n_x:])

        perm_diffs = np.empty(n_permutations)
        scale = n_total / (n_total - n_x)
        for i in range(n_permutations):
            perm_idx = rng.permutation(n_total)
            perm_diffs[i] = np.mean(combined[perm_idx[:n_x]]) * scale

        k = _count_at_least_as_extreme(perm_diffs, obs_diff, "two-sided",
                                       atol=_tie_tolerance(combined))
        p_value = _p_from_count(k, n_permutations, "two-sided")

        return {
            "observed_difference": float(obs_diff),
            "pval": float(p_value),
            "perm_mean": float(np.mean(perm_diffs)),
            "perm_std": float(np.std(perm_diffs)),
            "significant": p_value < 0.05,
            "n_x": len(x),
            "n_y": len(y),
            "scheme": "global",
            "surrogate_seed_entropy": seed_entropy,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Exploratory API  (no q-values, no FDR theatre)
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def exploratory_compare(
        group1: np.ndarray,
        group2: np.ndarray,
        paired: bool = False,
        n_bootstrap: int = 2000,
        rng: RNGLike = DEFAULT_SEED,
        *,
        test: str = "both",
    ) -> Dict:
        """
        Dual parametric + non-parametric comparison for **exploratory analysis**.

        Pass ``test="parametric"`` or ``test="nonparametric"`` to name one primary test;
        only that one is computed and only its keys are returned. The default runs both.
        ``rng`` seeds the bootstrap interval, as in ``compare_groups``; its default is the
        seed ``compare_groups`` uses.

        Every p-value in the result is raw. No key in it is FDR-corrected, and no key
        claims to be: corrected values are spelled ``q_`` and are returned only by
        ``confirmatory_compare``. Do **not** cite these p-values as publication-level
        inference without applying ``fdr_correct()`` across the full hypothesis family.

        Equivalent to ``compare_groups`` minus the ``multiple_comparison`` block. The result
        carries ``correction: "none"``, so a consumer reading it can tell these p-values were
        not corrected without knowing which entry point produced them.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
            ValueError: If ``n_bootstrap < 1`` (or non-finite/bool), ``test`` is not
                ``"both"``, ``"parametric"``, or ``"nonparametric"``, or ``paired=True``
                with unequal group lengths or fewer than 2 finite pairs.

        References:
            Efron, B. (1979). Bootstrap methods: another look at the jackknife.
            Ann. Stat. doi:10.1214/aos/1176344552 -- the nonparametric bootstrap
            behind the mean-difference interval: resampling with replacement. The
            percentile interval over the resamples is jnwb's choice and is not in
            this paper. Computed by ``compare_groups`` through
            ``_bootstrap_mean_diff_ci``. This entry point only forwards there and
            strips the correction block; the p-values stay raw.
        """
        _require_draws(n_bootstrap, "exploratory_compare", "n_bootstrap")
        # Re-use compare_groups and strip the multiple_comparison block
        result = StatisticalAnalysis.compare_groups(
            group1, group2, paired=paired, n_bootstrap=n_bootstrap, rng=rng, test=test
        )
        result.pop("multiple_comparison", None)
        result["api"] = "exploratory"
        result["correction"] = "none"
        return result

    @staticmethod
    def exploratory_correlate(x: np.ndarray, y: np.ndarray, *, method: str = "both") -> Dict:
        """
        Dual Pearson r + Spearman rho for **exploratory analysis**.

        Pass ``method="pearson"`` or ``method="spearman"`` to name one correlation; only
        that one is computed and only its keys are returned. The default computes both.

        Every p-value in the result is raw, and so are the ``significant_*`` flags. The
        result carries ``correction: "none"``, as ``exploratory_compare`` does.

        Raises:
            ValueError: If ``method`` is not ``"both"``, ``"pearson"``, or ``"spearman"``.
        """
        result = StatisticalAnalysis.correlate(x, y, method=method)
        result.pop("multiple_comparison", None)
        result["api"] = "exploratory"
        result["correction"] = "none"
        return result

    @staticmethod
    def exploratory_multi(groups: Dict[str, np.ndarray], *, test: str = "both") -> Dict:
        """
        Dual ANOVA + Kruskal-Wallis for **exploratory analysis** of multiple groups.

        Every p-value in the result is raw and no key in it claims otherwise. Pass
        ``test="parametric"`` or ``test="nonparametric"`` to name one primary test; only
        that one is computed. The default runs both. The result carries
        ``correction: "none"``.

        Raises:
            ValueError: If ``test`` is not ``"both"``, ``"parametric"``, or
                ``"nonparametric"``.
        """
        result = StatisticalAnalysis.compare_multiple_groups(groups, test=test)
        result.pop("multiple_comparison", None)
        result["api"] = "exploratory"
        result["correction"] = "none"
        return result

    # ─────────────────────────────────────────────────────────────────────────
    # Confirmatory API  (requires hypothesis + alpha; returns q-values)
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def confirmatory_compare(
        group1: np.ndarray,
        group2: np.ndarray,
        hypothesis: str,
        alpha: float = 0.05,
        paired: bool = False,
        n_bootstrap: int = 2000,
        rng: RNGLike = DEFAULT_SEED,
    ) -> Dict:
        """
        **Confirmatory** two-group comparison.

        Requires an explicit ``hypothesis`` string documenting what is being
        tested.  Returns both raw p-values and BH-adjusted q-values (computed
        from the two dual-test p-values as a minimal within-comparison family).

        For cross-hypothesis correction (many units / channels / frequencies),
        collect the RAW ``result["parametric"]["pval"]`` across hypotheses and
        apply ``fdr_correct()`` once. Do not feed ``q_parametric`` back into
        ``fdr_correct()``: those values are already BH-adjusted within their own
        comparison, and adjusting them again compounds the two corrections. A
        p-value of 0.2694 becomes q = 0.3481 within its comparison and 0.3665
        after a second pass over twenty hypotheses. The error is conservative --
        it costs power rather than creating false positives -- but the resulting
        numbers no longer carry an FDR guarantee at any level.

        Args:
            group1, group2: Data arrays.
            hypothesis: Plain-language statement of what is being tested,
                e.g. "mean rate in condition A > mean rate in condition B".
            alpha: Significance threshold (default 0.05).
            paired: Whether to use a paired test.
            n_bootstrap: Bootstrap iterations for CI.
            rng: Int seed or ``Generator`` for the bootstrap interval, as in ``compare_groups``.

        Returns:
            Dict with all exploratory_compare keys plus:
                ``hypothesis``, ``alpha``, ``q_parametric``, ``q_nonparametric``,
                ``confirmed_parametric``, ``confirmed_nonparametric``, ``api``, and
                ``correction: "bh"``, the Benjamini-Hochberg step that produced ``q_*``
                (the ``pval`` keys stay raw).
            A test whose ``pval`` is NaN has a NaN q-value and is not confirmed.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
            ValueError: If ``hypothesis`` is empty, ``alpha`` is not in ``(0, 1)``,
                ``n_bootstrap < 1`` (or non-finite/bool), or ``paired=True`` with unequal
                group lengths or fewer than 2 finite pairs.
        """
        _require_draws(n_bootstrap, "confirmatory_compare", "n_bootstrap")
        if not isinstance(hypothesis, str) or not hypothesis.strip():
            raise ValueError(
                "confirmatory_compare() requires a non-empty hypothesis string. "
                "Example: hypothesis='rate in condition A > rate in condition B'"
            )
        # `alpha=2.0` used to return `confirmed_parametric=True` for q = 0.1188 -- a
        # confirmation at an impossible significance level, from a confirmatory API.
        # `clopper_pearson` validates the identical parameter.
        if not (0.0 < float(alpha) < 1.0):
            raise ValueError(
                f"confirmatory_compare: alpha must be in (0, 1), got {alpha}."
            )
        result = StatisticalAnalysis.exploratory_compare(
            group1, group2, paired=paired, n_bootstrap=n_bootstrap, rng=rng
        )
        param_p = result["parametric"]["pval"]
        nonparam_p = result["non_parametric"]["pval"]
        # BH-correct across the two dual-test p-values (minimal within-comparison family).
        # An undefined p enters the family as 1.0, the value it used to be reported as, so a
        # defined partner's q is unchanged; its own q is NaN.
        p_pair = np.array([param_p, nonparam_p], dtype=float)
        q_vals = StatisticalAnalysis.fdr_correct(np.where(np.isnan(p_pair), 1.0, p_pair))
        q_vals[np.isnan(p_pair)] = np.nan
        result.update(
            {
                "hypothesis": hypothesis.strip(),
                "alpha": float(alpha),
                "q_parametric": float(q_vals[0]),
                "q_nonparametric": float(q_vals[1]),
                "confirmed_parametric": float(q_vals[0]) < alpha,
                "confirmed_nonparametric": float(q_vals[1]) < alpha,
                "api": "confirmatory",
                # The correction that produced q_*; the raw pval keys stay uncorrected.
                "correction": "bh",
            }
        )
        return result

    @staticmethod
    def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> Tuple[float, float]:
        """Exact (Clopper-Pearson) binomial confidence interval via Beta quantiles.

        Forwards to the module-level `clopper_pearson`, which holds the implementation.

        Raises:
            ValueError: If ``n < 1``, ``k < 0`` or ``k > n``, or ``alpha`` is not in
                ``(0, 1)``.

        References:
            Clopper, C. J., & Pearson, E. S. (1934). The use of confidence or
            fiducial limits illustrated in the case of the binomial. Biometrika.
            doi:10.1093/biomet/26.4.404 -- the exact binomial interval, computed
            from Beta quantiles.
        """
        return clopper_pearson(k, n, alpha=alpha)

    @staticmethod
    def mann_whitney_p_floor(n1: int, n2: int, alternative: str = "two-sided") -> float:
        """Attainable minimal non-zero p-value floor for Mann-Whitney U test without ties.

        Forwards to the module-level `mann_whitney_p_floor`, which holds the implementation.

        Raises:
            ValueError: If ``n1 < 1``, ``n2 < 1``, or ``alternative`` is not
                ``"two-sided"``, ``"greater"``, or ``"less"``.
        """
        return mann_whitney_p_floor(n1, n2, alternative=alternative)

    @staticmethod
    def exact_sign_flip(
        diffs: Union[Sequence[float], np.ndarray],
        alternative: str = "two-sided",
        n_mc: int = 10000,
        rng: RNGLike = DEFAULT_SEED,
    ) -> Tuple[float, float, float]:
        """Exact paired sign-flip permutation test for paired sample differences.

        Forwards to the module-level `exact_sign_flip`, which holds the implementation.

        Raises:
            TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``
                when ``N > 20``.
            ValueError: If ``diffs`` is empty, contains non-finite values, or ``alternative``
                is invalid.
        """
        return exact_sign_flip(diffs, alternative=alternative, n_mc=n_mc, rng=rng)
