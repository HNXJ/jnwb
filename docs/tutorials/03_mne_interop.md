# MNE-Python Interoperability

Synthetic MNE `RawArray` inspection, bidirectional NWB conversion (`to_nwb` and lazy `from_nwb` with `first_samp` parity), direct analysis wrappers (`compute_psd`, `compute_tfr`, `detect_artifacts`), and explicit refusals for unapplied SSP projectors and non-volt channels.

Run the executable tutorial:

```bash
python examples/tutorials/03_mne_interop.py
```

`examples/` ships in neither the wheel nor the sdist, so this line needs a [clone](../install.md#source-checkout), not `pip install jnwb`.

## Source

The page below is included from the tutorial script; edit the script, not this block.

```python
--8<-- "examples/tutorials/03_mne_interop.py"
```
