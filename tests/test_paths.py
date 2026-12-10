"""Tests for jnwb.paths external-data root resolution and working-tree path resolution.

Tests explicit overrides, primary JNWB_* variables, precedence resolution, and path
composition.
"""
from __future__ import annotations

import sys
import warnings
import pytest
from pathlib import Path

import jnwb.paths as paths


@pytest.fixture(autouse=True)
def _clear_path_env_vars(monkeypatch):
    for var in (
        paths.ENV_NWB_DIR, paths.ENV_TFR_DIR, paths.ENV_META_DIR,
        paths.ENV_CONNDB_DIR, paths.ENV_ANALYSIS_DIR,
        paths.ENV_OUTPUTS_DIR, paths.ENV_ARTIFACTS_DIR,
    ):
        monkeypatch.delenv(var, raising=False)


class TestNoDefaultDataLocation:
    def test_defaults_are_none(self):
        assert paths.DEFAULT_NWB_DIR is None
        assert paths.DEFAULT_ANALYSIS_DIR is None

    def test_nwb_dir_raises_when_unconfigured(self):
        with pytest.raises(FileNotFoundError, match=paths.ENV_NWB_DIR):
            paths.nwb_dir()

    def test_analysis_dir_raises_when_unconfigured(self):
        with pytest.raises(FileNotFoundError, match=paths.ENV_ANALYSIS_DIR):
            paths.analysis_dir()

    def test_tfr_meta_conndb_dir_raise_when_unconfigured(self):
        with pytest.raises(FileNotFoundError):
            paths.tfr_dir()
        with pytest.raises(FileNotFoundError):
            paths.meta_dir()
        with pytest.raises(FileNotFoundError):
            paths.conndb_dir()


class TestOverrideAndEnvVarPrecedence:
    def test_explicit_override_wins_even_with_no_env_var(self):
        assert paths.nwb_dir(override="X:/custom") == Path("X:/custom")

    def test_primary_env_var_used_when_no_override(self, monkeypatch):
        monkeypatch.setenv(paths.ENV_NWB_DIR, "Y:/from_env")
        assert paths.nwb_dir() == Path("Y:/from_env")

    def test_override_wins_over_primary_env_var(self, monkeypatch):
        monkeypatch.setenv(paths.ENV_NWB_DIR, "Y:/from_env")
        assert paths.nwb_dir(override="X:/custom") == Path("X:/custom")

    def test_legacy_omission_env_var_is_ignored(self, monkeypatch):
        """The OMISSION_* names were removed in 0.2.13: only JNWB_* is read, and silently."""
        with pytest.raises(FileNotFoundError) as unset:
            paths.nwb_dir()
        monkeypatch.setenv("OMISSION_NWB_DIR", "Z:/legacy")
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            with pytest.raises(FileNotFoundError) as legacy:
                paths.nwb_dir()
        assert str(legacy.value) == str(unset.value)
        assert record == []

    def test_primary_analysis_dir_subtrees_follow_env_var(self, monkeypatch):
        monkeypatch.setenv(paths.ENV_ANALYSIS_DIR, "Z:/synthetic_data")
        assert paths.tfr_dir() == Path("Z:/synthetic_data") / paths.TFR_SUBDIR
        assert paths.meta_dir() == Path("Z:/synthetic_data") / paths.META_SUBDIR
        assert paths.conndb_dir() == Path("Z:/synthetic_data") / paths.CONNDB_SUBDIR

    @pytest.mark.parametrize("fn, primary", [
        ("tfr_dir", "ENV_TFR_DIR"),
        ("meta_dir", "ENV_META_DIR"),
        ("conndb_dir", "ENV_CONNDB_DIR"),
    ])
    def test_subtree_override_wins_over_its_env_var(self, monkeypatch, fn, primary):
        monkeypatch.setenv(getattr(paths, primary), "Y:/from_env")
        assert getattr(paths, fn)(override="X:/custom") == Path("X:/custom")

    @pytest.mark.parametrize("fn, primary", [
        ("tfr_dir", "ENV_TFR_DIR"),
        ("meta_dir", "ENV_META_DIR"),
        ("conndb_dir", "ENV_CONNDB_DIR"),
    ])
    def test_subtree_env_var_wins_over_analysis_dir(self, monkeypatch, fn, primary):
        monkeypatch.setenv(paths.ENV_ANALYSIS_DIR, "Z:/synthetic_data")
        monkeypatch.setenv(getattr(paths, primary), "Y:/primary")
        assert getattr(paths, fn)() == Path("Y:/primary")


class TestOutputsAndArtifacts:
    def test_default_fallback_to_process_cwd(self):
        assert paths.PACKAGE_ROOT.exists()
        assert paths.outputs_dir() == Path.cwd() / "outputs"
        assert paths.artifacts_dir() == Path.cwd() / "artifacts"
        assert paths.layer_masks_path() == Path.cwd() / "outputs" / "publication_visual_review" / "area_layer_tfr" / "layer_masks.json"

    def test_layer_masks_path_takes_a_subdir_of_the_outputs_directory(self, monkeypatch, tmp_path):
        """The folder was hardcoded to one corpus's layout; that layout stays the default."""
        monkeypatch.setenv(paths.ENV_OUTPUTS_DIR, str(tmp_path))
        assert paths.layer_masks_path("masks") == tmp_path / "masks" / "layer_masks.json"
        assert paths.layer_masks_path(subdir=Path("a", "b")) == tmp_path / "a" / "b" / "layer_masks.json"
        assert (paths.layer_masks_path()
                == tmp_path / "publication_visual_review" / "area_layer_tfr" / "layer_masks.json")

    @pytest.mark.parametrize("subdir, named", [
        ("", "empty"),
        (".", "empty"),
        pytest.param("C:x", "absolute", marks=pytest.mark.skipif(
            sys.platform != "win32", reason="a drive-relative path roots only on Windows")),
        (str(Path.cwd()), "absolute"),
        ("/masks", "absolute"),
        ("../masks", "'..'"),
        (Path("a", "..", "..", "b"), "'..'"),
    ])
    def test_layer_masks_path_refuses_a_subdir_outside_the_outputs_directory(
            self, monkeypatch, tmp_path, subdir, named):
        monkeypatch.setenv(paths.ENV_OUTPUTS_DIR, str(tmp_path))
        with pytest.raises(ValueError, match=named) as info:
            paths.layer_masks_path(subdir)
        assert "subdir" in str(info.value)

    def test_outputs_and_artifacts_independent_of_package_install_location(self, monkeypatch, tmp_path):
        """Simulate jnwb installed under site-packages and verify outputs/artifacts resolve to consumer cwd."""
        simulated_site_packages = tmp_path / "site-packages" / "jnwb"
        simulated_site_packages.mkdir(parents=True)
        monkeypatch.setattr(paths, "PACKAGE_ROOT", simulated_site_packages.parent)
        monkeypatch.setattr(paths, "__file__", str(simulated_site_packages / "paths.py"))

        consumer_project_dir = tmp_path / "consumer_project"
        consumer_project_dir.mkdir()
        monkeypatch.setattr(Path, "cwd", lambda: consumer_project_dir)

        out = paths.outputs_dir("experiment_a", "summary.csv")
        art = paths.artifacts_dir("evidence.json")

        assert out == consumer_project_dir / "outputs" / "experiment_a" / "summary.csv"
        assert art == consumer_project_dir / "artifacts" / "evidence.json"
        assert "site-packages" not in str(out)
        assert "site-packages" not in str(art)

    def test_outputs_dir_override_parameter(self):
        assert paths.outputs_dir("subfolder", "table.csv", override="C:/custom_outputs") == Path("C:/custom_outputs/subfolder/table.csv")

    def test_artifacts_dir_override_parameter(self):
        assert paths.artifacts_dir("evidence.json", override="C:/custom_artifacts") == Path("C:/custom_artifacts/evidence.json")

    def test_outputs_and_artifacts_primary_env_vars(self, monkeypatch):
        monkeypatch.setenv(paths.ENV_OUTPUTS_DIR, "D:/my_project/outputs")
        monkeypatch.setenv(paths.ENV_ARTIFACTS_DIR, "D:/my_project/artifacts")
        assert paths.outputs_dir("run1") == Path("D:/my_project/outputs/run1")
        assert paths.artifacts_dir("log.txt") == Path("D:/my_project/artifacts/log.txt")
        # Explicit override still takes precedence over env var
        assert paths.outputs_dir("run1", override="E:/override") == Path("E:/override/run1")
        assert paths.artifacts_dir("log.txt", override="E:/override") == Path("E:/override/log.txt")

class TestDescribeNeverRaises:
    def test_describe_reports_unconfigured_without_raising(self):
        result = paths.describe()
        assert result["PACKAGE_ROOT"]["exists"] is True
        nwb_key = f"nwb_dir (${paths.ENV_NWB_DIR})"
        assert result[nwb_key]["configured"] is False
        assert result[nwb_key]["path"] is None

    def test_describe_reports_configured_when_env_var_set(self, monkeypatch):
        monkeypatch.setenv(paths.ENV_NWB_DIR, "Y:/from_env")
        result = paths.describe()
        nwb_key = f"nwb_dir (${paths.ENV_NWB_DIR})"
        assert result[nwb_key]["configured"] is True
        assert result[nwb_key]["path"] == str(Path("Y:/from_env"))


class TestPackageRootRename:
    """JNWB-007: REPO_ROOT was jnwb's own checkout under a name consumers read as theirs.

    It resolved from paths.py's own location, so in a consuming project it pointed at
    the jnwb checkout. The path was well-formed and simply named the wrong tree.
    In 0.2.0, the deprecated REPO_ROOT alias is removed completely in favor of PACKAGE_ROOT.
    """

    def test_package_root_is_the_jnwb_package_parent(self):
        assert paths.PACKAGE_ROOT == Path(paths.__file__).resolve().parent.parent
        assert (paths.PACKAGE_ROOT / "jnwb" / "paths.py").exists()

    def test_repo_root_is_absent_and_raises_attribute_error(self):
        """0.2.0 removal commitment: paths.REPO_ROOT must not exist."""
        assert not hasattr(paths, "REPO_ROOT")
        with pytest.raises(AttributeError):
            _ = paths.REPO_ROOT

    def test_package_root_does_not_warn(self):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            _ = paths.PACKAGE_ROOT
        assert [w for w in record if issubclass(w.category, DeprecationWarning)] == []

    def test_public_surface_advertises_package_root_only(self):
        assert "PACKAGE_ROOT" in paths.__all__
        assert "REPO_ROOT" not in paths.__all__

    def test_unknown_attribute_still_raises_attribute_error(self):
        """The module must raise AttributeError for non-existent attributes."""
        with pytest.raises(AttributeError):
            _ = paths.definitely_not_a_real_attribute

    def test_describe_reports_package_root_and_omits_repo_root(self):
        """describe() reports PACKAGE_ROOT and no longer contains the deprecated REPO_ROOT key."""
        result = paths.describe()
        assert "PACKAGE_ROOT" in result
        assert result["PACKAGE_ROOT"]["path"] == str(paths.PACKAGE_ROOT)
        assert "REPO_ROOT" not in result


class TestResolveNwbPath:
    """17-69: a session prefix names an existing file, or refuses naming every probe."""

    def test_default_probes_rec_then_plain(self, tmp_path):
        (tmp_path / "s1_rec.nwb").write_bytes(b"r")
        (tmp_path / "s1.nwb").write_bytes(b"p")
        assert paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path) == tmp_path / "s1_rec.nwb"

    def test_suffixes_are_probed_in_the_order_given(self, tmp_path):
        (tmp_path / "s1_rec.nwb").write_bytes(b"r")
        (tmp_path / "s1.nwb").write_bytes(b"p")
        found = paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path, suffixes=("", "_rec"))
        assert found == tmp_path / "s1.nwb"

    def test_a_custom_suffix_is_probed(self, tmp_path):
        (tmp_path / "s1_v2.nwb").write_bytes(b"v")
        found = paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path, suffixes=("_v2",))
        assert found == tmp_path / "s1_v2.nwb"

    def test_no_file_raises_naming_every_probe(self, tmp_path):
        with pytest.raises(FileNotFoundError) as exc:
            paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path)
        msg = str(exc.value)
        assert str(tmp_path / "s1_rec.nwb") in msg
        assert str(tmp_path / "s1.nwb") in msg

    def test_a_name_that_only_starts_with_a_probe_never_matches(self, tmp_path):
        (tmp_path / "s1_rec-old.nwb").write_bytes(b"x")
        (tmp_path / "s1.nwb.bak").write_bytes(b"x")
        assert (tmp_path / "s1_rec-old.nwb").exists() and (tmp_path / "s1.nwb.bak").exists()
        with pytest.raises(FileNotFoundError):
            paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path)

    def test_a_directory_named_as_a_probe_is_not_a_file(self, tmp_path):
        (tmp_path / "s1_rec.nwb").mkdir()
        (tmp_path / "s1.nwb").write_bytes(b"p")
        assert (tmp_path / "s1_rec.nwb").is_dir()
        assert paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path) == tmp_path / "s1.nwb"

    @pytest.mark.parametrize("suffixes", ["_ks2", b"_ks2"])
    def test_a_string_of_suffixes_is_refused(self, tmp_path, suffixes):
        """io-16: a bare string was iterated by character, probing s1_.nwb, s1k.nwb, ..."""
        (tmp_path / "s1_.nwb").write_bytes(b"x")
        with pytest.raises(TypeError, match="resolve_nwb_path: suffixes"):
            paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path, suffixes=suffixes)

    def test_no_suffixes_is_refused(self, tmp_path):
        """io-16: an empty tuple probed nothing and raised FileNotFoundError naming no path."""
        (tmp_path / "s1.nwb").write_bytes(b"p")
        with pytest.raises(ValueError, match="resolve_nwb_path: suffixes"):
            paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path, suffixes=())

    def test_three_suffixes_return_the_first_existing_file(self, tmp_path):
        """io-22: the guard leaves a longer probe order working."""
        (tmp_path / "s1_rec.nwb").write_bytes(b"r")
        (tmp_path / "s1.nwb").write_bytes(b"p")
        found = paths.resolve_nwb_path("s1", nwb_dir_override=tmp_path,
                                       suffixes=("_ks2", "_rec", ""))
        assert found == tmp_path / "s1_rec.nwb"


class TestSha256Groups:
    """17-67: a receipt fingerprints the groups a reader used, not the whole file."""

    @staticmethod
    def _nwb(path, spikes=(1.0, 2.0), labels=("a", "bb"), acquisition=(0, 1, 2)):
        import h5py
        with h5py.File(path, "w") as f:
            f.create_dataset("units/spike_times", data=list(spikes))
            f.create_dataset("units/labels", data=list(labels), dtype=h5py.string_dtype())
            f.create_dataset("acquisition/ts", data=list(acquisition))
        return path

    def test_identical_content_gives_the_same_digest(self, tmp_path):
        a = self._nwb(tmp_path / "a.nwb")
        b = self._nwb(tmp_path / "b.nwb")
        assert paths.sha256_groups(a, ["units"]) == paths.sha256_groups(b, ["units"])

    def test_a_dataset_inside_a_named_group_changes_the_digest(self, tmp_path):
        a = self._nwb(tmp_path / "a.nwb")
        b = self._nwb(tmp_path / "b.nwb", spikes=(1.0, 2.5))
        assert paths.sha256_file(a) != paths.sha256_file(b)
        assert paths.sha256_groups(a, ["units"]) != paths.sha256_groups(b, ["units"])

    def test_a_string_inside_a_named_group_changes_the_digest(self, tmp_path):
        a = self._nwb(tmp_path / "a.nwb")
        b = self._nwb(tmp_path / "b.nwb", labels=("a", "bc"))
        assert paths.sha256_groups(a, ["units"]) != paths.sha256_groups(b, ["units"])

    def test_a_dataset_outside_the_named_groups_does_not_change_the_digest(self, tmp_path):
        a = self._nwb(tmp_path / "a.nwb")
        b = self._nwb(tmp_path / "b.nwb", acquisition=(0, 1, 9))
        assert paths.sha256_file(a) != paths.sha256_file(b)
        assert paths.sha256_groups(a, ["units"]) == paths.sha256_groups(b, ["units"])

    def test_group_order_does_not_change_the_digest(self, tmp_path):
        a = self._nwb(tmp_path / "a.nwb")
        assert (paths.sha256_groups(a, ["units", "acquisition"])
                == paths.sha256_groups(a, ["acquisition", "units"]))

    def test_a_missing_group_raises_naming_it(self, tmp_path):
        a = self._nwb(tmp_path / "a.nwb")
        with pytest.raises(KeyError, match="stimulus"):
            paths.sha256_groups(a, ["units", "stimulus"])

    @pytest.mark.parametrize("bad_groups", ["units", b"units"])
    def test_bare_string_or_bytes_groups_raises_type_error(self, tmp_path, bad_groups):
        a = self._nwb(tmp_path / "a.nwb")
        with pytest.raises(TypeError, match="groups"):
            paths.sha256_groups(a, bad_groups)

    @pytest.mark.parametrize("bad_chunk", [0, -1, True, 1.5])
    def test_invalid_chunk_bytes_raises_value_error(self, tmp_path, bad_chunk):
        a = self._nwb(tmp_path / "a.nwb")
        with pytest.raises(ValueError, match="chunk_bytes"):
            paths.sha256_groups(a, ["units"], chunk_bytes=bad_chunk)


class TestNwbFingerprint:
    """19-21: content-addressed SHA-256 fingerprint across storage layouts and references."""

    @staticmethod
    def _make_rich_nwb(path, *, unit="volts", val_offset=0.0):
        import h5py
        import numpy as np

        with h5py.File(path, "w") as f:
            f.attrs["session_description"] = "test"
            acq = f.create_group("acquisition")
            ts = acq.create_group("lfp")
            ds = ts.create_dataset(
                "data", data=(np.arange(60, dtype=np.float64).reshape(20, 3) + val_offset)
            )
            ds.attrs["unit"] = unit
            ts.create_dataset("scalar", data=np.float64(3.25))
            ts.create_dataset("empty", shape=(0, 3), dtype=np.float64)
            units = f.create_group("units")
            units.create_dataset(
                "labels", data=["u0", "u1", "u2"], dtype=h5py.string_dtype()
            )
            units.create_dataset(
                "target_ref",
                data=np.array([ds.ref, h5py.Reference()], dtype=h5py.ref_dtype),
                dtype=h5py.ref_dtype,
            )
            ts.attrs["units_ref"] = units.ref
        return path

    def test_file_copy_and_structural_copy_preserve_fingerprint(self, tmp_path):
        import os
        import shutil
        import h5py
        import numpy as np

        src = self._make_rich_nwb(tmp_path / "src.nwb")
        copied = tmp_path / "copied.nwb"
        shutil.copy2(src, copied)
        os.utime(copied, (1_700_000_000, 1_700_000_000))

        repacked = tmp_path / "repacked.nwb"
        with h5py.File(src, "r") as s, h5py.File(repacked, "w") as d:
            for k, v in s.attrs.items():
                d.attrs[k] = v
            # Recreate in reverse order so HDF5 object addresses and refs differ from src
            units = d.create_group("units")
            units.create_dataset(
                "labels", data=s["units/labels"][:], dtype=h5py.string_dtype()
            )
            acq = d.create_group("acquisition")
            ts = acq.create_group("lfp")
            ts.create_dataset("empty", shape=(0, 3), dtype=np.float64)
            ts.create_dataset("scalar", data=s["acquisition/lfp/scalar"][()])
            ds = ts.create_dataset(
                "data", data=s["acquisition/lfp/data"][:], chunks=(5, 3), compression="gzip"
            )
            ds.attrs["unit"] = s["acquisition/lfp/data"].attrs["unit"]
            ts.attrs["units_ref"] = units.ref
            units.create_dataset(
                "target_ref",
                data=np.array([ds.ref, h5py.Reference()], dtype=h5py.ref_dtype),
                dtype=h5py.ref_dtype,
            )

        fp_src = paths.nwb_fingerprint(src)
        assert fp_src == paths.nwb_fingerprint(copied)
        assert fp_src == paths.nwb_fingerprint(repacked)

    def test_dataset_value_and_attribute_edits_change_fingerprint(self, tmp_path):
        base = self._make_rich_nwb(tmp_path / "base.nwb")
        val_edited = self._make_rich_nwb(tmp_path / "val.nwb", val_offset=1.0)
        attr_edited = self._make_rich_nwb(tmp_path / "attr.nwb", unit="millivolts")

        fp_base = paths.nwb_fingerprint(base)
        assert fp_base != paths.nwb_fingerprint(val_edited)
        assert fp_base != paths.nwb_fingerprint(attr_edited)

    @pytest.mark.parametrize("bad_groups", ["units", b"units"])
    def test_bare_string_groups_raises_type_error(self, tmp_path, bad_groups):
        base = self._make_rich_nwb(tmp_path / "base.nwb")
        with pytest.raises(TypeError, match="groups"):
            paths.nwb_fingerprint(base, groups=bad_groups)

    def test_chunked_digest_matches_whole_array_digest(self, tmp_path):
        base = self._make_rich_nwb(tmp_path / "base.nwb")
        fp_small = paths.nwb_fingerprint(base, chunk_bytes=64)
        fp_whole = paths.nwb_fingerprint(base, chunk_bytes=10**9)
        assert fp_small == fp_whole

        grp_small = paths.sha256_groups(base, ["acquisition", "units"], include_attrs=True, chunk_bytes=64)
        grp_whole = paths.sha256_groups(base, ["acquisition", "units"], include_attrs=True, chunk_bytes=10**9)
        assert grp_small == grp_whole

    def test_streaming_peak_memory_bounded_on_1gb_dataset(self, tmp_path):
        import tracemalloc
        import h5py

        big = tmp_path / "big_sparse.nwb"
        with h5py.File(big, "w") as f:
            f.create_dataset(
                "acquisition/big/data",
                shape=(134_217_728,),
                dtype="float64",
                chunks=(65536,),
                compression="gzip",
                fillvalue=0.0,
            )
        chunk_bytes = 4 * 1024 * 1024
        tracemalloc.start()
        try:
            fp = paths.nwb_fingerprint(big, chunk_bytes=chunk_bytes)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert len(fp) == 64
        assert peak < 4 * chunk_bytes, f"Peak memory {peak} exceeded {4 * chunk_bytes}"

    def test_exclude_groups_open_handle_root_attrs_and_region_ref(self, tmp_path):
        """F4: exclude_groups, open h5py.File handle, root attrs with groups, and RegionReference slices."""
        import h5py
        import numpy as np

        p1 = self._make_rich_nwb(tmp_path / "r1.nwb")
        p2 = self._make_rich_nwb(tmp_path / "r2.nwb")
        with h5py.File(p2, "r+") as f:
            f["acquisition/lfp/data"][0] = 999.0  # change raw acquisition only

        fp1 = paths.nwb_fingerprint(p1, exclude_groups=("acquisition",))
        fp2 = paths.nwb_fingerprint(p2, exclude_groups=("acquisition",))
        assert fp1 == fp2

        # Open handle stays open and matches path
        with h5py.File(p1, "r") as f:
            fp_open = paths.nwb_fingerprint(f, exclude_groups=("acquisition",))
            assert fp_open == fp1
            assert f.id.valid

        # groups=... preserves root attrs when include_attrs=True
        with h5py.File(p2, "r+") as f:
            f.attrs["session_note"] = "edited"
        assert paths.nwb_fingerprint(p1, groups=("units",)) != paths.nwb_fingerprint(p2, groups=("units",))

        # Distinct RegionReference slices produce distinct fingerprints
        reg_a = tmp_path / "reg_a.h5"
        reg_b = tmp_path / "reg_b.h5"
        for rp, sl in ((reg_a, slice(0, 2)), (reg_b, slice(2, 4))):
            with h5py.File(rp, "w") as f:
                ds = f.create_dataset("data", data=np.arange(10.0))
                ref = ds.regionref[sl]
                f.create_dataset("refs", data=np.array([ref], dtype=h5py.regionref_dtype))
        assert paths.nwb_fingerprint(reg_a) != paths.nwb_fingerprint(reg_b)


def test_open_hdf5_array_memmap_and_compressed_fallback(tmp_path):
    """F18: contiguous uncompressed HDF5 uses read-only np.memmap; chunked/compressed falls back to h5py."""
    import h5py
    import numpy as np
    from jnwb.nwb_io import open_hdf5_array

    p = tmp_path / "arrays.h5"
    arr_contig = np.arange(200, dtype=">f8").reshape(10, 20)
    arr_chunked = np.arange(200, dtype="float64").reshape(10, 20) * 2.0
    with h5py.File(p, "w") as f:
        ds_c = f.create_dataset("contig", data=arr_contig)
        ds_c.attrs["conversion"] = 1e-6
        ds_c.attrs["offset"] = 0.5
        f.create_dataset("chunked", data=arr_chunked, chunks=(5, 10), compression="gzip")

    with open_hdf5_array(p, "contig") as view:
        assert view.is_memmap is True
        assert isinstance(view.array, np.memmap)
        assert not view.array.flags.writeable
        np.testing.assert_array_equal(np.asarray(view.array), arr_contig)
        assert view.conversion == pytest.approx(1e-6)
        assert view.offset == pytest.approx(0.5)

    with open_hdf5_array(p, "chunked") as view_ch:
        assert view_ch.is_memmap is False
        np.testing.assert_array_equal(view_ch.array[:], arr_chunked)


def test_open_hdf5_array_handles_length_1_and_nonfinite_attrs(tmp_path):
    """21-00: open_hdf5_array squeezes length-1 attrs and guards non-finite conversion/offset."""
    import h5py
    import numpy as np
    from jnwb.nwb_io import open_hdf5_array

    p = tmp_path / "attrs_edge.h5"
    with h5py.File(p, "w") as f:
        ds_len1 = f.create_dataset("len1", data=np.arange(10, dtype="float64"))
        ds_len1.attrs["conversion"] = np.array([2.5], dtype=np.float64)
        ds_len1.attrs["offset"] = np.array([-1.0], dtype=np.float64)
        ds_nan = f.create_dataset("nan_attr", data=np.arange(10, dtype="float64"))
        ds_nan.attrs["conversion"] = np.float32(np.nan)
        ds_nan.attrs["offset"] = np.float32(np.inf)

    with pytest.warns(UserWarning):
        with open_hdf5_array(p, "len1") as v1:
            assert v1.conversion == pytest.approx(2.5)
            assert v1.offset == pytest.approx(-1.0)
    with pytest.warns(RuntimeWarning):
        with open_hdf5_array(p, "nan_attr") as v2:
            assert v2.conversion == pytest.approx(1.0)
            assert v2.offset == pytest.approx(0.0)

