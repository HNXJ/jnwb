# Tutorial 05: Plain NumPy Arrays (No NWB Required)

Runs `examples/tutorials/05_plain_arrays.py` without `pynwb` or an NWB file. Every analytical operation in `jnwb` accepts plain NumPy arrays, so the same workflow applies to LFP, EEG, MEG, firing-rate arrays, or generic trial-by-sample measurements: PSD and aperiodic fitting, power-matched trial stratification and phase-amplitude coupling, gain-invariant laminar profiling, spatial receptive-field mapping, and exact nonparametric statistics.

Run the executable tutorial:

```bash
python examples/tutorials/05_plain_arrays.py
```

`examples/` ships in neither the wheel nor the sdist, so this line needs a [clone](../install.md#source-checkout), not `pip install jnwb`.

## Spectral estimation on plain arrays

![Power spectrum and aperiodic fit](../assets/figures/fig04_psd_spectral_tilt.png#only-light)
![Power spectrum and aperiodic fit](../assets/figures/fig04_psd_spectral_tilt.dark.png#only-dark)

*Synthetic data: Welch power spectrum (`jnwb.compute_psd`) and log-log aperiodic fit (`jnwb.aperiodic_fit`) computed directly on plain NumPy arrays without an NWB container.*

## Source

The page below is included from the tutorial script; edit the script, not this block.

```python
--8<-- "examples/tutorials/05_plain_arrays.py"
```
