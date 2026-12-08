"""Controls for scripts/vflip2_physiology_receipt.py on synthetic laminar probes.

Each probe has 128 contacts at 40 um and 60 one-second epochs at 1000 Hz from -0.2 s. Planted at
contact k: a band-power crossover (13-23 Hz weight rising and 60-90 Hz weight falling across
k), an evoked potential whose CSD is a sink at k from 40 ms, and a MUAe response at k from 40 ms.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import numpy as np
import pytest
from scipy import signal

pytestmark = pytest.mark.xdist_group("vflip2_physiology")

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath

_spec = importlib.util.spec_from_file_location("vflip2_physiology_receipt",
                                               ROOT / "scripts" / "vflip2_physiology_receipt.py")
receipt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(receipt)

N_CH, PITCH, FS, N_EP = 128, 40.0, 1000.0, 60
T_MS = np.arange(-200, 800, dtype=float)


def _probe(k: int, rng: np.random.Generator, *, ref_k: int | None = None, snr: float = 4.0):
    """(lfp, muae) epochs (n_ch, 1000, N_EP); the crossover at k, sink and MUAe onset at ref_k."""
    ref_k = k if ref_k is None else ref_k
    n = 1000 * N_EP
    c = np.arange(N_CH, dtype=float)
    w_low = np.clip(0.5 + (c - k) / 16.0, 0.05, 0.95)
    sos_l = signal.butter(4, (13.0, 23.0), btype="bandpass", fs=FS, output="sos")
    sos_h = signal.butter(4, (60.0, 90.0), btype="bandpass", fs=FS, output="sos")
    low = signal.sosfiltfilt(sos_l, rng.normal(size=(N_CH, n)), axis=-1)
    high = signal.sosfiltfilt(sos_h, rng.normal(size=(N_CH, n)), axis=-1)
    low /= low.std(axis=-1, keepdims=True)
    high /= high.std(axis=-1, keepdims=True)
    lfp = rng.normal(size=(N_CH, n)) + np.sqrt(snr) * (np.sqrt(w_low)[:, None] * low
                                                       + np.sqrt(1 - w_low)[:, None] * high)
    lfp = lfp.reshape(N_CH, N_EP, 1000).transpose(0, 2, 1)
    tt = np.clip(T_MS - 40.0, 0, None)
    course = (tt / 20.0) * np.exp(1 - tt / 20.0)                 # alpha function from 40 ms
    space = np.exp(-0.5 * ((c - ref_k) / 4.0) ** 2)
    lfp = lfp - 8.0 * space[:, None, None] * course[None, :, None]
    muae = 0.5 * rng.normal(size=(N_CH, 1000, N_EP))
    muae += 3.0 * np.exp(-0.5 * ((c - ref_k) / 3.0) ** 2)[:, None, None] * course[None, :, None]
    return lfp, muae


def _record(k, session, subject, rng, **kw):
    lfp, muae = _probe(k, rng, **kw)
    p = receipt.probe_positions(lfp, muae, T_MS, FS, PITCH)
    return {**p, "pitch_um": PITCH, "session": session, "subject": subject, "k": k}


@pytest.fixture(scope="module")
def planted_set():
    rng = np.random.default_rng(20261203)
    ks = [40, 48, 56, 64, 72, 80, 44, 52, 60, 68, 76, 84]
    return [_record(k, f"s{i // 2}", "a" if i < 6 else "b", rng) for i, k in enumerate(ks)]


def test_known_positive_positions_sit_near_the_plant(planted_set):
    """Both vFLIP2 runs within AGREE_UM of the plant; the CSD sink and MUAe onset within two contacts."""
    for p in planted_set:
        assert p["accepted"] and p["sensitivity"]["accepted"], p
        bounds = {"x_v_um": (p["x_v_um"], receipt.AGREE_UM),
                  "x_v_sub_um": (p["sensitivity"]["x_v_um"], receipt.AGREE_UM),
                  "x_c_um": (p["x_c_um"], 2 * PITCH), "x_m_um": (p["x_m_um"], 2 * PITCH)}
        for key, (x, bound) in bounds.items():
            assert x is not None and abs(x - p["k"] * PITCH) <= bound, (key, x, p["k"])


def test_known_positive_set_reproduces(planted_set):
    out = receipt.infer(planted_set, n_boot=500, n_perm=500)
    assert out["verdict"] == "reproduces", (out["statistics"]["csd"], out["statistics"]["muae"])
    assert out["statistics"]["csd"]["n_sessions"] == 6


def test_offset_references_do_not_reproduce():
    rng = np.random.default_rng(7)
    delta = 8                                                    # 320 um > 200 um
    ks = [40, 48, 56, 64, 72, 80, 44, 52, 60, 68, 76, 84]
    rows = [_record(k, f"s{i // 2}", "a", rng, ref_k=k + delta) for i, k in enumerate(ks)]
    out = receipt.infer(rows, n_boot=200, n_perm=200)
    for r in ("csd", "muae"):
        assert abs(out["statistics"][r]["D_um"] - delta * PITCH) <= 2 * PITCH, out["statistics"][r]
    assert out["verdict"] == "does_not"


def test_shifted_epochs_leave_no_reference():
    rng = np.random.default_rng(11)
    lfp, muae = _probe(64, rng)
    for arr in (lfp, muae):
        for i in range(N_CH):
            for e in range(N_EP):
                arr[i, :, e] = np.roll(arr[i, :, e], int(rng.integers(0, 1000)))
    p = receipt.probe_positions(lfp, muae, T_MS, FS, PITCH)
    assert p["x_c_um"] is None and p["x_m_um"] is None, p


def test_vflip2_rejects_noise():
    rng = np.random.default_rng(13)
    lfp = rng.normal(size=(N_CH, 1000, N_EP))
    p = receipt.probe_positions(lfp, rng.normal(size=(N_CH, 1000, N_EP)), T_MS, FS, PITCH)
    assert not p["accepted"]


def test_shuffled_references_fail_the_null(planted_set):
    rng = np.random.default_rng(17)
    perm = rng.permutation(len(planted_set))
    rows = [dict(p) for p in planted_set]
    for i, j in enumerate(perm):
        rows[i]["x_c_um"] = planted_set[j]["x_c_um"]
        rows[i]["x_m_um"] = planted_set[j]["x_m_um"]
    out = receipt.infer(rows, n_boot=200, n_perm=2000)
    for r in ("csd", "muae"):
        assert out["statistics"][r]["null"]["p"] >= 0.05, out["statistics"][r]["null"]


def test_holm_counts_a_missing_reference_as_one():
    assert receipt.holm({"csd": 0.03, "muae": None}) == {"csd": False, "muae": False}
    assert receipt.holm({"csd": 0.02, "muae": None}) == {"csd": True, "muae": False}
    assert receipt.holm({"csd": 0.02, "muae": 0.04}) == {"csd": True, "muae": True}
    assert receipt.holm({"csd": 0.03, "muae": 0.04}) == {"csd": False, "muae": False}


def test_too_few_sessions_is_unresolved(planted_set):
    rows = [{**p, "session": "one"} for p in planted_set]
    out = receipt.infer(rows, n_boot=100, n_perm=100)
    assert out["verdict"] == "unresolved"
    assert not out["statistics"]["csd"]["resolved"]


def test_permutation_keeps_a_lone_pitch_fixed():
    rows = [{"x_v_um": 0.0, "x_c_um": 0.0, "pitch_um": 100.0}]
    rows += [{"x_v_um": float(i), "x_c_um": float(i), "pitch_um": 40.0} for i in range(5)]
    out = receipt.permutation_p(rows, "x_c_um", np.random.default_rng(0), n_perm=200)
    assert out["n_permutable"] == 5
    # Every pitch lone: nothing moves, so every null D equals the observed 0 and p is 1;
    # a permutation across pitches would give null D > 0 and a small p.
    lone = [{"x_v_um": 100.0 * i, "x_c_um": 100.0 * i, "pitch_um": 20.0 + i} for i in range(8)]
    out = receipt.permutation_p(lone, "x_c_um", np.random.default_rng(0), n_perm=200)
    assert out["n_permutable"] == 0 and out["p"] == 1.0


def test_muae_onset_drops_a_flat_contact():
    """A contact with baseline SD 0 and an earlier step is dropped; the noisy contact's onset wins."""
    mean = np.zeros((30, len(T_MS)))
    mean[25, T_MS >= 40] = 10.0
    base = T_MS < 0
    mean[20:30][:, base] = np.random.default_rng(0).normal(size=(10, int(base.sum())))
    mean[2, T_MS >= 30] = 10.0                                   # flat baseline, earlier step
    xs = receipt.gaussian_filter1d(mean - mean[:, base].mean(axis=1, keepdims=True),
                                   receipt.MUAE_SMOOTH_UM / PITCH, axis=0)
    assert xs[2, base].std() == 0                                # the precondition the rule acts on
    out = receipt.muae_onset(mean, T_MS, PITCH)
    assert out["contact"] == 25 and out["onset_ms"] == 40.0


class _Series:
    """The attributes read_epochs reads from an ElectricalSeries."""

    def __init__(self, data, *, starting_time, conversion, channel_conversion, offset):
        self.data, self.name = data, "s"
        self.starting_time, self.conversion = starting_time, conversion
        self.channel_conversion, self.offset = channel_conversion, offset


_RAW = np.arange(2_600_000, dtype=float)[:, None] + np.array([0.0, 0.1, 0.2, 0.3])  # each sample distinct
_CC = np.array([1.0, 2.0, 0.5, 3.0])
_ORDER = np.array([2, 0, 3, 1])


# Half-sample onsets (absolute times); at the third one a centre computed relative to the read
# slice's start lands one sample late. The first and last windows leave the recording.
@pytest.mark.parametrize("starting_time, onsets", [
    (0.0, [0.1, 1.0005, 1728.8085, 1500.5, 2599.9]),
    (2.5, [2.6, 3.5005, 2512.0615, 1500.5, 2602.4]),
    (None, [0.1, 1.0005, 1728.8085, 1500.5, 2599.9]),
])
def test_read_epochs_matches_one_call_on_the_whole_series(starting_time, onsets):
    """Centre samples, drops and scaling equal one epoch_continuous call on the scaled series."""
    fs, s0 = 1000.0, (0.0 if starting_time is None else starting_time)
    series = _Series(_RAW, starting_time=starting_time, conversion=1e-6, channel_conversion=_CC, offset=0.25)
    onsets = np.asarray(onsets)
    arr, t_ms, meta = receipt.read_epochs(series, _ORDER, onsets, fs)
    whole = (_RAW * 1e-6 * _CC + 0.25)[:, _ORDER]
    ref, t_ref = receipt.jnwb.epoch_continuous(whole, onsets, win_s=receipt.WIN_S, fs=fs, start_s=s0,
                                               boundary_policy="drop")
    assert meta["kept_onsets"] == [1, 2, 3]
    assert (meta["starting_time"], meta["conversion"], meta["offset"]) == (s0, 1e-6, 0.25)
    assert meta["channel_conversion"] == _CC.tolist()
    np.testing.assert_allclose(arr, np.transpose(ref, (2, 1, 0)), rtol=1e-12)
    np.testing.assert_allclose(t_ms, np.asarray(t_ref) * 1e3, rtol=1e-12)


def test_read_epochs_refuses_a_non_finite_start_and_hashes_scaled_epochs():
    onsets = np.array([1.0, 2.0])
    with pytest.raises(receipt.Refusal, match="starting_time"):
        receipt.read_epochs(_Series(_RAW, starting_time=float("nan"), conversion=1.0,
                                    channel_conversion=None, offset=0.0), _ORDER, onsets, 1000.0)
    sha = {off: receipt.read_epochs(_Series(_RAW, starting_time=0.0, conversion=1.0, channel_conversion=_CC,
                                            offset=off), _ORDER, onsets, 1000.0)[2]["epochs_sha256"]
           for off in (0.0, 0.5)}
    assert sha[0.0] != sha[0.5]
