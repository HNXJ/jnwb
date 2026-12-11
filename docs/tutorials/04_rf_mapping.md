# Tutorial 04: Receptive Field Mapping

Runs `examples/tutorials/04_rf_mapping.py` on a synthetic NWB file (`nwb.trials` + `SpikeTrainsCSR.from_nwb`), maps 2D spatial receptive fields with `jnwb.map_rf_spikes`, fits a rotated 2D Gaussian with Gauss-Newton standard errors, and evaluates stimulus overlap via `jnwb.rf_overlap`.

Run the executable tutorial:

```bash
python examples/tutorials/04_rf_mapping.py
```

`examples/` ships in neither the wheel nor the sdist, so this line needs a [clone](../install.md#source-checkout), not `pip install jnwb`.

## The figure

![Spatial RF map and fitted 2D Gaussian](../assets/figures/fig38_rf_map.png#only-light)
![Spatial RF map and fitted 2D Gaussian](../assets/figures/fig38_rf_map.dark.png#only-dark)

*Synthetic data: 2D spatial receptive-field map with fitted 1σ (dotted) and 2σ (solid) elliptical Gaussian contours (A) and fitted 2D Gaussian surface (B).*

## Source

The page below is included from the tutorial script; edit the script, not this block.

```python
--8<-- "examples/tutorials/04_rf_mapping.py"
```
