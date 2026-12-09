# jnwb 0.2.20 GDSS Independent Technical Challenge Receipt (`20-27`)

- **Baseline SHA:** `54250fb9`
- **Hardware:** `24` CPUs (`Linux x86_64`), `NVIDIA RTX A4000` (16 GiB), `Python 3.14.4`

## 1. Nine-Dimension Challenge Outcomes

| # | Dimension | Probe / Suite | Result & Evidence |
|---|---|---|---|
| 1 | Mathematical correctness | Constant & linear potential CSD (`atol=1e-10`), Gaussian sink (`ch=8.0`), `aggregate_to_db` `geomean`/negative refusals, unidirectional AR `granger` (`x->y=1.280 >> y->x=0.0007`) | **PASS** |
| 2 | Numerical stability & precision | `evoked_csd_sink` scale invariance (`1e-9..1e3`), flat-baseline `NaN` guard, `complex_tfr` CPU `complex64` vs `complex128` (`rel_err=3.56e-08 < 1e-5`) | **PASS** |
| 3 | Statistical assumptions & null controls | `SNR=0` 40 white-noise probes (`16` ch x `200` ms): `edge=0/40` (`edge_policy="interior"`), `global=40/40` (`min_sink_z=3.0` unadjusted across `14 x 110` bins) | **PASS** (negative control confirms unadjusted global threshold caveat) |
| 4 | CPU / CuPy / JAX GPU parity | `complex_tfr` CuPy CUDA (`rel_err=2.78e-07 < 1e-5`); `tests/test_execution_switch.py` (includes JAX JIT GPU parity, device warnings, fallback contract) | **PASS** |
| 5 | API consistency & backward compat | All `247` `jnwb.__all__` exports resolved (`vis` optional); `jnwb.devour.from_mne` delegation tested | **PASS** |
| 6 | Memory & streaming performance | `tests/test_mne_io.py` (`from_nwb(preload=False)` single HDF5 open) & `tests/test_mne_analysis.py` (`compute_tfr(..., streaming=True)` parity `rtol=1e-12`) | **PASS** |
| 7 | Documentation–implementation agreement | `TestTheDeviceDocumentationMatchesTheCode.test_the_install_page` caught removed device sentences in `docs/install.md` -> **repaired** in `docs/install.md`; `docs_form_gate.py` 12/12 PASS | **DEFECT FOUND & FIXED** |
| 8 | NWB, MNE & JaxFNE interop | `tests/test_mne_io.py`, `tests/test_mne_analysis.py`, `tests/test_jaxfne_bridge.py`, `tests/test_devour_mat_mne.py`, `tests/test_laminar_curation.py` | **276 passed, 6 skipped** (after `install.md` fix) |
| 9 | Verification & release integrity | `scripts/harness_gate.py` `22/22` PASS; `scripts/docs_build.py` strict MkDocs PASS | **PASS** |

## 2. Preserved Negative & Caveat Findings

1. **`evoked_csd_sink` `SNR=0` white-noise null (`40/40` global vs `0/40` edge):** Across 14 interior contacts and 110 post-stimulus time bins (`40..150 ms`), an unadjusted `min_sink_z=3.0` per-contact threshold triggers at least one exceedance in `40/40` pure-Gaussian-noise probes even though `edge_policy="interior"` eliminates shaft-end artifacts (`0/40`). This matches the documented caveat in `jnwb/laminar_curation.py` and `docs/laminar.md` §7.
2. **Contract-coupled docs test:** `tests/test_execution_switch.py::TestTheDeviceDocumentationMatchesTheCode` requires `docs/install.md` to retain the exact `"runs on an NVIDIA GPU in"` and `"have no GPU path"` sentences; removing them breaks the machine-checked docs-code sync test.
