import re
from pathlib import Path

import pytest
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import jnwb

pytestmark = pytest.mark.docs_contract

QUICKSTART_PAGE = Path(__file__).resolve().parents[1] / "docs" / "quickstart.md"
_PYTHON_BLOCK = re.compile(r"^```python\n(.*?)^```", re.M | re.S)


def _quickstart_blocks() -> list[str]:
    """The quickstart page's Python blocks from its import block to its last step, in order."""
    text = QUICKSTART_PAGE.read_text(encoding="utf-8")
    assert text.count("## Install & Import") == 1, "the quickstart page lost its import section"
    return _PYTHON_BLOCK.findall(text.split("## Install & Import", 1)[1])


class TestDocsSmokeFixtures:
    @pytest.fixture
    def rng(self):
        return np.random.default_rng(42)

    def test_doc02_addressing_metadata_ontology(self, rng):
        # 1. Addressing
        elec_df = pd.DataFrame(
            {
                "location": ["V1", "PFC", "V1, V2"],
                "group_name": ["probeA", "probeB", "probeC"],
                "z": [500.0, 1500.0, 800.0],
                "depth_unit": ["um", "um", "um"],
            },
            index=[0, 1, 2]
        )
        assert jnwb.map_peak_channel_to_area(0, elec_df) == "V1"
        assert jnwb.classify_layer_from_depth(0, elec_df) == "Superficial"
        assert jnwb.classify_layer_from_depth(1, elec_df) == "Deep"

        enriched = jnwb.enrich_units_dataframe(pd.DataFrame({"peak_channel_id": [0, 1]}), elec_df)
        assert list(enriched["depth_class"]) == ["Superficial", "Deep"]
        assert "layer" not in enriched.columns

        # 2. Metadata & QC
        units_df = pd.DataFrame({
            "unit_id": [1, 2, 3],
            "area": ["V1", "V1", "PFC"],
            "quality": ["good", "good", "mua"],
            "firing_rate": [12.0, 0.2, 5.5],
            "waveform_duration": [0.8, 1.1, 0.6],
            "snr": [4.2, 1.1, 2.5],
            "trial_presence_fraction": [0.95, 0.4, 0.85],
        })
        classified = jnwb.classify_unit_quality(units_df)
        assert "quality_class" in classified.columns
        assert "is_valid" in classified.columns

        census = jnwb.unit_census_report(classified, group_by=["area"])
        assert len(census) >= 1
        snr = jnwb.get_snr_analysis(classified, snr_threshold=1.0)
        assert "pass_rate" in snr

        filtered = jnwb.filter_by_criteria(classified, criteria={"area": "V1", "firing_rate": (1.0, 50.0), "snr": (2.0, 10.0)})
        assert len(filtered) == 1
        audit = jnwb.audit_units(classified)
        assert "total_units" in audit

        # 3. Ontology
        q = jnwb.Query(sessions=["ses-01"], areas=["V1"])
        assert q.sessions == ["ses-01"]

    def test_doc03_jrsa_smoke(self, rng):
        X = rng.normal(size=(8, 20, 30))  # 8 conditions, 20 units, 30 timepoints
        res = jnwb.jrsa(X, X, metric="rsa", stats=False)
        assert isinstance(res, jnwb.JRSAResult)
        # The RDM of X against itself: the two distance vectors are identical, so Spearman rho is 1.
        np.testing.assert_allclose(res.value, 1.0, rtol=1e-12)

    def test_doc04_spectral_and_analyzers(self, rng):
        sig = rng.normal(size=1000)
        freqs, psd = jnwb.compute_psd(sig, fs=1000.0)
        assert len(freqs) == len(psd)

        bp = jnwb.band_power(
            sig, fs=1000.0, freq_range_hz=(14.0, 30.0), normalize=False
        )
        assert isinstance(bp, float) and bp >= 0.0

        tilt = jnwb.spectral_tilt(sig, fs=1000.0)
        assert "exponent" in tilt or "slope" in tilt or "spectral_tilt" in tilt

        coh = jnwb.cross_area_coherence(sig, sig, fs=1000.0, freq_bands_hz="canonical")
        assert "band_coherence" in coh

        db_val = jnwb.to_db(2.0)
        assert np.isclose(db_val, 10.0 * np.log10(2.0))

        # TFRAnalyzer
        tfr_tensor = rng.normal(size=(4, 10, 50))  # 4 channels, 10 freqs, 50 times
        freq_coords = np.linspace(5.0, 50.0, 10)
        band_power = jnwb.TFRAnalyzer.extract_band(tfr_tensor, band="beta", freqs_hz=freq_coords, freq_axis=1)
        assert band_power.shape == (4, 50)

        # complex_tfr primitive
        raw_lfp = rng.normal(size=(4, 200))
        tfr_res = jnwb.complex_tfr(raw_lfp, fs=1000.0, freqs_hz=freq_coords, n_cycles=5.0)
        assert isinstance(tfr_res, jnwb.ComplexTFR)
        assert tfr_res.shape == (4, 10, 200)
        assert tfr_res.power.shape == (4, 10, 200)

    def test_doc05_artifact_detection_and_repair(self, rng):
        data = rng.normal(size=(8, 500))
        corr = jnwb.channel_correlation_matrix(data)
        assert corr.shape == (8, 8)
        bad_mask, _, _ = jnwb.bad_channels_from_correlation(corr, z_thresh=2.5)
        assert len(bad_mask) == 8

        lfp_trials = rng.normal(size=(10, 8, 200))
        repaired, frac, diag = jnwb.repair_lfp_trials(lfp_trials)
        assert repaired.shape == lfp_trials.shape

    def test_doc06_spiking_onset_dynamics(self, rng):
        spk_times = np.sort(rng.uniform(0, 10, 50))
        onsets = np.array([1.0, 3.0, 5.0, 7.0])
        tb, rate, sem = jnwb.raster_psth(spk_times, onsets, win_ms=(-100.0, 300.0), bin_ms=10.0)
        assert len(tb) == len(rate) == len(sem)

        smoothed = jnwb.causal_exp_smooth(rate, bin_ms=10.0, tau_ms=30.0)
        assert len(smoothed) == len(rate)

        fit = jnwb.fit_exponential_onset(tb, rate, t0_bounds_ms=(0.0, 200.0))
        assert "t0" in fit and "bound_status" in fit

    def test_doc07_statistics_and_permutations(self, rng):
        data = rng.normal(size=50)
        boot = jnwb.StatisticalAnalysis.bootstrap_ci(data, n_bootstrap=100, rng=rng)
        assert "bootstrap_ci" in boot

        labels = np.array(["A", "B", "A", "B", "A", "B"])
        groups = np.array([1, 1, 2, 2, 3, 3])
        shuf = jnwb.permute_labels(labels, groups=groups, scheme="within_group", rng=rng)
        assert len(shuf) == len(labels)

        plan = jnwb.build_permutation_plan(labels, groups, n_permutations=5, seed=0)
        assert plan["scheme"] == "within_group"
        assert plan["n_permutations"] == 5
        assert len(plan["draw_manifest"]) == 5

        epochs_df = pd.DataFrame({"start_time": np.linspace(0.0, 40.0, 20)})
        cycles = jnwb.detect_trial_cycles(epochs_df, gap_factor=10.0)
        quartiles = jnwb.assign_subblock_quartiles(epochs_df, n_quantiles=4)
        assert cycles.shape == (20,)
        assert quartiles.shape == (20,)

        y_true = np.linspace(0.0, 1.0, 6)
        y_pred = y_true + 0.05 * rng.normal(size=6)
        r2_ci = jnwb.shuffle_r2_ci(y_true, y_pred, groups=groups, n_shuffle=20, random_state=0)
        assert "r2_observed" in r2_ci and "p_val" in r2_ci

        tfr_data = rng.normal(size=(4, 200))
        spike_data = rng.normal(size=(4, 200))
        modal_res = jnwb.cross_modal_comparison(
            tfr_data, spike_data, lag_range_ms=(-100, 100), bin_ms=10.0,
        )
        assert "correlation" in modal_res and "lag_ms" in modal_res

        fires_a = np.array([True, False, True, True, False])
        fires_b = np.array([False, False, True, False, False])
        f_test = jnwb.paired_fire_prob_test(fires_a, fires_b, n_shuffles=100, n_bootstrap=100, rng=rng)
        assert "p_value_fire_shuffle" in f_test

    def test_doc08_directed_connectivity(self, rng):
        X = rng.normal(size=500)
        Y = np.zeros(500)
        Y[1:] = 0.6 * X[:-1] + 0.2 * rng.normal(size=499)

        g_res = jnwb.granger(X, Y, order=2, n_surrogates=10, rng=0, signal_class="lfp")
        assert isinstance(g_res, jnwb.DirectedResult)
        # p = (1 + k) / (B + 1), B = 10 surrogates. The 0.6 coupling puts the observed X -> Y gain
        # above every surrogate (k = 0), so p is at its floor, 1 / 11.
        np.testing.assert_allclose(g_res.p_x_to_y, 1 / 11, rtol=1e-12)
        assert hasattr(g_res, "x_to_y") and hasattr(g_res, "net")

        spectral_res = jnwb.granger_spectral(
            X, Y, fs=1000.0, bands_hz=jnwb.CANONICAL_BANDS, n_surrogates=10, rng=0,
            signal_class="lfp",
        )
        # Uniform frequency grid from 0 Hz to the Nyquist frequency fs / 2 = 500 Hz.
        grid = spectral_res.spectrum["freqs"]
        np.testing.assert_allclose(grid, np.linspace(0.0, 500.0, grid.size), rtol=1e-12)

        x_long = rng.normal(size=4000)
        y_long = np.zeros(4000)
        y_long[5:] = 0.6 * x_long[:-5] + rng.normal(size=3995)
        psi_res = jnwb.phase_slope_index(
            x_long, y_long, fs=1000.0,
            bands_hz={"beta": (14.0, 30.0), "gamma": (32.0, 80.0)},
            nperseg=250, jackknife=True, n_surrogates=20, rng=0, signal_class="lfp",
        )
        assert isinstance(psi_res, jnwb.DirectedResult)
        # nperseg 250 at 1 kHz: the 4 Hz grid from 0 to 500 Hz.
        np.testing.assert_allclose(
            psi_res.spectrum["freqs"], np.fft.rfftfreq(250, d=1 / 1000.0), rtol=1e-12
        )
        assert "psi_per_freq" in psi_res.spectrum
        # The page prints two p values and says which question each answers.
        assert psi_res.diagnostics["p_source"] == "jackknife_z"
        assert psi_res.p_net == psi_res.p_x_to_y == psi_res.p_y_to_x
        # Two-sided, B = 20 surrogates: 2 * (1 + 0) / (20 + 1). The coupling exceeds every surrogate.
        np.testing.assert_allclose(psi_res.diagnostics["p_coupling_surrogate"], 2 / 21, rtol=1e-12)
        assert psi_res.params["n_segments"] == 31, "the page states 31 segments"

        te_res = jnwb.transfer_entropy(
            X, Y, estimator="quantile", n_surrogates=10, rng=0, signal_class="lfp",
        )
        assert isinstance(te_res, jnwb.DirectedResult)

        signals = {"A": X, "B": Y, "C": rng.normal(size=500)}
        pair = jnwb.directed_connectivity(
            X, Y, method="granger", order=2, n_surrogates=5, rng=0, signal_class="lfp"
        )
        assert isinstance(pair, jnwb.DirectedResult)

        network = jnwb.directed_network(
            signals, method="granger", order=2, fdr=True, n_surrogates=200, rng=0,
            signal_class="lfp",
        )
        assert network["matrix"].shape == (3, 3)
        assert "labels" in network and len(network["labels"]) == 3

        z = rng.normal(size=2000)
        x_drv, y_drv = np.zeros(2000), np.zeros(2000)
        x_drv[1:] = 0.6 * z[:-1] + rng.normal(size=1999)
        y_drv[3:] = 0.6 * z[:-3] + rng.normal(size=1997)
        pairwise = jnwb.granger(x_drv, y_drv, order="auto", max_lag=20, signal_class="lfp")
        given_z = jnwb.granger(x_drv, y_drv, order="auto", max_lag=20, Z=z, signal_class="lfp")
        assert pairwise.p_x_to_y < 0.05 < given_z.p_x_to_y, (pairwise.p_x_to_y, given_z.p_x_to_y)

        significant = (network["q_matrix"] < 0.05).astype(float)
        topo = jnwb.network_topology(significant, threshold=0.5)
        assert "in_degrees" in topo and "out_degrees" in topo
        # Thresholding the raw non-negative Granger matrix at 0 kept every edge (density 1).
        a, b = network["labels"].index("A"), network["labels"].index("B")
        assert significant[a, b] == 1.0, "the true A -> B edge was not kept"
        assert topo["density"] < 1.0

        spk1 = np.array([0.01, 0.05, 0.12])
        spk2 = np.array([0.02, 0.06, 0.15])
        mi = jnwb.spike_mutual_information(
            spk1, spk2, time_window_s=(0.0, 0.5), bin_ms=10.0,
        )
        assert mi >= 0.0

    def test_common_mistakes_psi_narrowband_receipt(self):
        rng = np.random.default_rng(42)
        fs = 1000.0
        t = np.arange(2000) / fs
        x = np.sin(2 * np.pi * 20 * t)
        y = np.roll(x, int(0.01 * fs))
        psi_narrow = jnwb.phase_slope_index(
            x, y, fs=fs, bands_hz=(18.0, 24.0), n_surrogates=50, rng=0, signal_class="lfp",
        )
        noise_x = rng.normal(size=2000)
        noise_y = np.roll(noise_x, int(0.01 * fs)) + 0.3 * rng.normal(size=2000)
        psi_broad = jnwb.phase_slope_index(
            noise_x, noise_y, fs=fs, bands_hz=(15.0, 30.0), n_surrogates=50, rng=0, signal_class="lfp",
        )
        assert psi_narrow.per_band["band"]["n_freq_bins"] == 1
        assert np.isnan(psi_narrow.net)
        assert np.isnan(psi_narrow.per_band["band"]["z"])
        assert psi_broad.net > 0.5
        assert psi_broad.per_band["band"]["z"] > 5.0

    def test_doc09_decoding_and_viz(self, rng, tmp_path):
        X = rng.normal(size=(20, 5))
        y = np.repeat([0, 1], 10)
        dec_res = jnwb.nested_cv_linear_svm(X, y, n_splits=2)
        assert "accuracy" in dec_res

        jnwb.setup_vector_graphics()
        fig, ax = plt.subplots()
        ax.plot([0, 1, 2], [10, 20, 15])
        jnwb.apply_tight_auto_axis(ax, x_span=(0, 2), y_margin=0.1)

        out_suite = tmp_path / "fig_suite"
        jnwb.save_figure_suite([fig], output_dir=out_suite, basename="test_fig", formats=["png"])
        assert (out_suite / "test_fig_page1.png").exists()
        plt.close(fig)

    def test_doc_quickstart_tour_runs_as_the_page_writes_it(self, tmp_path, monkeypatch):
        """Executes the quickstart page's own Python blocks in order, in one namespace.

        The page seeds one generator in its first step and every later step draws from it, so
        the arrays of the PSI and jRSA steps depend on the draws before them. A fixture that
        seeds its own generator tests other arrays than the page shows.
        """
        monkeypatch.chdir(tmp_path)
        blocks = _quickstart_blocks()
        assert len(blocks) >= 7, f"only {len(blocks)} Python blocks on the quickstart page"
        namespace = {"__name__": "__quickstart_page__"}
        for block in blocks:
            exec(compile(block, "docs/quickstart.md", "exec"), namespace)  # noqa: S102

        psi = namespace["psi"]
        assert isinstance(psi, jnwb.DirectedResult)
        assert psi.p_x_to_y is not None
        assert psi.params["n_segments"] == 19, "the page's comment states 19 segments"

        jrsa_res = namespace["jrsa_res"]
        # Two-sided, B = 100 permutations: 2 * (1 + 0) / (100 + 1). The observed alignment is the largest.
        np.testing.assert_allclose(float(jrsa_res.p), 2 / 101, rtol=1e-12)
        assert jrsa_res.parameters["permutations"] == 100

    def test_doc04_blocks_run_in_order(self):
        """Execute all Python blocks on docs/04_spectral_analysis_and_tfr.md sequentially."""
        doc04 = Path(__file__).resolve().parents[1] / "docs" / "04_spectral_analysis_and_tfr.md"
        blocks = _PYTHON_BLOCK.findall(doc04.read_text(encoding="utf-8"))
        assert len(blocks) >= 6, f"only {len(blocks)} Python blocks on doc04"
        namespace = {"__name__": "__doc04_page__"}
        for block in blocks:
            exec(compile(block, "docs/04_spectral_analysis_and_tfr.md", "exec"), namespace)  # noqa: S102
        assert "beta_lfp" in namespace and "clean_lfp" in namespace
        assert "csd" in namespace and "fit_res" in namespace
        assert namespace["beta_lfp"].shape == namespace["lfp_trace"].shape
        assert namespace["clean_lfp"].shape == namespace["lfp_trace"].shape
        assert np.all(np.isfinite(namespace["csd"]))
        assert namespace["fit_res"].accepted
