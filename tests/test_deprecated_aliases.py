"""The removed mutual-information aliases are in no export; their replacement estimators carry information."""

import numpy as np
import pytest

import jnwb

WINDOW = (0.0, 20.0)


def _spike_trains():
    """Two trains that share occupied bins, with repeats so per-bin counts reach 2."""
    rng = np.random.default_rng(4)
    centres = (np.arange(2000) + 0.5) * 0.010
    occupied = centres[rng.random(2000) < 0.3]
    s1 = np.sort(np.concatenate([occupied, occupied[:50]]))
    s2 = centres[(rng.random(2000) < 0.3) | np.isin(centres, occupied)]
    return s1, s2


@pytest.mark.parametrize("estimator", ["binary_occupancy", "spike_count"])
def test_the_replacement_estimators_carry_information(estimator):
    s1, s2 = _spike_trains()
    replacement = jnwb.spike_mutual_information(
        s1, s2, time_window_s=WINDOW, bin_size_ms=10.0, estimator=estimator)
    assert replacement > 0, "fixture must carry mutual information"


def test_the_spike_estimator_is_the_only_mutual_information_name_reached():
    reached = [name for name in dir(jnwb) if name.endswith("mutual_information")]
    assert reached == ["spike_mutual_information"], reached
    exported = [name for name in jnwb.__all__ if name.endswith("mutual_information")]
    assert exported == ["spike_mutual_information"], exported
    connected = [name for name in dir(jnwb.connectivity) if name.endswith("mutual_information")]
    assert connected == ["spike_mutual_information"], connected


OLD_DEFAULT_BANDS = {"Theta(4-8Hz)": (4, 8), "Alpha(8-14Hz)": (8, 14), "Beta(14-30Hz)": (14, 30),
                     "Gamma(Low,30-50Hz)": (30, 50), "Gamma(High,50-80Hz)": (50, 80)}

KEPT = r"removed once no known consumer imports it"

REMOVED_PALETTE = ["MADELANE_VIOLET", "MADELANE_WHITE", "MADELANE_GRAY", "MADELANE_TEAL",
                   "MADELANE_ORANGE"]


def _only_deprecations(record):
    return [w for w in record if issubclass(w.category, DeprecationWarning)]


@pytest.fixture(scope="module")
def nwb_path(tmp_path_factory):
    from jnwb.testing.nwb_fixtures import write_synth_nwb

    path = tmp_path_factory.mktemp("deprecations") / "base.nwb"
    write_synth_nwb(str(path))
    return path


class TestRemovedIn0218:
    def test_legacy_viz_bands_is_gone_from_the_class_and_instances(self):
        from jnwb.analyzers import TFRAnalyzer

        with pytest.raises(AttributeError, match="LEGACY_VIZ_BANDS"):
            TFRAnalyzer.LEGACY_VIZ_BANDS
        with pytest.raises(AttributeError, match="LEGACY_VIZ_BANDS"):
            TFRAnalyzer().LEGACY_VIZ_BANDS
        assert "LEGACY_VIZ_BANDS" not in dir(TFRAnalyzer)

    def test_the_canonical_table_stays_and_does_not_warn(self):
        import warnings
        from jnwb.analyzers import TFRAnalyzer
        from jnwb.spectral import CANONICAL_BANDS

        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            assert set(CANONICAL_BANDS) >= {"theta", "alpha", "beta", "low_gamma", "high_gamma"}
            tfr = np.ones((1, 4, 2))
            freqs = np.array([5.0, 10.0, 20.0, 40.0])
            TFRAnalyzer.extract_band(tfr, "alpha", freqs_hz=freqs)
        assert not _only_deprecations(record)

    def test_alpha_fdr_is_gone_and_alpha_stays(self):
        from jnwb.statistics import StatisticalAnalysis

        with pytest.raises(AttributeError, match="ALPHA_FDR"):
            StatisticalAnalysis.ALPHA_FDR
        assert StatisticalAnalysis.ALPHA == 0.05

    @pytest.mark.parametrize("name", REMOVED_PALETTE)
    def test_each_unused_palette_member_is_gone(self, name):
        import jnwb.visual_qc as visual_qc

        with pytest.raises(AttributeError, match=name):
            getattr(visual_qc, name)
        with pytest.raises(ImportError):
            exec(f"from jnwb.visual_qc import {name}", {})
        assert name not in dir(visual_qc)
        assert name not in visual_qc.__all__

    def test_the_colour_in_use_stays_and_star_import_binds_no_removed_member(self):
        import warnings

        namespace = {}
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            exec("from jnwb.visual_qc import *", namespace)
        assert not _only_deprecations(record)
        assert namespace["MADELANE_GOLD"] == "#CFB87C"
        assert not set(REMOVED_PALETTE) & set(namespace)


class TestNwbReadIoModeRemoved:
    @pytest.mark.parametrize("mode", ["r", None])
    def test_mode_keyword_raises_type_error(self, nwb_path, mode):
        from jnwb.nwb_io import nwb_read_io

        with pytest.raises(TypeError, match=r"mode was removed in 0\.2\.18"):
            nwb_read_io(str(nwb_path), mode=mode)

    def test_read_nwb_forwarding_mode_raises_type_error(self, nwb_path):
        from jnwb.nwb_io import read_nwb

        with pytest.raises(TypeError, match=r"mode was removed in 0\.2\.18"):
            read_nwb(str(nwb_path), mode="r")

    @pytest.mark.parametrize("mode", ["r", "w", "a", "r+", "w-", "x"])
    @pytest.mark.parametrize("as_keyword", [False, True])
    def test_a_mode_is_refused_before_the_file_opens(self, nwb_path, tmp_path, mode, as_keyword):
        """The proxy to avoid is the raise alone: a refusal after `NWBHDF5IO` opened the file
        in "w" would already have truncated it, so the file's bytes are compared across the
        call. A positional mode would otherwise land in `allow_missing`."""
        from jnwb.nwb_io import nwb_read_io

        path = tmp_path / "target.nwb"
        path.write_bytes(nwb_path.read_bytes())
        before = path.read_bytes()
        call = (lambda: nwb_read_io(str(path), mode=mode)) if as_keyword else (
            lambda: nwb_read_io(str(path), mode))
        with pytest.raises(TypeError, match=r"pynwb\.NWBHDF5IO"):
            with call():
                pass  # pragma: no cover - the raise happens before the body
        assert path.read_bytes() == before

    @pytest.mark.parametrize("waiver", [("session_description",), "session_description"])
    def test_allow_missing_still_works_positionally(self, nwb_path, tmp_path, waiver):
        """On a file that lacks the field, so an ignored second argument would fail the read."""
        import h5py
        from jnwb.nwb_io import nwb_read_io

        path = tmp_path / "no_description.nwb"
        path.write_bytes(nwb_path.read_bytes())
        with h5py.File(path, "a") as handle:
            del handle["session_description"]
        with nwb_read_io(str(path), waiver) as io:
            assert io.read().jnwb_waived_requirements == ("session_description",)

    def test_reading_without_mode_does_not_warn(self, nwb_path):
        import warnings
        from jnwb.nwb_io import nwb_read_io, read_nwb

        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            with nwb_read_io(str(nwb_path)) as io:
                io.read()
            read_nwb(str(nwb_path))
        assert not _only_deprecations(record)


class TestDefaultBandsKept:
    def test_module_attribute_warns_and_returns_the_old_table(self):
        import jnwb.artifact_repair as artifact_repair

        with pytest.warns(DeprecationWarning, match="DEFAULT_BANDS") as record:
            value = artifact_repair.DEFAULT_BANDS
        assert value == OLD_DEFAULT_BANDS
        message = str(_only_deprecations(record)[0].message)
        assert "no replacement" in message
        assert "no known consumer imports it" in message
        assert "0.2.18" not in message
        assert _only_deprecations(record)[0].filename == __file__

    def test_from_import_warns(self):
        with pytest.warns(DeprecationWarning, match=KEPT):
            from jnwb.artifact_repair import DEFAULT_BANDS
        assert DEFAULT_BANDS == OLD_DEFAULT_BANDS

    def test_the_default_band_ranges_are_the_old_table_and_do_not_warn(self):
        import warnings
        import jnwb.artifact_repair as artifact_repair

        rng = np.random.default_rng(1)
        freqs = np.arange(3.0, 101.0, 2.0)
        power = 5.0 + rng.normal(0.0, 0.3, size=(20, 2, freqs.size, 30))
        power[3, :, (freqs >= 8) & (freqs < 14), 15] += 30.0
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            by_default, frac_default = artifact_repair.repair_band_artifacts(power, freqs)
        assert not _only_deprecations(record)
        explicit, frac_explicit = artifact_repair.repair_band_artifacts(
            power, freqs, band_ranges=OLD_DEFAULT_BANDS)
        assert list(frac_default) == list(OLD_DEFAULT_BANDS)
        assert frac_default == frac_explicit
        assert frac_default["Alpha(8-14Hz)"] > 0, "fixture must flag the Alpha spike"
        np.testing.assert_array_equal(by_default, explicit)

    def test_an_unknown_attribute_still_raises(self):
        import jnwb.artifact_repair as artifact_repair

        with pytest.raises(AttributeError, match="NO_SUCH_NAME"):
            artifact_repair.NO_SUCH_NAME

    def test_star_import_still_binds_it(self):
        import warnings

        namespace = {}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            exec("from jnwb.artifact_repair import *", namespace)
        assert namespace["DEFAULT_BANDS"] == OLD_DEFAULT_BANDS
        assert "repair_band_artifacts" in namespace

    def test_dir_lists_it(self):
        import jnwb.artifact_repair as artifact_repair

        assert "DEFAULT_BANDS" in dir(artifact_repair)

    def test_an_in_place_edit_still_changes_the_default(self):
        """Before the deprecation the name was the default's own dict, so an edit to it changed
        what band_ranges=None reads. A copy would keep the values and lose that."""
        import jnwb.artifact_repair as artifact_repair

        rng = np.random.default_rng(2)
        freqs = np.arange(3.0, 101.0, 2.0)
        power = 5.0 + rng.normal(0.0, 0.3, size=(10, 1, freqs.size, 20))
        with pytest.warns(DeprecationWarning, match="DEFAULT_BANDS"):
            table = artifact_repair.DEFAULT_BANDS
        table["Probe(90-100Hz)"] = (90, 100)
        try:
            _, frac = artifact_repair.repair_band_artifacts(power, freqs)
        finally:
            del table["Probe(90-100Hz)"]
        assert "Probe(90-100Hz)" in frac
        _, frac_after = artifact_repair.repair_band_artifacts(power, freqs)
        assert list(frac_after) == list(OLD_DEFAULT_BANDS)


class TestTFRAnalyzerBandsDeprecated:
    def test_class_access_warns_and_returns_expected_table(self):
        from jnwb.analyzers import TFRAnalyzer
        from jnwb.spectral import CANONICAL_BANDS

        with pytest.warns(DeprecationWarning, match=r"TFRAnalyzer\.BANDS is deprecated.*0\.4\.0") as record:
            bands = TFRAnalyzer.BANDS
        assert _only_deprecations(record)[0].filename == __file__
        assert bands == {"delta": (1.0, 4.0), **CANONICAL_BANDS, "broadband": (1.0, 150.0)}

    def test_instance_access_warns_and_returns_expected_table(self):
        from jnwb.analyzers import TFRAnalyzer
        from jnwb.spectral import CANONICAL_BANDS

        analyzer = TFRAnalyzer()
        with pytest.warns(DeprecationWarning, match=r"TFRAnalyzer\.BANDS is deprecated.*CANONICAL_BANDS") as record:
            bands = analyzer.BANDS
        assert _only_deprecations(record)[0].filename == __file__
        assert bands == {"delta": (1.0, 4.0), **CANONICAL_BANDS, "broadband": (1.0, 150.0)}

    def test_returns_fresh_copy_each_access(self):
        from jnwb.analyzers import TFRAnalyzer

        with pytest.warns(DeprecationWarning):
            first = TFRAnalyzer.BANDS
        first["custom"] = (99.0, 100.0)
        with pytest.warns(DeprecationWarning):
            second = TFRAnalyzer.BANDS
        assert "custom" not in second
