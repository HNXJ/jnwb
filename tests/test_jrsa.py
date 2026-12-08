"""The `jrsa` public surface: result-field shapes, and the documented correction set.

Two defects on the public surface, both measured against the tree before repair.

First: `docs/quickstart.md` prints ``float(jrsa_res.p)``. That raised `TypeError: only
0-dimensional arrays can be converted to Python scalars`, because `p` and `q` came back
as shape ``(1,)`` while their siblings `value`, `statistic` and `effect` were 0-d. The
asymmetry, not the page, was the defect: `_p_from_null` wrapped its single scalar in
`np.atleast_1d`. Patching the page would have left the next reader to write the same line.
`float()` on a one-element array raises under NumPy>=2, the declared floor, so the documented
line was unrunnable on every supported NumPy.

Second: the `correction` docstring listed ``cluster`` and ``maxT``. Neither exists; both
raise. Public documentation that causes wrong use.

The shape assertions here compare `p` against `value` rather than against a literal
``()``, so they hold for the multi-lag case too, where a vector-valued `p` is real. The
correction assertions derive the documented set by parsing the docstring and the accepted
set from the implementation, in both directions; neither side is written out here. A
literal list on both sides is a fixed point that agrees with itself whatever the code says.
"""

import contextlib
import inspect
import io
import re
import warnings
from pathlib import Path

import numpy as np
import pytest

import jnwb
from jnwb.jrsa import _CORRECTION_METHOD_MAP


# ---------------------------------------------------------------------------
# The scalar result carries scalar fields
# ---------------------------------------------------------------------------

SCALAR_SIBLINGS = ("value", "statistic", "effect")


@pytest.fixture(scope="module")
def quickstart_inputs():
    """The exact tensors `docs/quickstart.md` builds for its jRSA block."""
    rng = np.random.default_rng(0)
    X = rng.normal(size=(6, 16, 50))
    Y = X + 0.3 * rng.normal(size=(6, 16, 50))
    return X, Y


def test_the_documented_quickstart_line_runs(quickstart_inputs):
    """The literal line from `docs/quickstart.md`, executed rather than read.

    This is the discriminator for the scalar-field defect. Before the repair it raised `TypeError`.
    """
    X, Y = quickstart_inputs
    page = (Path(__file__).resolve().parents[1] / "docs" / "quickstart.md").read_text(encoding="utf-8")
    lines = page.splitlines()
    calls = [i for i, ln in enumerate(lines) if ln.startswith("jrsa_res = jnwb.jrsa(")]
    assert len(calls) == 1, calls
    # The page's own print line, which follows the call, rather than a copy of it here.
    printed = lines[calls[0] + 1]
    assert printed.startswith("print(") and "jrsa_res" in printed, printed
    ns = {"jnwb": jnwb, "X": X, "Y": Y}
    out = io.StringIO()
    with warnings.catch_warnings(), contextlib.redirect_stdout(out):
        warnings.simplefilter("error")
        exec(lines[calls[0]], ns)
        exec(printed, ns)
    jrsa_res = ns["jrsa_res"]
    assert out.getvalue().startswith("jRSA alignment: "), out.getvalue()
    assert 0.0 < float(jrsa_res.p) <= 1.0


@pytest.mark.parametrize("correction", ["none", "fdr_bh", "bonferroni"])
def test_p_and_q_have_the_same_shape_as_value(quickstart_inputs, correction):
    """`p` and `q` are shaped like their siblings, whatever that shape is.

    Derived, not asserted against ``()``: the same statement holds for the multi-lag
    case below, where the shape is ``(n_lags,)``.
    """
    X, Y = quickstart_inputs
    res = jnwb.jrsa(
        X, Y, metric="rsa", stats=True, permutations=100, null="iid", rng=0,
        correction=correction,
    )
    expected = np.shape(res.value)
    for sibling in SCALAR_SIBLINGS:
        assert np.shape(getattr(res, sibling)) == expected, (
            f"{sibling} is shaped {np.shape(getattr(res, sibling))}, value is {expected}"
        )
    assert np.shape(res.p) == expected, (
        f"p is shaped {np.shape(res.p)} against value {expected}"
    )
    if res.q is not None:
        assert np.shape(res.q) == expected, (
            f"q is shaped {np.shape(res.q)} against value {expected}"
        )


def test_float_of_p_does_not_raise(quickstart_inputs):
    """`float()` on a one-element array raises under NumPy>=2, the declared floor."""
    X, Y = quickstart_inputs
    res = jnwb.jrsa(X, Y, metric="rsa", stats=True, permutations=100, null="iid", rng=0)
    assert isinstance(float(res.p), float)
    assert isinstance(float(res.q), float)


def test_the_parametric_path_already_agreed(quickstart_inputs):
    """With `permutations=0` the metric's own p was always 0-d.

    Pins the half of the surface that was never broken, so a repair that made everything
    shape ``(1,)`` instead would fail here rather than pass.
    """
    X, Y = quickstart_inputs
    res = jnwb.jrsa(X, Y, metric="rsa", stats=True, permutations=0, rng=0)
    assert np.shape(res.p) == np.shape(res.value) == ()


def test_multiple_lags_still_give_a_vector_p():
    """A vector-valued `p` is real where it is real, and matches `value` there.

    Before the repair this was ``(n_lags, 1)`` against a ``(n_lags,)`` `value` -- the same
    stray axis, one dimension up.
    """
    rng = np.random.default_rng(3)
    a = rng.normal(size=(40, 6))
    b = a + 0.4 * rng.normal(size=(40, 6))
    lags = [0, 1, 2]
    res = jnwb.jrsa(a, b, metric="pearson", stats=True, permutations=50, rng=0, lag=lags)
    assert np.shape(res.value) == (len(lags),)
    assert np.shape(res.p) == np.shape(res.value)
    assert np.asarray(res.p).ndim == 1


# ---------------------------------------------------------------------------
# A single-lag result's fields are plain 0-d arrays: `[0]` raises
# ---------------------------------------------------------------------------

SCALAR_FIELDS = ("value", "statistic", "effect", "p", "q")


@pytest.fixture(scope="module")
def scalar_result(quickstart_inputs):
    X, Y = quickstart_inputs
    return jnwb.jrsa(X, Y, metric="rsa", stats=True, permutations=100, null="iid", rng=0)


@pytest.mark.parametrize("name", SCALAR_FIELDS)
def test_a_scalar_field_is_a_plain_0d_array(scalar_result, name):
    v = getattr(scalar_result, name)
    assert type(v) is np.ndarray
    assert v.shape == ()
    assert v.dtype == np.float64
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert v[()] == float(v)


@pytest.mark.parametrize("name", SCALAR_FIELDS)
def test_indexing_a_scalar_field_raises(scalar_result, name):
    """`[0]` on the former shape-(1,) `p` and `q` answered with a warning for one release."""
    v = getattr(scalar_result, name)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(IndexError):
            v[0]


def test_a_multi_lag_p_is_a_plain_vector():
    rng = np.random.default_rng(3)
    a = rng.normal(size=(40, 6))
    b = a + 0.4 * rng.normal(size=(40, 6))
    res = jnwb.jrsa(a, b, metric="pearson", stats=True, permutations=50, rng=0, lag=[0, 1, 2])
    for v in (res.p, res.q):
        assert type(v) is np.ndarray
        assert v.shape == (3,)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert v[0] == v.tolist()[0]


def test_a_nonfinite_input_still_reports_a_scalar_nan():
    """The early-return branch of `_p_from_null` carried the same `atleast_1d`."""
    from jnwb.jrsa import _p_from_null

    p = _p_from_null(np.float64(np.nan), np.arange(10.0), "two-sided")
    assert np.shape(p) == ()
    assert np.isnan(float(p))


# ---------------------------------------------------------------------------
# The documented correction set is the accepted correction set
# ---------------------------------------------------------------------------

def _documented_corrections():
    """Parse the accepted values out of `jrsa`'s own `correction` docstring.

    Independent of the implementation: this reads prose, and the tests below compare it
    against the live map and against behaviour.
    """
    doc = jnwb.jrsa.__doc__
    assert doc, "jrsa has no docstring to check"
    match = re.search(
        r"Multiple-comparison correction:\s*(.+?)\.", doc, re.DOTALL
    )
    assert match, "the `correction` docstring no longer states its accepted values"
    listed = [tok.strip() for tok in match.group(1).split("|")]
    listed = [tok for tok in (t.replace("\n", " ").strip() for t in listed) if tok]
    assert listed, "parsed an empty correction list out of the docstring"
    return listed


def test_the_docstring_parser_finds_a_plausible_list():
    """Guard the parser itself: a regex that matches nothing would vacate both tests.

    Without this, a docstring edit that broke the pattern would turn the two tests below
    into assertions over an empty set, which pass for the wrong reason.
    """
    listed = _documented_corrections()
    assert len(listed) >= 2, listed
    # Deliberately case-insensitive. A guard that rejected `maxT` on its capital letter
    # would fail on the withdrawn methods for a reason unrelated to whether they exist,
    # and would then read as a kill when it was only a spelling complaint.
    assert all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", tok) for tok in listed), listed
    assert len(set(listed)) == len(listed), f"duplicate entries: {listed}"


def _independent_q(p, method):
    """Adjusted p-values from the textbook formulas: scipy for the two FDR methods, the
    closed forms for the rest. Not the statsmodels call `jrsa` makes."""
    from scipy.stats import false_discovery_control

    p = np.asarray(p, dtype=float)
    m = p.size
    if method in ("fdr_bh", "fdr_by"):
        return false_discovery_control(p, method=method[len("fdr_"):])
    if method == "bonferroni":
        return np.minimum(1.0, m * p)
    if method in ("holm", "holm-sidak"):
        out = np.empty(m)
        running = 0.0
        for rank, idx in enumerate(np.argsort(p)):
            factor = m - rank
            adj = 1.0 - (1.0 - p[idx]) ** factor if method == "holm-sidak" else factor * p[idx]
            running = max(running, min(1.0, adj))
            out[idx] = running
        return out
    raise AssertionError(f"no independent formula for correction {method!r}")


@pytest.mark.parametrize("method", _documented_corrections())
def test_every_documented_correction_is_actually_accepted(method):
    """Discriminator for the correction set, run against behaviour rather than against the map.

    `cluster` and `maxT` were documented and raised `ValueError`. Parametrised over the
    parsed docstring, so a future addition to the prose is checked the moment it is made.
    The second half asks for a q on three p-values, since one p gives q = p for every
    method and proves nothing about which one ran.
    """
    rng = np.random.default_rng(0)
    X = rng.normal(size=(6, 8, 20))
    Y = X + 0.3 * rng.normal(size=(6, 8, 20))
    res = jnwb.jrsa(
        X, Y, metric="rsa", stats=True, permutations=10, null="iid", rng=0, correction=method
    )
    assert res.parameters["correction"] == method

    x = np.random.default_rng(1).normal(size=60)
    y = x + np.random.default_rng(2).normal(size=60)
    res = jnwb.jrsa(x, y, metric="pearson", lag=[0, 1, 2], null="iid", permutations=200,
                    rng=0, correction=method)
    p = np.asarray(res.p, dtype=float).ravel()
    assert p.size == 3, f"precondition: three lags give three p-values, got {p.size}"
    if method == "none":
        assert res.q is None
        return
    q = np.asarray(res.q, dtype=float).ravel()
    np.testing.assert_allclose(q, _independent_q(p, method), rtol=1e-12, atol=0)


def test_every_implemented_correction_is_documented():
    """The other direction: nothing the implementation accepts is left out of the prose.

    The half claiming `bonferroni`, `holm` and `none` were omitted is refuted --
    all three are present at the baseline and this test says so by construction.
    """
    documented = set(_documented_corrections())
    implemented = set(_CORRECTION_METHOD_MAP)
    assert implemented <= documented, (
        f"accepted but undocumented: {sorted(implemented - documented)}"
    )


def test_the_two_sets_are_equal():
    """Both directions at once, so neither can drift while the other holds."""
    assert set(_documented_corrections()) == set(_CORRECTION_METHOD_MAP)


@pytest.mark.parametrize("method", ["cluster", "maxT"])
def test_the_withdrawn_methods_raise_rather_than_falling_back(method):
    """They were never implemented. Removing them from the prose must not add them."""
    rng = np.random.default_rng(0)
    X = rng.normal(size=(6, 8, 20))
    Y = X + 0.3 * rng.normal(size=(6, 8, 20))
    with pytest.raises(ValueError, match="Unrecognized correction method"):
        jnwb.jrsa(
            X, Y, metric="rsa", stats=True, permutations=10, null="iid", rng=0,
            correction=method,
        )
    assert method not in _documented_corrections()


# ---------------------------------------------------------------------------
# align_mode -- removed in 0.2.13, as the 0.2.11 deprecation announced
# ---------------------------------------------------------------------------

def test_align_mode_is_gone_and_passing_it_raises():
    assert "align_mode" not in inspect.signature(jnwb.jrsa).parameters
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=30), rng.normal(size=30)
    with pytest.raises(TypeError, match="align_mode"):
        jnwb.jrsa(a, b, metric="pearson", stats=False, align_mode="sample")


# ---------------------------------------------------------------------------
# A NaN p-value is not a test: it stays out of the correction family
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("p", [[0.04, np.nan], [0.04, np.nan, 0.01], [np.nan, np.nan]])
@pytest.mark.parametrize("method", [m for m in _CORRECTION_METHOD_MAP if m != "none"])
def test_a_nan_p_value_leaves_the_family_and_gets_a_nan_q(p, method):
    """The finite p-values are corrected as if the NaN were absent: it adds nothing to the
    family size and receives NaN. Before the repair, fdr_bh made every q NaN, and holm and
    bonferroni counted the NaN toward m."""
    from jnwb.jrsa import _multiple_correction

    p = np.asarray(p, dtype=float)
    finite = np.isfinite(p)
    assert (~finite).any(), "precondition: the case has a NaN p-value"
    q = np.asarray(_multiple_correction(p, method, 0.05), dtype=float)
    assert q.shape == p.shape
    assert np.isnan(q[~finite]).all(), q
    if finite.any():
        np.testing.assert_allclose(q[finite], _independent_q(p[finite], method), rtol=1e-12, atol=0)


@pytest.mark.parametrize("method", [m for m in _CORRECTION_METHOD_MAP if m != "none"])
def test_a_lag_with_an_all_zero_overlap_does_not_make_the_other_qs_nan(method):
    """Lag 2 pairs x[2:], all zeros, with y: its correlation is undefined, so its p is NaN.
    Lags 0 and 1 have a finite p and must get the q of a family of two.

    The parametric p is used (permutations=0) so the finite p-values are not floored at
    1/(n+1). Both lie below 1/3, where a family of three changes Bonferroni and Holm q.
    """
    rng = np.random.default_rng(1)
    x = rng.normal(size=60)
    x[2:] = 0.0
    y = x + 0.3 * rng.normal(size=60)
    res = jnwb.jrsa(x, y, metric="pearson", lag=[0, 1, 2], permutations=0, correction=method)
    p = np.asarray(res.p, dtype=float).ravel()
    q = np.asarray(res.q, dtype=float).ravel()
    assert p.size == 3 and np.isnan(p[2]) and np.isfinite(p[:2]).all(), p
    assert (p[:2] < 1 / 3).all(), f"precondition: the family size must change q, got {p[:2]}"
    assert np.isnan(q[2]), q
    np.testing.assert_allclose(q[:2], _independent_q(p[:2], method), rtol=1e-12, atol=0)


class TestJrsaDtwAlignContract:
    def test_dtw_align_fails_loudly(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(3, 40))
        y = rng.normal(size=(3, 40))
        with pytest.raises((ImportError, NotImplementedError), match="dtw"):
            jnwb.jrsa(x, y, metric="pearson", align="dtw", stats=False)


class TestJrsaAlignDeprecation:
    def test_align_none_and_default_emit_no_deprecation_warning(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(3, 40))
        y = rng.normal(size=(3, 40))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            r1 = jnwb.jrsa(x, y, metric="pearson", stats=False)
            r2 = jnwb.jrsa(x, y, metric="pearson", align="none", stats=False)
        assert np.isfinite(float(r1.value)) and np.isfinite(float(r2.value))

    @pytest.mark.parametrize("mode", ["auto", "downsample", "linear"])
    def test_align_non_none_emits_deprecation_warning(self, mode):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(3, 40))
        y = rng.normal(size=(3, 40))
        with pytest.warns(DeprecationWarning, match="alignment modes are deprecated"):
            jnwb.jrsa(x, y, metric="pearson", align=mode, stats=False)

    def test_align_non_none_with_mismatched_shapes_warns_then_raises(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(3, 40))
        y = rng.normal(size=(3, 30))
        with pytest.warns(DeprecationWarning, match="alignment modes are deprecated"):
            with pytest.raises(ValueError, match="same shape"):
                jnwb.jrsa(x, y, metric="pearson", align="downsample", stats=False)

    def test_resample_axis_is_removed(self):
        import importlib
        stages = importlib.import_module("jnwb.jrsa._stages")
        assert not hasattr(stages, "_resample_axis")


class TestJrsaPhaseSlope:
    def test_phase_slope_empty_bands_raises(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=256)
        y = rng.normal(size=256)
        with pytest.raises(ValueError, match="bands must not be empty"):
            jnwb.jrsa(x, y, metric="phase_slope", fs=1000.0, bands={}, stats=False)

    def test_phase_slope_multi_band_dict_raises(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=256)
        y = rng.normal(size=256)
        with pytest.raises(ValueError, match="accepts at most one band"):
            jnwb.jrsa(
                x, y, metric="phase_slope", fs=1000.0,
                bands={"beta": (14, 30), "gamma": (30, 80)}, stats=False,
            )

    def test_phase_slope_single_band_runs_without_future_warning(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=2048)
        y = rng.normal(size=2048)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            res = jnwb.jrsa(
                x, y, metric="phase_slope", fs=1000.0, bands=(14, 30), nperseg=256, stats=False
            )
        assert np.isfinite(float(res.value))


@pytest.mark.parametrize("metric", ["rsa", "distance_correlation"])
@pytest.mark.parametrize("null", ["iid", "circular_shift", "block"])
def test_jrsa_precomputed_perm_runner_rng_and_n_jobs_parity(metric, null):
    rng = np.random.default_rng(71)
    x = rng.standard_normal((24, 12))
    y = 0.4 * x + rng.standard_normal((24, 12))
    kw = {"block_len": 4} if null == "block" else {}

    r1_rng = np.random.default_rng(909)
    r1 = jnwb.jrsa(x, y, metric=metric, permutations=30, null=null, n_jobs=1, rng=r1_rng, **kw)
    r2_rng = np.random.default_rng(909)
    r2 = jnwb.jrsa(x, y, metric=metric, permutations=30, null=null, n_jobs=2, rng=r2_rng, **kw)

    assert r1_rng.bit_generator.state == r2_rng.bit_generator.state
    np.testing.assert_allclose(r1.statistic, r2.statistic, rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(r1.p, r2.p, rtol=1e-12, atol=0.0)


def test_jrsa_comment_cites_the_rsa_line_that_holds_the_sentence():
    import pathlib
    import re

    jrsa_pkg = pathlib.Path(jnwb.__file__).resolve().parent
    jrsa_init_lines = (jrsa_pkg / "jrsa" / "__init__.py").read_text(encoding="utf-8").splitlines()
    rsa_lines = (jrsa_pkg / "rsa.py").read_text(encoding="utf-8").splitlines()
    cites = []
    for i, line in enumerate(jrsa_init_lines):
        match = re.search(r"rsa\.py:(\d+)", line)
        if match and "valid test of RDM" in " ".join(jrsa_init_lines[i:i + 3]):
            cites.append(int(match.group(1)))
    assert cites, "no rsa.py pointer sits beside the RDM sentence; the check examined nothing"
    for n in cites:
        assert "valid test of RDM relatedness" in rsa_lines[n - 1], f"rsa.py:{n} does not hold the sentence"


def test_jrsa_metrics_validation_and_hsic_cache():
    from jnwb.jrsa._inference import _permutation_test
    from jnwb.jrsa._metrics import _hsic, _pearson, _spearman

    rng = np.random.default_rng(7)
    a = rng.normal(size=30)
    b = 0.5 * a + rng.normal(scale=0.3, size=30)
    r_p, _, _, p_p, df_p = _pearson(a, b)
    r_s, _, _, p_s, df_s = _spearman(a, b)
    assert np.isfinite(r_p) and np.isfinite(p_p) and df_p == 28.0
    assert np.isfinite(r_s) and np.isfinite(p_s) and df_s == 28.0

    X = rng.normal(size=(20, 4))
    Y = rng.normal(size=(20, 4))
    with pytest.raises(ValueError, match="sigma"):
        _hsic(X, Y, sigma=0.0)
    with pytest.raises(ValueError, match="sigma"):
        _hsic(X, Y, sigma=-1.0)
    with pytest.raises(ValueError, match="sigma"):
        _hsic(X, Y, sigma=np.nan)
    with pytest.raises(ValueError, match="at least 2"):
        _hsic(X[:1], Y[:1], sigma=1.0)

    v1 = _hsic(X, Y, sigma=1.0)[0]
    v2 = _hsic(X, Y, sigma=2.0)[0]
    v1_again = _hsic(X, Y, sigma=1.0)[0]
    assert v1 == v1_again and v1 != v2

    null = _permutation_test(X, Y, _hsic, n_perm=10, rng=np.random.default_rng(1), axis=0, sigma=1.0)
    assert null.shape == (10,) and np.all(np.isfinite(null))
