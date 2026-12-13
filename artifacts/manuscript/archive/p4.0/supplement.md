# Supplementary Information: JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)  
**Publication package:** `p4.0`

## S1. DANDI 000253 Confound Controls, Clock Metadata, and CSD Scaling

- `dandi000253_excerpt.nwb` (`7,999,167 B`, `sha256: 049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`).
- Schedule-only (`t mod 4`): `0.500`; Prestimulus: `0.607` (shuf) / `0.627` (seq); Evoked & Increment: `0.980`; Matched history (`prev_ori == 45°`, `n=75`): `0.580` pre vs. `0.980` evoked (`135° -> 135° = 0`); Within-trial swap null (`1,000` perms): `Δ = +0.373`, `p = 0.0010`.
- CSD $z$ ($\sigma = \texttt{smooth\_um}/\texttt{pitch\_um} = 1.25$): `z = 5.734` at both `40` and `80 µm` (`0.0` diff); unsmoothed `z = 7.457` at both (`0.0` diff, magnitude scales `4x`).

## S2. `vFLIP-GI` Five-Lineage Specificity, Oracle Decomposition, and Abstention

| Condition | `GI` ±1c vs. $z_0$ | `GI` ±1c vs. $z^*_{\mathrm{pop,GI}}$ | `Oracle-GI` ±1c vs. $z_0$ | Abstention Gate (`SNR=4`) | Coverage | ±1c vs. $z^*_{\mathrm{pop,GI}}$ | ±1c vs. $z_0$ |
|---|---:|---:|---:|---|---:|---:|---:|
| `SNR=1` rand. | `0.260` (`3.0c`) | `0.585` (`1.0c`) | `0.110` (`3.27c`) | All accepted | `1.000` | `0.690` | `0.205` |
| `SNR=2` rand. | `0.235` (`3.0c`) | `0.590` (`1.0c`) | `0.140` (`3.52c`) | $\hat{\sigma}_{\mathrm{boot}} \le \tau_{q75}$ | `0.755` | `0.709` | `0.192` |
| `SNR=4` rand. | `0.205` (`3.0c`) | `0.690` (`1.0c`) | `0.125` (`3.38c`) | $\hat{\sigma}_{\mathrm{boot}} \le \tau_{q50}$ | `0.530` | `0.717` | `0.189` |
| `SNR=8` rand. | `0.245` (`3.0c`) | `0.625` (`1.0c`) | `0.165` (`3.61c`) | 95% Boot CI Cov. | — | `0.825` | `0.470` |

## S3–S4. Exp. 1 & Exp. 2 Three-Construct Separation

Matches `blinded_adjudication_p3.json` and `blinded_adjudication_qualification_p4.json` (`12/12` controls `1.0`, `0` leaked tokens).
