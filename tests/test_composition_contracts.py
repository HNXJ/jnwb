"""Red-first tests for Wave 4 scientific composition contracts in _declarations and ontology."""
from __future__ import annotations

import inspect
import json

import numpy as np
import pytest


def test_declarations_carry_composition_contract_fields_and_match_live_signatures() -> None:
    """Every Declaration resolves to a live callable and names valid mask/grouping/provenance fields."""
    import jnwb
    from jnwb import _declarations

    sample = next(iter(_declarations.DECLARATIONS.values()))
    assert hasattr(sample, "axes")
    assert hasattr(sample, "mask_param")
    assert hasattr(sample, "provenance_fields")
    assert hasattr(sample, "grouping_param")

    required_contract_keys = {
        "jnwb.channel_qc.assess_channel_quality",
        "jnwb.spectral._reference.common_average_reference",
        "jnwb.spectral._reference.common_median_reference",
        "jnwb.spectral._reference.bipolar_reference",
        "jnwb.spectral._reference.laplacian_reference",
        "jnwb.artifact_repair.repair_lfp_trials",
        "jnwb.artifact_repair.detect_band_outliers",
        "jnwb.artifact_repair.repair_band_artifacts",
        "jnwb.laminar_curation.evoked_csd_sink",
        "jnwb.laminar._vflip_aperiodic.vflip_aperiodic_gi",
        "jnwb.laminar._vflip_aperiodic.vflip_aperiodic_gi_from_lfp",
        "jnwb.statistics._laminar_contrast.pooled_laminar_contrast",
        "jnwb.permutation.trial_block_permutation",
        "jnwb.permutation.build_permutation_plan",
        "jnwb.permutation.permute_labels",
    }
    assert required_contract_keys <= set(_declarations.DECLARATIONS)

    for key, decl in _declarations.DECLARATIONS.items():
        if key.startswith("jnwb.analyzers."):
            _, _, rest = key.partition("jnwb.analyzers.")
            cls_name, _, method_name = rest.partition(".")
            fn = getattr(getattr(jnwb.analyzers, cls_name), method_name)
        else:
            _, _, attr = key.rpartition(".")
            fn = getattr(jnwb, attr, None)
            if fn is None:
                mod_name, _, attr = key.rpartition(".")
                import importlib
                fn = getattr(importlib.import_module(mod_name), attr)
        sig = inspect.signature(fn)
        if decl.mask_param:
            for p in [x.strip() for x in decl.mask_param.split(",")]:
                assert p in sig.parameters, f"{key} declares missing mask_param {p!r}"
        if decl.grouping_param:
            for p in [x.strip() for x in decl.grouping_param.split(",")]:
                assert p in sig.parameters, f"{key} declares missing grouping_param {p!r}"


def test_question_and_provenance_composition_fields_round_trip_and_type_check() -> None:
    """Question and Provenance carry mask/repair/grouping fields without breaking preflight."""
    import jnwb
    from jnwb import ontology as O

    q = O.Question(
        hypothesis="opposing laminar gradients exist after QC",
        signals=["lfp"],
        contrast="superficial vs deep",
        inference_unit="probe",
        signal_units={"lfp": "V"},
        channel_mask_policy="exclude assess_channel_quality bad_mask",
        repair_policy="action='mask' with per-condition donor_mask",
        grouping_structure="trials nested in session",
    )
    d = q.to_dict()
    assert d["channel_mask_policy"] == "exclude assess_channel_quality bad_mask"
    assert d["repair_policy"] == "action='mask' with per-condition donor_mask"
    assert d["grouping_structure"] == "trials nested in session"
    assert O.Question(**json.loads(json.dumps(d))) == q

    pf = jnwb.preflight(q)
    assert pf.outcome == "supported"

    for bad_field in ("channel_mask_policy", "repair_policy", "grouping_structure"):
        bad_q = O.Question(
            hypothesis="h",
            signals=["lfp"],
            contrast="c",
            inference_unit="probe",
            signal_units={"lfp": "V"},
            **{bad_field: 123},
        )
        with pytest.raises(TypeError, match=bad_field):
            jnwb.preflight(bad_q)

    prov = O.Provenance(
        software_version=jnwb.__version__,
        backend="numpy",
        repair_provenance={"action": "mask", "n_flagged_cells": 4},
        mask_summary={"n_bad": 1, "bad_indices": [3]},
    )
    pd_dict = prov.to_dict()
    assert pd_dict["repair_provenance"] == {"action": "mask", "n_flagged_cells": 4}
    assert pd_dict["mask_summary"] == {"n_bad": 1, "bad_indices": [3]}


def test_end_to_end_mask_repair_and_provenance_composition() -> None:
    """QC mask -> CMR -> vflip_aperiodic_gi_from_lfp and grouped repair propagate into Provenance."""
    import jnwb
    from jnwb import _declarations
    from jnwb.ontology import Provenance

    rng = np.random.default_rng(202)
    lfp = rng.normal(0.0, 1e-4, size=(12, 2000))
    lfp[2, :] = 0.0  # flatline bad contact

    qc = jnwb.assess_channel_quality(lfp, fs=1000.0)
    assert qc.bad_mask[2]
    for f in _declarations.DECLARATIONS["jnwb.channel_qc.assess_channel_quality"].provenance_fields:
        assert hasattr(qc, f)

    cmr = jnwb.common_median_reference(lfp, bad_channel_mask=qc.bad_mask, mask_bad_output=False)
    res = jnwb.vflip_aperiodic_gi_from_lfp(
        cmr, fs=1000.0, bad_channel_mask=qc.bad_mask, n_permutations=49, rng=202
    )
    for f in _declarations.DECLARATIONS["jnwb.laminar._vflip_aperiodic.vflip_aperiodic_gi_from_lfp"].provenance_fields:
        assert hasattr(res, f)

    seg = rng.normal(0.0, 0.2, size=(12, 6, 40))
    seg[6:] += 20.0
    seg[0, :, 10] = 400.0
    groups = np.array([0] * 6 + [1] * 6)
    donor_mask = np.array([True] * 4 + [False] * 2 + [True] * 4 + [False] * 2)
    _, _, diag = jnwb.repair_lfp_trials(
        seg, z_thresh=5.0, groups=groups, donor_mask=donor_mask, action="mask"
    )
    for f in _declarations.DECLARATIONS["jnwb.artifact_repair.repair_lfp_trials"].provenance_fields:
        assert f in diag

    prov = Provenance(
        software_version=jnwb.__version__,
        backend="numpy",
        repair_provenance={"action": diag["action"], "n_flagged_cells": diag["n_flagged_cells"]},
        mask_summary={"n_bad": qc.n_bad, "n_bad_vflip": res.n_bad_channels},
    )
    assert prov.mask_summary["n_bad"] == prov.mask_summary["n_bad_vflip"]
