# Integrated QC, PAC Comodulogram, and Directed Connectivity

Runnable script: [`examples/tutorials/06_integrated_qc_pac_connectivity.py`](https://github.com/HNXJ/jnwb/blob/main/examples/tutorials/06_integrated_qc_pac_connectivity.py).

This end-to-end example chains seven stages on deterministic synthetic data with no external downloads:

1. Ingest a 4-channel continuous array into a verified NWB 2.0 file with `jnwb.devour.from_arrays`.
2. Validate container structure with `jnwb.validate_nwb` and screen bad channels with `jnwb.assess_channel_quality`.
3. Mask transient artifacts with `jnwb.repair_lfp_trials(..., action="mask")` before spectral analysis.
4. Compute a 2-D comodulogram using automatic AM sideband sizing (`jnwb.comodulogram(..., amp_bw_hz=None)`).
5. Match trials across power-confounded conditions with `jnwb.stratify_trials_by_power`.
6. Check directed lag asymmetry against SNR-driven reversal with `jnwb.granger_time_reversed`.
7. Capture reproducible parameters and seed in `jnwb.ExecutionRecord`.

```bash
python examples/tutorials/06_integrated_qc_pac_connectivity.py
```

`examples/` ships in neither the wheel nor the sdist, so this line needs a [clone](../install.md#source-checkout), not `pip install jnwb`.

## Artifact masking and directed connectivity

![Directed connectivity](../assets/figures/fig09_directed_connectivity.png#only-light)
![Directed connectivity](../assets/figures/fig09_directed_connectivity.dark.png#only-dark)

*Synthetic data: directed lag coupling with `granger` and `phase_slope_index`, paired with channel QC, artifact masking, comodulogram analysis, and time-reversed Granger in the script below.*

## Source

The page below is included from the tutorial script; edit the script, not this block.

```python
--8<-- "examples/tutorials/06_integrated_qc_pac_connectivity.py"
```
