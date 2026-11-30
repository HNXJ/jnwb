# vFLIP2 receipts: platform note, 0.2.17

The vFLIP2 receipts in `artifacts/evidence/0.2.13/` were regenerated for the 0.2.17 release on Linux, under the project venv `/home/hamm/.venvs/jnwb`. The frozen oracle `vflip2_oracle.json` was written on another platform and is kept byte-identical to its committed file (sha256 `2e95222cdcebc63618b892c75ce9423730bfaddc61ab13b86e027cdfb481a498`).

- Recomputing the oracle on this machine does not reproduce that file byte for byte. The difference is in float leaves only: 211600 differing leaves, all floats; largest absolute difference 2.1094e-15 (`/psd/s2/10/psd[25][26]`); largest relative difference 1.8375e-12 (`/control_oracle/psd/15/psd[30][148]`). `scripts/vflip2_recovery.py` refuses to overwrite a frozen oracle whose text differs, so the oracle was not rewritten.
- The recovery and nuisance receipts were regenerated with the committed oracle. Their payloads (every field except `provenance`) are identical to the committed receipts. Provenance changed in two places: the `jnwb` dependency hash, and the nuisance receipt's `recovery_sha256`.
- Headline numbers are unchanged: recovery 29 of 100 against a target of at least 90 (missed); matched null 24 of 100 against a target of at most 5 (missed).
