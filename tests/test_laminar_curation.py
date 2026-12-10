"""Tests for jnwb.laminar_curation: bad contacts, interpolation, CSD sink, fusion, labelling."""
from __future__ import annotations

import dataclasses
import warnings

import numpy as np
import pandas as pd
import pytest
from scipy import signal
from scipy.ndimage import gaussian_filter1d

import jnwb
from jnwb.laminar import vflip2_from_lfp
from jnwb.testing import synth_vflip2_crossover

FS = 500.0
PITCH = 25.0
MARK = {"na": ".", "deep": "d", "input": "i", "superficial": "s", "WM": "W", "outside_cortex": "O"}


def _band(rng, shape, lo, hi):
    sos = signal.butter(4, [lo, hi], btype="band", fs=FS, output="sos")
    z = rng.standard_normal(shape[:-1] + (shape[-1] + 200,))
    z = gaussian_filter1d(z, 1.5, axis=0)
    z = signal.sosfiltfilt(sos, z, axis=-1)[..., 100:-100]
    return z / z.std()


def synth(n=48, n_ep=40, n_s=1000, cross=24.0, sup_up=True, seed=0):
    """Spatially smooth alpha-beta and gamma sources whose weights swap at ``cross``."""
    rng = np.random.default_rng(seed)
    sup = 1 / (1 + np.exp(-(np.arange(n) - cross) / 3.0))
    sup = sup if sup_up else 1 - sup
    shape = (n, n_ep, n_s)
    x = ((0.15 + 0.85 * (1 - sup))[:, None, None] * _band(rng, shape, 10, 19)
         + (0.15 + 0.85 * sup)[:, None, None] * 0.6 * _band(rng, shape, 75, 150))
    return x + 0.05 * gaussian_filter1d(rng.standard_normal(shape), 1.0, axis=0)


def blocked(n=32, n_ep=8, amp=2.0, seed=0):
    """``synth`` plus one independent 2-6 Hz source per half of the shaft: two correlation blocks."""
    x = synth(n=n, n_ep=n_ep, seed=seed)
    sos = signal.butter(4, [2, 6], btype="band", fs=FS, output="sos")
    s = signal.sosfiltfilt(sos, np.random.default_rng(seed + 100).standard_normal((2, n_ep, x.shape[-1])),
                           axis=-1)
    x[: n // 2] += amp * s[0] / s.std()
    x[n // 2:] += amp * s[1] / s.std()
    return x


def word(result):
    return "".join(MARK[s] for s in result.labels)


@pytest.fixture(scope="module")
def clean():
    x = synth()
    return x, jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)


class TestDetectBadChannels:
    def test_a_decorrelated_contact_is_flagged(self):
        x = synth()
        x[20] = np.random.default_rng(9).standard_normal(x[20].shape) * x.std()
        out = jnwb.detect_bad_channels(x, FS)
        assert out["bad_mask"][20]
        assert not out["bad_mask"][10:20].any() and not out["bad_mask"][21:40].any()

    def test_an_outlying_power_contact_is_flagged(self):
        x = synth()
        x[30] *= 1e3
        assert jnwb.detect_bad_channels(x, FS)["bad_mask"][30]

    def test_shapes_and_two_dimensional_input(self):
        out = jnwb.detect_bad_channels(synth(n=24, n_ep=1, n_s=4000)[:, 0], FS)
        assert out["bad_mask"].shape == out["neighbor_correlation"].shape == out["log_power"].shape == (24,)

    def test_scale_leaves_the_flags_unchanged_and_shifts_log_power(self):
        x = synth(n=24)
        a, b = jnwb.detect_bad_channels(x, FS), jnwb.detect_bad_channels(10.0 * x, FS)
        assert np.array_equal(a["bad_mask"], b["bad_mask"])
        assert np.allclose(b["log_power"] - a["log_power"], 2.0)

    def test_refuses_nonfinite_and_bad_band_and_short_shaft(self):
        x = synth(n=24)
        bad = x.copy()
        bad[0, 0, 0] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            jnwb.detect_bad_channels(bad, FS)
        with pytest.raises(ValueError, match="power_band_hz"):
            jnwb.detect_bad_channels(x, FS, power_band_hz=(1.0, 300.0))
        with pytest.raises(ValueError, match="at least 3"):
            jnwb.detect_bad_channels(x[:2], FS)

    def test_the_input_and_the_global_random_state_are_untouched(self):
        x = synth(n=24)
        before, state = x.copy(), np.random.get_state()[1].copy()
        jnwb.detect_bad_channels(x, FS)
        assert np.array_equal(x, before)
        assert np.array_equal(np.random.get_state()[1], state)


class TestInterpolateChannelRuns:
    def test_a_short_run_is_linear_between_its_neighbors(self):
        data = np.arange(10.0)[:, None] * np.ones((1, 3))
        data[4:6] = 99.0
        bad = np.zeros(10, bool)
        bad[4:6] = True
        out = jnwb.interpolate_channel_runs(data, bad)
        assert np.allclose(out["data"], np.arange(10.0)[:, None])
        assert out["interpolated_mask"].sum() == 2 and not out["unresolved_mask"].any()

    def test_a_run_of_exactly_max_run_is_interpolated(self):
        bad = np.zeros(10, bool)
        bad[3:6] = True
        out = jnwb.interpolate_channel_runs(np.arange(10.0), bad, max_run=3)
        assert out["interpolated_mask"][3:6].all() and np.allclose(out["data"], np.arange(10.0))

    def test_long_edge_and_blocked_runs_stay_unresolved(self):
        data = np.arange(12.0)
        bad = np.zeros(12, bool)
        bad[[0, 3, 4, 5, 6, 9]] = True
        blocked = np.zeros(12, bool)
        blocked[10] = True
        out = jnwb.interpolate_channel_runs(data, bad, max_run=3, blocked_mask=blocked)
        assert out["unresolved_mask"][[0, 3, 4, 5, 6, 9]].all()      # edge, run of 4, blocked neighbor
        assert not out["interpolated_mask"].any()

    def test_the_input_is_copied_and_masks_are_checked(self):
        data = np.arange(8.0)
        bad = np.zeros(8, bool)
        bad[3] = True
        out = jnwb.interpolate_channel_runs(data, bad)
        assert data[3] == 3.0 and out["data"] is not data
        with pytest.raises(ValueError, match="shape"):
            jnwb.interpolate_channel_runs(data, bad[:5])


def _sink_erp(n=32, pitch=PITCH, at=20, sigma_um=75.0, t_peak=60.0):
    t = np.arange(-100.0, 300.0, 2.0)
    c = np.arange(n)
    spatial = -np.exp(-0.5 * ((c - at) * pitch / sigma_um) ** 2)
    temporal = np.exp(-0.5 * ((t - t_peak) / 15.0) ** 2)
    rng = np.random.default_rng(0)
    return spatial[:, None] * temporal[None, :] + 1e-4 * rng.normal(size=(n, t.size)), t


class TestUndefinedScales:
    def test_a_dead_contact_is_flagged_without_a_warning(self):
        x = np.random.default_rng(0).normal(size=(16, 4000))
        x[2] = 0.0
        assert not x[2].any(), "fixture must hold a dead contact"
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            out = jnwb.detect_bad_channels(x, FS)
        assert np.flatnonzero(out["bad_mask"]).tolist() == [2]
        assert out["log_power"][2] == -np.inf
        assert np.isfinite(np.delete(out["log_power"], 2)).all()

    @pytest.mark.parametrize("n", [4, 6, 8, 16])
    def test_a_dead_contact_flags_only_itself_on_a_short_probe(self, n):
        rng = np.random.default_rng(1)
        x = 2.0 * rng.normal(size=4000)[None, :] + rng.normal(size=(n, 4000))
        x[2] = 0.0
        assert np.corrcoef(x[[0, 1]])[0, 1] > 0.5, "fixture must correlate its live contacts"
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            out = jnwb.detect_bad_channels(x, FS, max_iterations=1)
        assert np.flatnonzero(out["bad_mask"]).tolist() == [2]

    def test_a_flat_baseline_leaves_the_sink_undefined(self):
        erp, t = _sink_erp()
        found = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)["strongest_contact"]
        assert abs(found - 20) <= 1, "fixture must hold a sink the baseline can scale"
        erp[:, t < 0] = 0.0
        out = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)
        assert all(np.isnan(v) for k, v in out.items() if k in ("strongest_contact", "strongest_z", "strongest_position_um", "earliest_contact", "earliest_onset_ms", "earliest_position_um", "strongest_csd_magnitude", "peak_csd_contact", "peak_csd_magnitude", "peak_csd_position_um")), out

    def test_the_robust_z_fallbacks(self):
        from jnwb.laminar_curation import _robust_z_std_fallback as z
        assert np.isnan(z(np.full(8, np.nan))).all()
        np.testing.assert_array_equal(z(np.full(5, 3.0)), np.zeros(5))
        v = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 10.0])
        assert z(v)[-1] == pytest.approx(10.0 / np.std(v), rel=1e-12)


class TestEvokedCsdSink:
    def test_locates_a_planted_sink(self):
        erp, t = _sink_erp()
        out = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)
        assert abs(out["strongest_contact"] - 20) <= 1
        assert abs(out["earliest_contact"] - 20) <= 2
        assert 10.0 <= out["earliest_onset_ms"] < 60.0
        assert out["strongest_position_um"] == out["strongest_contact"] * PITCH

    def test_a_source_is_not_a_sink(self):
        erp, t = _sink_erp()
        out = jnwb.evoked_csd_sink(-erp, t, pitch_um=PITCH)
        assert not out["strongest_contact"] == 20 and not abs(out["strongest_contact"] - 20) <= 1

    def test_scale_does_not_move_the_sink_and_pitch_scales_the_position(self):
        erp, t = _sink_erp()
        a = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)
        b = jnwb.evoked_csd_sink(7.0 * erp, t, pitch_um=PITCH)
        c = jnwb.evoked_csd_sink(erp, t, pitch_um=2 * PITCH)
        assert a["strongest_contact"] == b["strongest_contact"]
        assert c["strongest_position_um"] == c["strongest_contact"] * 2 * PITCH

    def test_a_sink_at_exactly_min_sink_z_is_reported(self):
        erp, t = _sink_erp()
        z = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)["strongest_z"]
        assert jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, min_sink_z=z)["strongest_contact"] == 20

    def test_a_dip_shorter_than_the_onset_duration_is_no_onset(self):
        erp, t = _sink_erp()
        onset = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)["earliest_onset_ms"]
        erp[8, t == onset] -= 50.0      # one 2 ms sample at the sink's onset, far deeper than it
        out = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, onset_min_duration_ms=5.0)
        assert abs(out["earliest_contact"] - 20) <= 2
        brief = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, onset_min_duration_ms=2.0)
        assert abs(brief["earliest_contact"] - 8) <= 1 and brief["earliest_onset_ms"] == onset

    def test_the_csd_is_the_public_voltage_curvature(self, monkeypatch):
        import jnwb.laminar_curation as lc
        calls = []

        def spy(*args, **kwargs):
            calls.append(1)
            return jnwb.voltage_curvature_1d(*args, **kwargs)

        erp, t = _sink_erp()
        before = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH)
        monkeypatch.setattr(lc, "voltage_curvature_1d", spy)
        assert jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH) == before and calls

    def test_too_few_usable_contacts_gives_nan(self):
        erp, t = _sink_erp()
        mask = np.zeros(erp.shape[0], bool)
        mask[:5] = True
        out = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, usable_mask=mask)
        assert out, "the result holds no values, so the check below passes on nothing"
        assert all(np.isnan(v) for k, v in out.items() if k in ("strongest_contact", "strongest_z", "strongest_position_um", "earliest_contact", "earliest_onset_ms", "earliest_position_um", "strongest_csd_magnitude", "peak_csd_contact", "peak_csd_magnitude", "peak_csd_position_um"))

    def test_exactly_min_contacts_usable_is_enough(self):
        erp, t = _sink_erp()
        mask = np.zeros(erp.shape[0], bool)
        mask[12:28] = True
        out = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, usable_mask=mask, min_contacts=16)
        assert abs(out["strongest_contact"] - 20) <= 1
        short = jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, usable_mask=mask, min_contacts=17)
        assert short, "the result holds no values, so the check below passes on nothing"
        assert all(np.isnan(v) for k, v in short.items() if k in ("strongest_contact", "strongest_z", "strongest_position_um", "earliest_contact", "earliest_onset_ms", "earliest_position_um", "strongest_csd_magnitude", "peak_csd_contact", "peak_csd_magnitude", "peak_csd_position_um"))

    def test_refuses_no_baseline_and_bad_pitch(self):
        erp, t = _sink_erp()
        with pytest.raises(ValueError, match="before 0"):
            jnwb.evoked_csd_sink(erp, np.abs(t) + 1.0, pitch_um=PITCH)
        with pytest.raises(ValueError, match="pitch_um"):
            jnwb.evoked_csd_sink(erp, t, pitch_um=0.0)


class TestFuseLaminarAnchors:
    WIN = np.array([600.0, 610.0, 590.0, 605.0])

    @pytest.mark.parametrize("kwargs, grade", [
        (dict(vflip_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.8), "A"),
        (dict(vflip_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.65), "B"),
        (dict(vflip_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.3), "C"),
        (dict(vflip_um=600.0, window_um=np.array([300.0, 900.0, 600.0, 100.0]),
              consistency_deep=0.9, consistency_superficial=0.9), "C"),
        (dict(motif_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.9), "D"),
        (dict(motif_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.5), "F"),
        (dict(), "F"),
    ])
    def test_grade_table(self, kwargs, grade):
        assert jnwb.fuse_laminar_anchors(**kwargs)["grade"] == grade

    def test_each_threshold_admits_its_boundary_value(self):
        # SD exactly stable_sd_um, exactly min_ok_windows windows, consistency exactly consistency_a
        out = jnwb.fuse_laminar_anchors(vflip_um=600.0, window_um=np.array([525.0, 675.0, np.nan, 600.0]),
                                        consistency_deep=0.75, consistency_superficial=0.9,
                                        stable_sd_um=float(np.nanstd([525.0, 675.0, 600.0])),
                                        min_ok_windows=3, consistency_a=0.75)
        assert out["n_windows_ok"] == 3 and out["stable"] and out["grade"] == "A"

    def test_xflip_and_csd_are_reported_and_never_move_the_anchor(self):
        base = dict(vflip_um=600.0, window_um=self.WIN, consistency_deep=0.9, consistency_superficial=0.9)
        a = jnwb.fuse_laminar_anchors(**base)
        b = jnwb.fuse_laminar_anchors(**base, xflip_um=1000.0, csd_um=100.0)
        assert a["anchor_um"] == b["anchor_um"] == 600.0 and a["grade"] == b["grade"]
        assert b["distance_um"]["xflip"] == 400.0 and b["distance_um"]["csd"] == 500.0
        assert b["distance_um"]["vflip"] == 0.0 and np.isnan(b["distance_um"]["vflip2"])
        assert np.isnan(a["distance_um"]["xflip"])

    def test_motif_anchor_is_the_fallback_and_too_few_windows_is_unstable(self):
        out = jnwb.fuse_laminar_anchors(motif_um=500.0, window_um=np.array([500.0, np.nan, np.nan, 500.0]),
                                        consistency_deep=1.0, consistency_superficial=1.0)
        assert out["anchor_source"] == "motif" and out["n_windows_ok"] == 2 and not out["stable"]

    @pytest.mark.parametrize("kwargs", [
        dict(window_um=WIN, consistency_deep=0.9, consistency_superficial=0.8),
        dict(window_um=WIN, consistency_deep=0.9, consistency_superficial=0.65),
        dict(window_um=WIN, consistency_deep=0.9, consistency_superficial=0.3),
        dict(window_um=np.array([300.0, 900.0, 600.0, 100.0]),
             consistency_deep=0.9, consistency_superficial=0.9),
    ], ids=["A", "B", "C", "C-unstable"])
    def test_vflip2_alone_anchors_where_vflip_would_with_the_same_grade(self, kwargs):
        by_vflip = jnwb.fuse_laminar_anchors(vflip_um=600.0, **kwargs)
        by_vflip2 = jnwb.fuse_laminar_anchors(vflip2_um=600.0, **kwargs)
        assert by_vflip["anchor_source"] == "vflip" and by_vflip2["anchor_source"] == "vflip2"
        for key in ("anchor_um", "grade", "stable", "window_sd_um", "n_windows_ok", "consistency"):
            np.testing.assert_equal(by_vflip2[key], by_vflip[key], err_msg=key)

    def test_a_vflip2_crossover_at_row_0_anchors_at_zero(self):
        """0.0 um is a valid anchor (crossover_channel 0), not a missing one."""
        out = jnwb.fuse_laminar_anchors(vflip_um=600.0, vflip2_um=0.0, window_um=self.WIN,
                                        consistency_deep=0.9, consistency_superficial=0.8)
        assert out["anchor_source"] == "vflip2" and out["anchor_um"] == 0.0
        assert out["distance_um"]["vflip"] == 600.0

    def test_both_given_vflip2_anchors_and_the_vflip_gap_is_reported(self):
        out = jnwb.fuse_laminar_anchors(vflip_um=610.0, vflip2_um=600.0, window_um=self.WIN,
                                        consistency_deep=0.9, consistency_superficial=0.8)
        assert out["anchor_source"] == "vflip2" and out["anchor_um"] == 600.0
        # Both landmarks present reads 'unresolved' and caps the grade at 'B'.
        assert out["agreement"] == "unresolved" and out["grade"] == "B"
        assert out["distance_um"]["vflip"] == 10.0 and out["distance_um"]["vflip2"] == 0.0

    @pytest.mark.parametrize("kwargs, source, anchor", [
        (dict(vflip_um=600.0, vflip2_um=np.nan), "vflip", 600.0),
        (dict(vflip_um=600.0, vflip2_um=None), "vflip", 600.0),
        (dict(vflip_um=np.nan, vflip2_um=np.nan, motif_um=500.0), "motif", 500.0),
        (dict(vflip_um=600.0, vflip2_um=np.inf), "vflip", 600.0),
    ], ids=["nan-falls-back-to-vflip", "none-falls-back-to-vflip", "vflip-missing-motif",
            "inf-falls-back-to-vflip"])
    def test_a_missing_vflip2_falls_back_along_the_chain(self, kwargs, source, anchor):
        out = jnwb.fuse_laminar_anchors(window_um=self.WIN, consistency_deep=0.9,
                                        consistency_superficial=0.9, **kwargs)
        assert out["anchor_source"] == source and out["anchor_um"] == anchor
        assert np.isnan(out["distance_um"]["vflip2"])

    @pytest.mark.parametrize("kwargs, expected", [
        (dict(vflip_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.8),
         dict(anchor_um=600.0, anchor_source="vflip", grade="A", stable=True,
              window_sd_um=7.39509972887452, n_windows_ok=4, consistency=0.8,
              xflip=np.nan, csd=np.nan)),
        (dict(vflip_um=600.0, window_um=WIN, consistency_deep=0.9, consistency_superficial=0.65,
              xflip_um=1000.0, csd_um=100.0),
         dict(anchor_um=600.0, anchor_source="vflip", grade="B", stable=True,
              window_sd_um=7.39509972887452, n_windows_ok=4, consistency=0.65,
              xflip=400.0, csd=500.0)),
        (dict(vflip_um=600.0, window_um=np.array([300.0, 900.0, 600.0, 100.0]),
              consistency_deep=0.9, consistency_superficial=0.9),
         dict(anchor_um=600.0, anchor_source="vflip", grade="C", stable=False,
              window_sd_um=303.10889132455355, n_windows_ok=4, consistency=0.9,
              xflip=np.nan, csd=np.nan)),
        (dict(motif_um=500.0, window_um=np.array([500.0, np.nan, np.nan, 500.0]),
              consistency_deep=1.0, consistency_superficial=1.0),
         dict(anchor_um=500.0, anchor_source="motif", grade="F", stable=False, window_sd_um=0.0,
              n_windows_ok=2, consistency=1.0, xflip=np.nan, csd=np.nan)),
        (dict(), dict(anchor_um=np.nan, anchor_source=None, grade="F", stable=False,
                      window_sd_um=np.nan, n_windows_ok=0, consistency=np.nan,
                      xflip=np.nan, csd=np.nan)),
    ], ids=["vflip-A", "vflip-B-xflip-csd", "vflip-C-unstable", "motif-F", "no-anchor"])
    def test_vflip2_none_leaves_every_output_equal_to_the_baseline(self, kwargs, expected):
        # Values pinned from the implementation at a570785d, which had no vflip2_um.
        for call in (kwargs, {**kwargs, "vflip2_um": None}):
            out = jnwb.fuse_laminar_anchors(**call)
            got = {k: out[k] for k in ("anchor_um", "anchor_source", "grade", "stable",
                                       "window_sd_um", "n_windows_ok", "consistency")}
            got["xflip"], got["csd"] = out["distance_um"]["xflip"], out["distance_um"]["csd"]
            np.testing.assert_equal(got, expected)


class TestCurateAndLabel:
    def test_recovers_the_crossover_and_orders_the_labels(self, clean):
        _, r = clean
        assert r.grade == "A" and r.anchor_source == "vflip" and r.superficial_at_high_index is True
        assert abs(r.anchor_um - 24 * PITCH) <= 4 * PITCH
        w = word(r).strip(".")
        assert w == "d" * w.count("d") + "i" * w.count("i") + "s" * w.count("s")
        assert w.count("d") > 5 and w.count("i") > 5 and w.count("s") > 5
        assert abs(w.count("i") * PITCH - 400.0) <= 2 * PITCH         # the 400 um granular zone

    def test_the_labels_mirror_when_the_shaft_is_reversed(self, clean):
        x, r = clean
        m = jnwb.curate_and_label(x[::-1].copy(), FS, pitch_um=PITCH, compute_xflip=False)
        assert m.superficial_at_high_index is False and m.grade == r.grade
        assert word(m)[::-1].strip(".") == word(r).strip(".")

    def test_widths_follow_the_pitch(self, clean):
        x, r = clean
        wide = jnwb.curate_and_label(x, FS, pitch_um=2 * PITCH, compute_xflip=False)
        assert wide.anchor_um == pytest.approx(2 * r.anchor_um, rel=1e-6)
        assert wide.labels.tolist().count("input") < r.labels.tolist().count("input")

    def test_a_dead_contact_is_interpolated_and_the_label_run_is_unbroken(self):
        x = synth()
        x[20] = np.random.default_rng(9).standard_normal(x[20].shape) * x.std()
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        assert r.bad_mask[20] and r.interpolated_mask[20] and not r.unusable_mask[20]
        assert r.labels[20] != "na"

    def test_noise_is_never_labelled(self):
        x = np.random.default_rng(3).standard_normal((32, 20, 1000))
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        assert r.grade == "F" and set(r.labels) == {"na"} and np.isnan(r.anchor_um)

    def test_a_silent_deep_end_is_white_matter(self):
        x = synth(n=64, cross=36.0)
        x[:8] *= 0.3
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        assert set(r.labels[2:8]) == {"WM"} and r.labels[20] == "deep"   # contacts 0-1 are end-of-shaft artifacts

    def test_a_silent_superficial_end_is_outside_cortex(self):
        x = synth(n=64, cross=28.0)
        x[-8:] *= 0.3
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        assert set(r.labels[-8:-2]) == {"outside_cortex"}                # the last two are end artifacts

    def test_the_csd_and_xflip_are_reported_only(self):
        x = blocked()
        erp, t = _sink_erp(n=x.shape[0], at=5)
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        full = jnwb.curate_and_label(x, FS, pitch_um=PITCH, erp=erp, erp_times_ms=t,
                                     xflip_n_surrogates=20, rng=1)
        assert full.xflip.accepted and np.isfinite(full.xflip_distance_um)
        assert full.anchor_um == r.anchor_um and np.array_equal(full.labels, r.labels)
        assert full.csd is not None and np.isfinite(full.csd_distance_um)

    def test_a_rejected_xflip_reports_no_distance_and_says_why(self, clean):
        x, _ = clean                                   # smooth correlations: no block structure
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_surrogates=20)
        assert r.xflip is not None and not r.xflip.accepted and r.xflip.rejection_reason
        assert np.isnan(r.xflip_distance_um) and r.to_dict()["xflip"]["accepted"] is False

    def test_the_motif_crossing_anchors_when_vflip_rejects(self, clean, monkeypatch):
        import dataclasses
        import jnwb.laminar_curation as lc
        orig = lc._vflip_on

        def rejected(*args):
            _, v = orig(*args)
            return float("nan"), dataclasses.replace(v, accepted=False, crossover_contact=None)

        monkeypatch.setattr(lc, "_vflip_on", rejected)
        x, _ = clean
        fwd = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        rev = jnwb.curate_and_label(x[::-1].copy(), FS, pitch_um=PITCH, compute_xflip=False)
        assert fwd.anchor_source == rev.anchor_source == "motif" and fwd.grade == rev.grade == "D"
        assert fwd.superficial_at_high_index is True and rev.superficial_at_high_index is False
        assert abs(fwd.anchor_um - 24 * PITCH) <= 4 * PITCH
        assert fwd.labels[5] == "deep" and fwd.labels[-5] == "superficial"

    def test_the_bands_reach_the_motif_profiles(self, clean):
        x, r = clean
        assert len(r.crossings_um) == 1 and r.consistency_deep == 1.0
        moved = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False, band_high_hz=(20.0, 40.0))
        assert moved.crossings_um == () and moved.consistency_deep < 0.75

    def test_a_band_above_150_hz_is_used_whole(self):
        import jnwb.laminar_curation as lc
        freqs = np.arange(0.0, 251.0)
        psd = np.ones((10, freqs.size))
        psd[:, freqs > 150] = np.arange(10.0)[:, None] + 1.0   # depth gradient only above 150 Hz
        _, hi = lc._band_profiles(psd, freqs, np.ones(10, bool), (10.0, 19.0), (160.0, 240.0))
        assert np.allclose(hi, np.arange(10.0) / 9.0)

    def test_the_call_is_recorded(self):
        x = blocked()
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_surrogates=20, rng=1)
        p = r.parameters
        assert "_" not in p and p["fs"] == FS and p["rng"] == 1 and p["nperseg"] == 512
        assert r.xflip.surrogate_seed_entropy is not None
        assert p["xflip_surrogate_seed_entropy"] == r.xflip.surrogate_seed_entropy
        assert jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False,
                                     rng=np.random.default_rng(0)).parameters["rng"] == "Generator"

    def test_a_low_sampling_rate_is_refused_naming_the_band(self):
        x = synth(n=24, n_ep=4)
        with pytest.raises(ValueError, match=r"band_high_hz=\(75\.0, 150\.0\).*power_band_hz=\(1\.0, 150\.0\)"):
            jnwb.curate_and_label(x, 250.0, pitch_um=PITCH, compute_xflip=False)
        with pytest.raises(ValueError, match=r"^power_band_hz"):
            jnwb.curate_and_label(x, 250.0, pitch_um=PITCH, compute_xflip=False,
                                  band_low_hz=(10.0, 19.0), band_high_hz=(75.0, 120.0))

    def test_the_named_thresholds_reach_their_consumers(self, clean):
        x, r = clean
        assert jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False, nperseg=256
                                     ).vflip.support_score != r.vflip.support_score
        few = jnwb.curate_and_label(x, FS, pitch_um=PITCH, min_contacts=x.shape[0] + 1)
        assert not few.vflip.accepted and few.xflip is None
        dead = x.copy()
        dead[20:24] = np.random.default_rng(9).standard_normal(dead[20:24].shape) * x.std()
        short = jnwb.curate_and_label(dead, FS, pitch_um=PITCH, compute_xflip=False)
        long = jnwb.curate_and_label(dead, FS, pitch_um=PITCH, compute_xflip=False, max_interpolate_run=4)
        assert short.bad_mask[20:24].all() and short.unusable_mask[20:24].all()
        assert long.interpolated_mask[20:24].all()

    def test_the_result_reads_like_a_dict_and_round_trips(self, clean):
        _, r = clean
        d = r.to_dict()
        assert r["grade"] == d["grade"] == "A" and "labels" in r and set(d["labels"]) <= set(jnwb.laminar_curation.LABELS)
        assert d["vflip"]["accepted"] is True and d["parameters"]["granular_thickness_um"] == 400.0

    def test_the_input_and_the_global_random_state_are_untouched(self):
        x = synth(n=24, n_ep=8)
        before, state = x.copy(), np.random.get_state()[1].copy()
        jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_surrogates=10)
        assert np.array_equal(x, before)
        assert np.array_equal(np.random.get_state()[1], state)

    def test_the_xflip_surrogates_follow_the_seed(self):
        x = blocked()
        a = jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_surrogates=20, rng=1)
        b = jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_surrogates=20, rng=1)
        c = jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_surrogates=20, rng=2)
        assert np.isfinite(a.xflip_distance_um) and a.xflip_distance_um == b.xflip_distance_um
        assert a.xflip.p_values == b.xflip.p_values
        assert a.xflip.surrogate_seed_entropy != c.xflip.surrogate_seed_entropy

    def test_refusals(self):
        x = synth(n=24, n_ep=4)
        with pytest.raises(ValueError, match="pitch_um"):
            jnwb.curate_and_label(x, FS, pitch_um=-1.0)
        with pytest.raises(ValueError, match="n_windows"):
            jnwb.curate_and_label(x, FS, pitch_um=PITCH, n_windows=9)
        with pytest.raises(ValueError, match="erp_times_ms"):
            jnwb.curate_and_label(x, FS, pitch_um=PITCH, erp=np.zeros((24, 10)))
        with pytest.raises(ValueError, match="dimensions"):
            jnwb.curate_and_label(x[0], FS, pitch_um=PITCH)


def _synth_in_bands(low, high, n=48, n_ep=40, n_s=1000, cross=24.0, seed=0):
    """``synth`` with the alpha-beta source in ``low`` Hz and the gamma source in ``high`` Hz."""
    rng = np.random.default_rng(seed)
    sup = 1 / (1 + np.exp(-(np.arange(n) - cross) / 3.0))
    shape = (n, n_ep, n_s)
    x = ((0.15 + 0.85 * (1 - sup))[:, None, None] * _band(rng, shape, *low)
         + (0.15 + 0.85 * sup)[:, None, None] * 0.6 * _band(rng, shape, *high))
    return x + 0.05 * gaussian_filter1d(rng.standard_normal(shape), 1.0, axis=0)


def _edge_shaft(n=100, block=6, seed=5):
    """``synth`` whose top ``block`` contacts share one independent 2-6 Hz source: a decorrelation
    jump between the shaft and its superficial end."""
    x = synth(n=n, n_ep=8, cross=n // 2 - 2.0)
    sos = signal.butter(4, [2, 6], btype="band", fs=FS, output="sos")
    s = signal.sosfiltfilt(sos, np.random.default_rng(seed).standard_normal((8, x.shape[-1])), axis=-1)
    x[-block:] += 3.0 * s / s.std()
    return x


class TestParametersReachTheirConsumers:
    def test_nperseg_reaches_the_power_criterion_welch(self):
        x = synth(n=24, n_ep=4)
        out = jnwb.detect_bad_channels(x, FS, nperseg=128)
        f, p = signal.welch(x, fs=FS, nperseg=128, axis=-1)
        sel = (f >= 1.0) & (f <= 150.0)
        expected = np.log10(p.mean(axis=1)[:, sel].mean(axis=1))
        assert np.allclose(out["log_power"], expected, rtol=1e-12)
        assert not np.allclose(out["log_power"], jnwb.detect_bad_channels(x, FS)["log_power"], rtol=1e-6)

    @pytest.mark.parametrize("high, refused", [(249.9, False), (250.0, True), (250.1, True)])
    def test_detect_bad_channels_refuses_a_band_ending_at_nyquist(self, high, refused):
        x = synth(n=24, n_ep=4)
        if refused:
            with pytest.raises(ValueError, match="power_band_hz must satisfy"):
                jnwb.detect_bad_channels(x, FS, power_band_hz=(1.0, high))
        else:
            assert jnwb.detect_bad_channels(x, FS, power_band_hz=(1.0, high))["bad_mask"].shape == (24,)

    @pytest.mark.parametrize("high, refused", [(124.9, False), (125.0, True), (125.1, True)])
    def test_a_motif_band_ending_at_nyquist_is_refused(self, high, refused):
        x = synth(n=24, n_ep=4)
        kw = dict(pitch_um=PITCH, compute_xflip=False, band_low_hz=(10.0, 19.0), power_band_hz=(1.0, 100.0))
        if refused:
            with pytest.raises(ValueError, match=rf"^band_high_hz=\(75\.0, {high}\) must end below fs/2"):
                jnwb.curate_and_label(x, 250.0, band_high_hz=(75.0, high), **kw)
        else:
            assert jnwb.curate_and_label(x, 250.0, band_high_hz=(75.0, high), **kw).labels.shape == (24,)

    @pytest.mark.parametrize("high, refused", [(124.9, False), (125.0, True), (125.1, True)])
    def test_a_low_motif_band_ending_at_nyquist_is_refused(self, high, refused):
        x = synth(n=24, n_ep=4)
        kw = dict(pitch_um=PITCH, compute_xflip=False, band_high_hz=(75.0, 120.0), power_band_hz=(1.0, 100.0))
        if refused:
            with pytest.raises(ValueError, match=rf"^band_low_hz=\(10\.0, {high}\) must end below fs/2"):
                jnwb.curate_and_label(x, 250.0, band_low_hz=(10.0, high), **kw)
        else:
            assert jnwb.curate_and_label(x, 250.0, band_low_hz=(10.0, high), **kw).labels.shape == (24,)

    @pytest.mark.parametrize("high, refused", [(124.9, False), (125.0, True), (125.1, True)])
    def test_a_power_band_ending_at_nyquist_is_refused(self, high, refused):
        x = synth(n=24, n_ep=4)
        kw = dict(pitch_um=PITCH, compute_xflip=False, band_high_hz=(75.0, 120.0), power_band_hz=(1.0, high))
        if refused:
            with pytest.raises(ValueError, match=rf"^power_band_hz=\(1\.0, {high}\) must end below fs/2"):
                jnwb.curate_and_label(x, 250.0, **kw)
        else:
            assert jnwb.curate_and_label(x, 250.0, **kw).labels.shape == (24,)

    def test_min_contacts_reaches_the_csd(self):
        x = blocked()
        erp, t = _sink_erp(n=x.shape[0], at=5)
        kw = dict(pitch_um=PITCH, compute_xflip=False, erp=erp, erp_times_ms=t)
        assert np.isfinite(jnwb.curate_and_label(x, FS, **kw).csd["strongest_contact"])
        few = jnwb.curate_and_label(x, FS, min_contacts=x.shape[0] + 1, **kw)
        assert all(np.isnan(v) for k, v in few.csd.items() if k in ("strongest_contact", "strongest_z", "strongest_position_um", "earliest_contact", "earliest_onset_ms", "earliest_position_um", "strongest_csd_magnitude", "peak_csd_contact", "peak_csd_magnitude", "peak_csd_position_um")) and np.isnan(few.csd_distance_um)

    def test_curate_and_label_passes_nperseg_to_the_bad_channel_detector(self, monkeypatch):
        import jnwb.laminar_curation as lc
        seen = []

        def spy(*args, **kwargs):
            seen.append(kwargs.get("nperseg"))
            return jnwb.detect_bad_channels(*args, **kwargs)

        monkeypatch.setattr(lc, "detect_bad_channels", spy)
        x = synth(n=24, n_ep=4)
        jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False, nperseg=128)
        jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False)
        assert seen == [128, 512]

    def test_curate_and_label_passes_xflip_n_blocks_to_xflip(self, monkeypatch):
        import jnwb.laminar_curation as lc
        seen = []

        def spy(*args, **kwargs):
            seen.append(kwargs.get("n_blocks"))
            return jnwb.xflip(*args, **kwargs)

        monkeypatch.setattr(lc, "xflip", spy)
        x = blocked()
        jnwb.curate_and_label(x, FS, pitch_um=PITCH, xflip_n_blocks=2)
        jnwb.curate_and_label(x, FS, pitch_um=PITCH)
        assert seen == [2, None]

    def test_the_csd_contact_count_boundary_is_exact(self):
        x = blocked()
        erp, t = _sink_erp(n=x.shape[0], at=5)
        kw = dict(pitch_um=PITCH, compute_xflip=False, erp=erp, erp_times_ms=t)
        k = int((~jnwb.curate_and_label(x, FS, **kw).unusable_mask).sum())
        assert 0 < k <= x.shape[0]
        at = jnwb.curate_and_label(x, FS, min_contacts=k, **kw)
        assert np.isfinite(at.csd["strongest_contact"])
        over = jnwb.curate_and_label(x, FS, min_contacts=k + 1, **kw)
        assert over.csd, "the CSD holds no values, so the check below passes on nothing"
        assert all(np.isnan(v) for k, v in over.csd.items() if k in ("strongest_contact", "strongest_z", "strongest_position_um", "earliest_contact", "earliest_onset_ms", "earliest_position_um", "strongest_csd_magnitude", "peak_csd_contact", "peak_csd_magnitude", "peak_csd_position_um"))

    def test_min_contacts_reaches_every_vflip_call(self, monkeypatch):
        import jnwb.laminar_curation as lc
        seen = []

        def spy(*args, **kwargs):
            seen.append(kwargs["min_channels"])
            return jnwb.vflip(*args, **kwargs)

        monkeypatch.setattr(lc, "vflip", spy)
        jnwb.curate_and_label(synth(n=24, n_ep=8), FS, pitch_um=PITCH, compute_xflip=False,
                              n_windows=4, min_contacts=6)
        assert seen == [6] * 5                      # the pooled spectrum and each of 4 windows

    def test_max_interpolate_run_reaches_the_erp(self):
        x = synth()
        x[20:24] = np.random.default_rng(9).standard_normal(x[20:24].shape) * x.std()
        erp, t = _sink_erp(n=x.shape[0], at=5)
        erp[20:24] -= 50.0 * np.exp(-0.5 * ((t - 60.0) / 15.0) ** 2)   # a far deeper sink on the dead contacts
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False, erp=erp, erp_times_ms=t,
                                  max_interpolate_run=4)
        assert r.interpolated_mask[20:24].all()
        assert abs(r.csd["strongest_contact"] - 5) <= 2

    def test_min_edge_contacts_gates_the_edge_search(self):
        x = _edge_shaft()
        found = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False, min_edge_contacts=98)
        assert (~found.unusable_mask).sum() == 98 and "WM" not in found.labels   # the cortex it counts
        assert set(found.labels[-6:]) == {"outside_cortex"} and found.labels[70] == "superficial"
        none = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False, min_edge_contacts=99)
        assert "outside_cortex" not in none.labels and set(none.labels[-6:-2]) == {"superficial"}

    def test_the_window_bands_reach_the_window_motif_profiles(self, monkeypatch):
        import dataclasses
        import jnwb.laminar_curation as lc
        orig = lc._vflip_on

        def rejected(*args):
            _, v = orig(*args)
            return float("nan"), dataclasses.replace(v, accepted=False, crossover_contact=None)

        monkeypatch.setattr(lc, "_vflip_on", rejected)
        x = _synth_in_bands((25, 35), (200, 240))
        r = jnwb.curate_and_label(x, FS, pitch_um=PITCH, compute_xflip=False,
                                  band_low_hz=(25.0, 35.0), band_high_hz=(200.0, 240.0))
        assert r.anchor_source == "motif" and abs(r.anchor_um / PITCH - 24) <= 1
        assert np.all(np.abs(r.window_anchor_um / PITCH - 24) <= 1)    # every window sits on the planted crossing


class TestWindowsUseTheirOwnSpectra:
    """Two halves of the recording with the crossing planted at 18 and at 30 contacts."""

    @staticmethod
    def _two_halves():
        return np.concatenate([synth(n=48, n_ep=20, cross=18.0, seed=0),
                               synth(n=48, n_ep=20, cross=30.0, seed=1)], axis=1)

    def test_each_window_has_its_own_vflip_anchor(self):
        r = jnwb.curate_and_label(self._two_halves(), FS, pitch_um=PITCH, compute_xflip=False, n_windows=2)
        assert r.anchor_source == "vflip"
        assert abs(r.window_anchor_um[0] / PITCH - 18) <= 2
        assert abs(r.window_anchor_um[1] / PITCH - 30) <= 2

    def test_each_window_has_its_own_motif_anchor(self, monkeypatch):
        import dataclasses
        import jnwb.laminar_curation as lc
        orig = lc._vflip_on

        def rejected(*args):
            _, v = orig(*args)
            return float("nan"), dataclasses.replace(v, accepted=False, crossover_contact=None)

        monkeypatch.setattr(lc, "_vflip_on", rejected)
        r = jnwb.curate_and_label(self._two_halves(), FS, pitch_um=PITCH, compute_xflip=False, n_windows=2)
        assert r.anchor_source == "motif"
        assert abs(r.window_anchor_um[0] / PITCH - 18) <= 2
        assert abs(r.window_anchor_um[1] / PITCH - 30) <= 2


class TestGradeBoundaries:
    WIN = np.array([600.0, 610.0, 590.0, 605.0])

    @pytest.mark.parametrize("source, cmin, grade", [
        ("vflip_um", 0.6, "B"), ("vflip_um", 0.6 - 1e-9, "C"),
        ("motif_um", 0.75, "D"), ("motif_um", 0.75 - 1e-9, "F"),
    ])
    def test_the_consistency_boundary_of_grades_b_and_d(self, source, cmin, grade):
        out = jnwb.fuse_laminar_anchors(**{source: 600.0}, window_um=self.WIN,
                                        consistency_deep=0.95, consistency_superficial=cmin)
        assert out["stable"] and out["consistency"] == cmin and out["grade"] == grade


class TestMapPeakChannelToLayer:
    """A unit's layer is the curated label of its peak channel."""

    @staticmethod
    def _curation(labels, base):
        return dataclasses.replace(base, labels=np.array(labels, dtype=str))

    def test_each_unit_takes_the_label_of_its_peak_channel(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input", "deep", "WM"], base)
        assert len(set(curation.labels)) == 4, "fixture must give each contact a distinct label"
        units = pd.DataFrame({"peak_channel_id": [13, 10, 12, 11]})
        out = jnwb.map_peak_channel_to_layer(units, curation, [10, 11, 12, 13])
        assert list(out) == ["WM", "superficial", "deep", "input"]

    def test_a_channel_the_result_does_not_hold_is_na(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input", "deep"], base)
        assert 11 not in [10, 12, 14], "fixture must place a unit on a channel absent from the result"
        units = pd.DataFrame({"peak_channel_id": [11, 12]})
        out = jnwb.map_peak_channel_to_layer(units, curation, [10, 12, 14])
        assert list(out) == ["na", "input"]

    def test_labels_follow_the_ids_when_the_rows_are_reordered(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input", "deep", "WM"], base)
        ids = [13, 12, 11, 10]
        assert ids != sorted(ids), "fixture must reorder the ids"
        units = pd.DataFrame({"peak_channel_id": [13, 10]})
        assert list(jnwb.map_peak_channel_to_layer(units, curation, ids)) == ["superficial", "WM"]

    def test_a_nan_peak_channel_is_na(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input"], base)
        units = pd.DataFrame({"peak_channel_id": [10.0, np.nan]})
        assert units["peak_channel_id"].isna().sum() == 1, "fixture must hold one NaN peak channel"
        assert list(jnwb.map_peak_channel_to_layer(units, curation, [10, 11])) == ["superficial", "na"]

    def test_a_units_table_without_a_peak_channel_column_is_refused_by_name(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input"], base)
        units = pd.DataFrame({"unit_id": [1, 2]})
        assert "peak_channel_id" not in units.columns, "fixture must lack the peak-channel column"
        with pytest.raises(ValueError, match="peak_channel_id"):
            jnwb.map_peak_channel_to_layer(units, curation, [10, 11])

    def test_channel_ids_must_match_the_labels_in_length(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input", "deep", "WM"], base)
        units = pd.DataFrame({"peak_channel_id": [10]})
        with pytest.raises(ValueError, match="channel_ids has 3 entries"):
            jnwb.map_peak_channel_to_layer(units, curation, [10, 11, 12])

    def test_a_channel_id_listed_twice_is_refused(self, clean):
        _, base = clean
        curation = self._curation(["superficial", "input", "deep"], base)
        units = pd.DataFrame({"peak_channel_id": [10]})
        with pytest.raises(ValueError, match="appears twice"):
            jnwb.map_peak_channel_to_layer(units, curation, [10, 10, 12])

    @pytest.mark.parametrize("peak", ["ch3", 11.5, "11", "1e1", True])
    def test_a_peak_channel_that_is_not_an_integer_id_is_refused_by_name(self, clean, peak):
        _, base = clean
        curation = self._curation(["superficial", "input"], base)
        units = pd.DataFrame({"peak_channel_id": [peak]}, dtype=object)
        with pytest.raises(ValueError, match="peak_channel_id holds .* not an integer electrode id"):
            jnwb.map_peak_channel_to_layer(units, curation, [10, 11])

    @pytest.mark.parametrize("where", ["peak_channel_id", "channel_ids"])
    def test_an_array_like_electrode_id_is_refused_by_name(self, clean, where):
        _, base = clean
        curation = self._curation(["superficial", "input"], base)
        cell = np.empty(1, dtype=object)
        cell[0] = np.array([10, 11])
        if where == "peak_channel_id":
            units = pd.DataFrame({"peak_channel_id": cell})
            ids = [10, 11]
        else:
            units = pd.DataFrame({"peak_channel_id": [10]})
            ids = [np.array([10, 11]), 11]
        assert np.ndim(cell[0]) == 1, "fixture must hold an array-like id"
        with pytest.raises(ValueError, match=f"map_peak_channel_to_layer: {where} holds .* not an integer electrode id"):
            jnwb.map_peak_channel_to_layer(units, curation, ids)


def _planted_vflip2(fs=1000.0, trial_samples=1000, n_trials=5):
    """`synth_vflip2_crossover` (crossover at contact 16 of 32), cut into epochs: (channels, epochs, samples)."""
    rec = synth_vflip2_crossover(n_channels=32, n_samples=n_trials * trial_samples, fs=fs, z0=16, rng=0)
    return rec.lfp.reshape(32, n_trials, trial_samples)


class TestVFlip2Report:
    """vFLIP2 is run and reported beside the anchor when its bounds hold; it never becomes the anchor."""

    @pytest.fixture(scope="class")
    def probe(self):
        lfp = _planted_vflip2()
        return lfp, jnwb.curate_and_label(lfp, 1000.0, pitch_um=100.0, compute_xflip=False)

    def test_vflip2_is_reported_and_the_anchor_and_labels_are_unchanged(self, probe):
        lfp, r = probe
        # Grade, anchor and labels pinned from the call before vFLIP2 was reported.
        assert r.grade == "C" and r.anchor_source == "vflip"
        np.testing.assert_allclose(r.anchor_um, 1749.4858612830053, rtol=1e-12)
        assert word(r) == "......ssssssssssiiiidddddddddddd"
        # Precondition: the probe gives vFLIP2 an accepted crossover on the same trials.
        direct = vflip2_from_lfp(lfp.transpose(0, 2, 1), 1000.0, contact_spacing=100.0)
        assert direct.accepted and direct.crossover_channel == 17
        assert r.vflip2 is not None and r.vflip2_skipped is None
        assert r.vflip2.crossover_channel == direct.crossover_channel
        np.testing.assert_allclose(r.vflip2.omega, direct.omega, rtol=1e-12)
        # The distance is absolute and follows distance_um of fuse_laminar_anchors; the crossover
        # (row 17, 1700 um) lies above the anchor, so the signed difference would be negative.
        crossover_um = r.vflip2.crossover_channel * 100.0
        fused = jnwb.fuse_laminar_anchors(vflip_um=r.anchor_um, xflip_um=crossover_um)
        np.testing.assert_allclose(r.vflip2_distance_um, fused["distance_um"]["xflip"], rtol=1e-12)
        assert r.vflip2_distance_um > 0
        assert r.to_dict()["vflip2"]["accepted"] is True and r.to_dict()["vflip2_skipped"] is None

    def test_a_probe_below_300_hz_skips_vflip2_and_names_the_bound(self):
        lfp = _planted_vflip2(fs=250.0, trial_samples=250)
        assert lfp.shape[2] >= 250, "fixture must hold trials of at least fs samples"
        r = jnwb.curate_and_label(lfp, 250.0, pitch_um=100.0, compute_xflip=False,
                                  band_high_hz=(75.0, 120.0), power_band_hz=(1.0, 120.0))
        assert r.vflip2 is None and np.isnan(r.vflip2_distance_um)
        assert "300 Hz" in r.vflip2_skipped

    def test_a_contact_spacing_above_200_um_skips_vflip2_and_names_the_bound(self):
        lfp = _planted_vflip2()
        r = jnwb.curate_and_label(lfp, 1000.0, pitch_um=250.0, compute_xflip=False)
        assert r.vflip2 is None and np.isnan(r.vflip2_distance_um)
        assert "200 um" in r.vflip2_skipped
        assert r.anchor_source == "vflip"

    def test_a_trial_shorter_than_fs_skips_vflip2_and_names_the_bound(self):
        lfp = _planted_vflip2(trial_samples=600, n_trials=10)
        assert lfp.shape[2] < 1000, "fixture must hold trials shorter than fs"
        r = jnwb.curate_and_label(lfp, 1000.0, pitch_um=100.0, compute_xflip=False)
        assert r.vflip2 is None and np.isnan(r.vflip2_distance_um)
        assert "600 samples" in r.vflip2_skipped and "1000" in r.vflip2_skipped

    def test_a_rejected_vflip2_reports_its_result_and_no_distance(self):
        lfp = np.random.default_rng(12).normal(size=(32, 5, 1000))
        direct = vflip2_from_lfp(lfp.transpose(0, 2, 1), 1000.0, contact_spacing=100.0)
        # Precondition: vFLIP2 rejects this probe while still finding a crossover, and curation
        # has a finite anchor, so a distance would be defined were it not for the rejection.
        assert not direct.accepted and direct.crossover_channel is not None
        r = jnwb.curate_and_label(lfp, 1000.0, pitch_um=100.0, compute_xflip=False)
        assert np.isfinite(r.anchor_um), "fixture must give curation an anchor"
        assert r.vflip2 is not None and r.vflip2.accepted is False
        assert r.vflip2_skipped is None
        assert np.isnan(r.vflip2_distance_um)


class TestEvokedCsdSinkPinnedBehaviors1806:
    """18-06: pin legacy repeated end contacts, pooled baseline SD, and onset_earliest_ms floor."""

    def test_linear_ramp_at_zero_smoothing_gives_nonzero_end_csd_and_zero_interior(self):
        from jnwb.laminar_curation import _csd

        times_ms = np.arange(-50.0, 100.0, 1.0)
        n_ch = 10
        erp = np.zeros((n_ch, times_ms.size), dtype=float)
        # Constant linear ramp after t=0: interior 2nd difference is 0, ends are non-zero.
        ramp = np.arange(n_ch, dtype=float)
        erp[:, times_ms >= 0] = ramp[:, None]
        usable = np.ones(n_ch, dtype=bool)
        # 1e-6 gives radius=int(4*1e-6+0.5)=0 (exact identity kernel [1.0]) without
        # triggering SciPy 1.18.1's ZeroDivisionError at sigma=0.0.
        c, _, _ = _csd(erp, times_ms, usable, sigma=1e-6, pitch=100.0, edge_policy="repeat", baseline_mode="pooled")
        post = times_ms >= 0
        np.testing.assert_allclose(c[1:-1, post], 0.0, atol=1e-12)
        np.testing.assert_allclose(c[0, post], -1.0, rtol=1e-12)
        np.testing.assert_allclose(c[-1, post], 1.0, rtol=1e-12)

    def test_contact_varying_baseline_sd_uses_pooled_sd(self):
        from jnwb.laminar_curation import _csd, evoked_csd_sink

        times_ms = np.arange(-100.0, 150.0, 1.0)
        n_ch = 10
        rng = np.random.default_rng(7)
        erp = np.zeros((n_ch, times_ms.size), dtype=float)
        base = times_ms < 0
        # Give contact 2..7 higher baseline noise; keep post-stimulus sink fixed on contact 4.
        erp[:, base] = rng.normal(0.0, 1.0, size=(n_ch, int(base.sum())))
        erp[5, base] *= 10.0
        erp[4, (times_ms >= 50.0) & (times_ms < 90.0)] = 20.0
        usable = np.ones(n_ch, dtype=bool)
        # 1e-6 / 1e-4 gives radius=0 (exact unsmoothed identity kernel) across SciPy versions.
        c, _, pooled_sd = _csd(erp, times_ms, usable, sigma=1e-6, pitch=100.0,
                               edge_policy="repeat", baseline_mode="pooled")
        win = (times_ms >= 40.0) & (times_ms < 150.0)
        expected_z = float(-c[:, win].min(axis=1).min() / pooled_sd)
        res = evoked_csd_sink(erp, times_ms, pitch_um=100.0, smooth_um=1e-4,
                              edge_policy="repeat", baseline_mode="pooled", onset_earliest_ms=25.0)
        assert res["strongest_z"] == pytest.approx(expected_z, rel=1e-12)

    def test_sink_starting_before_onset_earliest_ms_is_clamped_to_floor(self):
        from jnwb.laminar_curation import evoked_csd_sink

        times_ms = np.arange(-50.0, 150.0, 1.0)
        n_ch = 10
        rng = np.random.default_rng(3)
        erp = rng.normal(0.0, 1e-3, size=(n_ch, times_ms.size))
        # Strong sink starting at 5 ms, well before onset_earliest_ms=25.0.
        erp[4, (times_ms >= 5.0) & (times_ms < 120.0)] = 5.0
        res = evoked_csd_sink(erp, times_ms, pitch_um=100.0, smooth_um=1e-4, onset_earliest_ms=25.0)
        assert res["earliest_onset_ms"] == 25.0


class TestEvokedCsdSinkOptionA1814:
    """18-14 Option A: C1+C2+C3 defaults, physical CSD magnitude separation, and validation."""

    def test_default_masks_edge_ramp_and_recovers_early_onset(self):
        times_ms = np.arange(-100.0, 150.0, 1.0)
        n_ch = 16
        rng = np.random.default_rng(1814)
        erp = rng.normal(0.0, 1e-3, size=(n_ch, times_ms.size))
        # Linear ramp across shaft + early sink (negative potential) at contact 8 starting at 15 ms.
        post = times_ms >= 15.0
        erp[:, post] += np.arange(n_ch, dtype=float)[:, None] * 0.5
        erp[8, post] -= 2.0
        res = jnwb.evoked_csd_sink(erp, times_ms, pitch_um=100.0, smooth_um=1e-4)
        assert res["strongest_contact"] == 8.0
        assert res["earliest_contact"] == 8.0
        assert res["earliest_onset_ms"] == 15.0

    def test_distinguishes_standardized_sink_strength_from_physical_csd_magnitude(self):
        times_ms = np.arange(-100.0, 150.0, 1.0)
        n_ch = 20
        rng = np.random.default_rng(18149)
        erp = rng.normal(0.0, 0.01, size=(n_ch, times_ms.size))
        # Make contact 14 noisy (high baseline SD) with a larger physical sink; contact 6 quiet with smaller sink.
        erp[14, :] += rng.normal(0.0, 1.0, size=times_ms.size)
        win_on = (times_ms >= 50.0) & (times_ms < 90.0)
        erp[6, win_on] -= 1.0
        erp[14, win_on] -= 3.0
        res = jnwb.evoked_csd_sink(erp, times_ms, pitch_um=100.0, smooth_um=1e-4)
        assert res["strongest_contact"] == 6.0
        assert res["peak_csd_contact"] == 14.0
        assert res["peak_csd_magnitude"] > res["strongest_csd_magnitude"]
        scaled = jnwb.evoked_csd_sink(5.0 * erp, times_ms, pitch_um=100.0, smooth_um=1e-4)
        assert scaled["strongest_z"] == pytest.approx(res["strongest_z"], rel=1e-12)
        assert scaled["strongest_csd_magnitude"] == pytest.approx(5.0 * res["strongest_csd_magnitude"], rel=1e-12)
        assert scaled["peak_csd_magnitude"] == pytest.approx(5.0 * res["peak_csd_magnitude"], rel=1e-12)

    def test_refuses_unknown_edge_policy_or_baseline_mode(self):
        erp, t = _sink_erp()
        with pytest.raises(ValueError, match="edge_policy"):
            jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, edge_policy="bad")
        with pytest.raises(ValueError, match="baseline_mode"):
            jnwb.evoked_csd_sink(erp, t, pitch_um=PITCH, baseline_mode="bad")


def test_curate_and_label_intermediate_reuse_parity():
    from jnwb.laminar_curation import curate_and_label, detect_bad_channels

    rng = np.random.default_rng(919)
    lfp = rng.standard_normal((16, 10, 512))
    res_fast = curate_and_label(lfp, 1000.0, pitch_um=40.0, compute_xflip=False)

    # Monkeypatching detect_bad_channels forces the non-reuse fallback path
    orig = detect_bad_channels
    import jnwb.laminar_curation as lc
    lc.detect_bad_channels = lambda *a, **kw: orig(*a, **kw)
    try:
        res_slow = curate_and_label(lfp, 1000.0, pitch_um=40.0, compute_xflip=False)
    finally:
        lc.detect_bad_channels = orig

    np.testing.assert_allclose(res_fast.anchor_um, res_slow.anchor_um, rtol=1e-12, atol=0.0, equal_nan=True)
    assert list(res_fast.labels) == list(res_slow.labels)


def test_robust_z_std_fallback_ignores_float_roundoff_on_near_constant():
    from jnwb.laminar_curation import _robust_z_std_fallback

    vals = np.full(10, 1.0)
    vals[0] += 1e-16
    z = _robust_z_std_fallback(vals)
    np.testing.assert_array_equal(z, np.zeros(10))


class TestCsdVsMuaeAttribution1815:
    """18-15: synthetic controls for CSD vs MUAe layer-4 marker alignment and offset attribution."""

    @staticmethod
    def _synth_erp_and_muae(
        *,
        n_ch: int = 32,
        pitch_um: float = 100.0,
        csd_ch: int = 14,
        muae_ch: int = 14,
        t0_ms: float = 40.0,
        edge_noise_scale: float = 1.0,
        ramp_slope: float = 0.0,
        seed: int = 1815,
    ):
        from scipy.ndimage import gaussian_filter1d

        t = np.arange(-100.0, 200.0, 1.0)
        rng = np.random.default_rng(seed)
        ch = np.arange(n_ch, dtype=float)[:, None]
        dt = np.maximum(0.0, t - t0_ms)[None, :]
        temp = np.where(t >= t0_ms, (1.0 - np.exp(-dt / 8.0)) * np.exp(-dt / 40.0), 0.0)
        temp /= np.max(temp)

        noise_scale = np.ones((n_ch, 1))
        noise_scale[:3] = edge_noise_scale
        noise_scale[-3:] = edge_noise_scale

        # Negative potential bump creates positive CSD sink at csd_ch
        erp = -4.0 * np.exp(-0.5 * ((ch - csd_ch) / 2.0) ** 2) * temp + ramp_slope * ch * temp
        erp += noise_scale * rng.normal(0.0, 0.1, size=(n_ch, t.size))

        muae = 4.0 * np.exp(-0.5 * ((ch - muae_ch) / 1.5) ** 2) * temp
        muae += rng.normal(0.0, 0.1, size=(n_ch, t.size))

        # Match MUAe onset rule from scripts/vflip2_physiology_receipt.py
        base = t < 0
        xs = gaussian_filter1d(muae - muae[:, base].mean(axis=1, keepdims=True), 50.0 / pitch_um, axis=0)
        sd = xs[:, base].std(axis=1)
        win = (t >= 10.0) & (t <= 150.0)
        onset = np.full(n_ch, np.inf)
        peak = np.full(n_ch, -np.inf)
        for i in np.flatnonzero(sd > 0):
            z = xs[i] / sd[i]
            peak[i] = z[win].max()
            hit = np.flatnonzero(np.convolve(((z >= 3.0) & win).astype(int), np.ones(5, dtype=int), "valid") == 5)
            if len(hit):
                onset[i] = t[hit[0]]
        x_m = float(np.flatnonzero(onset == onset.min())[np.argmax(peak[onset == onset.min()])]) * pitch_um if np.isfinite(onset).any() else float("nan")
        return erp, t, x_m

    def test_aligned_csd_and_muae_agree_within_one_contact(self):
        erp, t, x_m = self._synth_erp_and_muae(csd_ch=14, muae_ch=14, t0_ms=40.0)
        csd = jnwb.evoked_csd_sink(erp, t, pitch_um=100.0)
        assert abs(csd["earliest_position_um"] - x_m) <= 100.0

    def test_planted_physiological_offset_is_recovered_with_sign(self):
        erp, t, x_m = self._synth_erp_and_muae(csd_ch=12, muae_ch=16, t0_ms=40.0)
        csd = jnwb.evoked_csd_sink(erp, t, pitch_um=100.0)
        assert abs((x_m - csd["earliest_position_um"]) - 400.0) <= 100.0

    def test_edge_noise_and_early_onset_disagreement_resolved_by_option_a(self):
        erp, t, x_m = self._synth_erp_and_muae(
            csd_ch=14, muae_ch=14, t0_ms=15.0, edge_noise_scale=5.0, ramp_slope=0.35, seed=18152
        )
        legacy = jnwb.evoked_csd_sink(erp, t, pitch_um=100.0, edge_policy="repeat", baseline_mode="pooled", onset_earliest_ms=25.0)
        opt_a = jnwb.evoked_csd_sink(erp, t, pitch_um=100.0)
        assert abs(legacy["strongest_position_um"] - x_m) > 500.0
        assert abs(opt_a["strongest_position_um"] - x_m) <= 100.0
        assert abs(opt_a["earliest_position_um"] - x_m) <= 100.0
        assert opt_a["earliest_onset_ms"] < 25.0

    def test_snr_zero_null_leaves_no_false_alignment(self):
        t = np.arange(-100.0, 200.0, 1.0)
        rng = np.random.default_rng(18159)
        erp = rng.normal(0.0, 1.0, size=(32, t.size))
        csd = jnwb.evoked_csd_sink(erp, t, pitch_um=100.0)
        assert np.isnan(csd["earliest_position_um"])


def test_evoked_csd_sink_gap_annihilates_linear_potential_and_guards_window_dt():
    t_ms = np.arange(-50.0, 150.0, 1.0)
    n_ch, pitch = 14, 100.0
    rng = np.random.default_rng(123)
    # Linear potential V(z) = a*z + b with an interior bad-contact gap at channels 6, 7
    z = np.arange(n_ch, dtype=float)[:, None]
    erp = (2e-4 * z - 5e-4) + rng.normal(scale=1e-9, size=(n_ch, len(t_ms)))
    usable = np.ones(n_ch, dtype=bool)
    usable[6:8] = False
    res = jnwb.evoked_csd_sink(erp, t_ms, pitch_um=pitch, usable_mask=usable, smooth_um=0.0)
    # Without contiguous-run masking, a 2e-4 V/step linear potential across a 2-ch gap produces ~20,000 A/m^3;
    # with contiguous-run masking, only 1e-9 V noise / h^2 (~1 A/m^3) remains.
    assert np.isnan(res["peak_csd_magnitude"]) or res["peak_csd_magnitude"] < 5.0

    with pytest.raises(ValueError, match="sink_window_ms"):
        jnwb.evoked_csd_sink(erp, t_ms, pitch_um=pitch, sink_window_ms=(200.0, 250.0))
    with pytest.raises(ValueError, match="strictly increasing"):
        jnwb.evoked_csd_sink(erp, t_ms[::-1], pitch_um=pitch)
    t_dup = t_ms.copy()
    t_dup[60] = t_dup[59]
    with pytest.raises(ValueError, match="strictly increasing"):
        jnwb.evoked_csd_sink(erp, t_dup, pitch_um=pitch)


def test_evoked_csd_sink_provenance_nonuniform_dt_shrinkage_and_fwer():
    """F2, F9, F14, F20: provenance keys, physical elapsed onset duration, baseline_shrinkage, and FWER."""
    # F2: provenance keys even on early return
    t_uni = np.arange(-50.0, 150.0, 1.0)
    erp_small = np.zeros((4, t_uni.size))
    early = jnwb.evoked_csd_sink(erp_small, t_uni, pitch_um=100.0, min_contacts=8)
    assert early["edge_policy"] == "interior"
    assert early["baseline_mode"] == "per_contact"
    assert early["onset_earliest_ms"] == 10.0
    assert early["baseline_shrinkage"] == 0.0
    assert early["fwer_correction"] == "none"

    # F9: non-uniform time grid where 6 samples span only 1.0 ms (not 5.0 ms)
    t_nonuni = np.concatenate([
        np.arange(-50.0, 0.0, 1.0),
        np.array([0.0, 5.0, 10.0, 10.2, 10.4, 10.6, 10.8, 11.0, 15.0]),
        np.arange(20.0, 150.0, 1.0),
    ])
    erp_nu = np.zeros((12, t_nonuni.size))
    rng = np.random.default_rng(909)
    erp_nu[:, t_nonuni < 0] = rng.normal(0.0, 1e-3, size=(12, int((t_nonuni < 0).sum())))
    brief_mask = (t_nonuni >= 10.0) & (t_nonuni <= 11.0)
    real_mask = (t_nonuni >= 40.0) & (t_nonuni <= 60.0)
    erp_nu[5, brief_mask] = -1.0
    erp_nu[5, real_mask] = -1.0
    out_nu = jnwb.evoked_csd_sink(
        erp_nu, t_nonuni, pitch_um=100.0, smooth_um=0.0, onset_min_duration_ms=5.0
    )
    assert out_nu["earliest_onset_ms"] >= 40.0

    # F14: baseline_shrinkage prevents near-constant contact SD inflation
    erp_shr = rng.normal(0.0, 1.0, size=(16, t_uni.size))
    erp_shr[3:6, t_uni < 0] *= 1e-4
    erp_shr[4, (t_uni >= 50) & (t_uni < 80)] -= 0.05
    erp_shr[10, (t_uni >= 50) & (t_uni < 80)] -= 5.0
    with pytest.warns(UserWarning, match="baseline_shrinkage"):
        unshrunk = jnwb.evoked_csd_sink(erp_shr, t_uni, pitch_um=100.0, smooth_um=0.0)
    shrunk = jnwb.evoked_csd_sink(erp_shr, t_uni, pitch_um=100.0, smooth_um=0.0, baseline_shrinkage=0.5)
    assert unshrunk["strongest_contact"] == 4.0
    assert shrunk["strongest_contact"] == 10.0

    # F20: SNR=0 null with fwer_correction='bonferroni' and 'baseline_max' suppresses global false acceptance
    t_null = np.arange(-150.0, 160.0, 1.0)
    fa_none = 0
    fa_bonf = 0
    fa_bmax = 0
    for s in range(25):
        null_erp = np.random.default_rng(2000 + s).normal(0.0, 1.0, size=(32, t_null.size))
        r_none = jnwb.evoked_csd_sink(null_erp, t_null, pitch_um=100.0, fwer_correction="none")
        r_bonf = jnwb.evoked_csd_sink(null_erp, t_null, pitch_um=100.0, fwer_correction="bonferroni")
        r_bmax = jnwb.evoked_csd_sink(null_erp, t_null, pitch_um=100.0, fwer_correction="baseline_max")
        if np.isfinite(r_none["strongest_contact"]):
            fa_none += 1
        if np.isfinite(r_bonf["strongest_contact"]):
            fa_bonf += 1
        if np.isfinite(r_bmax["strongest_contact"]):
            fa_bmax += 1
    assert fa_bonf < fa_none and fa_bonf <= 3
    assert fa_bmax < fa_none and fa_bmax <= 12


def test_evoked_csd_sink_nonuniform_onset_matches_uniform_and_tiebreak_in_window():
    """21-00: tiny jitter on uniform grid preserves 5-sample onset; late post-window artifact cannot win tie-break."""
    t_uni = np.arange(-100.0, 300.0, 1.0)
    rng = np.random.default_rng(707)
    erp = rng.normal(0.0, 0.01, size=(12, t_uni.size))
    # Two interior contacts (4 and 7) share identical earliest onset at t=30..35 ms
    # Contact 4 is stronger inside sink_window_ms=(10, 120); contact 7 has a huge late rebound at t=250 ms
    erp[4, (t_uni >= 30.0) & (t_uni < 35.0)] = -5.0
    erp[7, (t_uni >= 30.0) & (t_uni < 35.0)] = -3.0
    erp[7, (t_uni >= 250.0) & (t_uni < 260.0)] = -50.0
    r_uni = jnwb.evoked_csd_sink(erp, t_uni, pitch_um=100.0, smooth_um=0.0, sink_window_ms=(10.0, 120.0))
    assert r_uni["earliest_onset_ms"] == pytest.approx(30.0)
    assert r_uni["earliest_contact"] == 4.0

    t_jit = t_uni.copy()
    t_jit[50] += 5e-6  # breaks exact uniform_grid tolerance without changing physiology
    r_jit = jnwb.evoked_csd_sink(erp, t_jit, pitch_um=100.0, smooth_um=0.0, sink_window_ms=(10.0, 120.0))
    assert r_jit["earliest_onset_ms"] == pytest.approx(30.0, abs=1e-4)
