# Independent Targeted Verification: JNWB `p5.2` (R1–R6, Parity, Protected-Diff)

1. **R1 (Negative linear-power input rejection & Layer 3 / estimand distinction): PASS**
   - `main.tex:124` (`main-03.png`, Table 2): `Negative linear-power input rejection, TFRAccumulator view guard`.
   - `fig1_architecture.png` (`main-03.png`) L3–L4 box: `Rejects negative linear-power inputs, non-monotonic clocks; 115 mutation checks`.
   - Zero `negative-dB` / `negative dB` matches in `main.tex` and `supplement.tex`.
   - §3.1 (`main.tex:205`) and Discussion (`main.tex:309`) explicitly state Layer 3 precondition guards detect certain invalid inputs/aggregation patterns while estimand declarations guide the intended choice between $D_{\mathrm{arith}}$ and $D_{\mathrm{geom}}$.

2. **R2 (Proposition 1 domain & impedance clarification): PASS**
   - `main.tex:237` (`main-08.png`) explicitly declares $P, Q \in \mathbb{R}_{>0}^{N \times K}$ on $\mathcal{F}_{\mathrm{norm}}$ and clarifies that frequency-independent impedance cancels under CLR whereas frequency-dependent impedance $Z_i(f) \propto f^{-\alpha_i}$ does not generally cancel because it does not lie in $\ker H$.

3. **R3 (Supplement S5 statistical inference qualifications): PASS**
   - `supplement.tex:261` (`supp-8.png`) explicitly states paired sign-flip validity relies on joint sign-exchangeability, exact enumeration guarantees exact computation of that reference distribution rather than unconditional validity, and inference is conditional on the fixed task battery.

4. **R4 (378 trials + 85-item audit & unaudited retention): PASS**
   - Introduction (`main.tex:95`): `across 378 randomized benchmark trials, supplemented by an 85-item blinded adjudication audit`.
   - §5.3 (`main.tex:303`) explicitly states only 73 original outputs (49 non-1.0 non-timeout + 24 sampled 1.0) alongside 12 planted corrupted controls received blinded adjudication, while remaining unaudited outputs (including 276 unaudited 1.0-scored outputs and timed-out missing-output trials) retain their original frozen oracle scores.

5. **R5 (§4.2 & Fig 4 caption Monte Carlo reference qualification): PASS**
   - §4.2 (`main.tex:281`) and Fig 4 caption (`main.tex:267`, `main-09.png`) explicitly qualify 84.5% (`[78.7%, 89.2%]`) as coverage against the Monte Carlo population reference $\tilde{z}_{\mathrm{pop},M} := T_{\mathrm{GI}}\!\left(\frac{1}{M}\sum_{m=1}^{M} P_m\right)$ ($M=100$, 84.4% 2-seed agreement), distinct from the exact population functional and from 53.5% (`[46.3%, 60.6%]`) coverage against planted $z_0$.

6. **R6 (Supplement Table S5 separation & column naming): PASS**
   - Rendered in `supp-4.png` (`supplement.tex:125-141`): cleanly separates `A. 95% Bootstrap Interval Coverage` (with `Evaluated (n)` = `1.000 (200)`) from `B. Disjoint Abstention (+/-1c Recovery)` (with `Retained Frac. (n_kept/n_abst)` = `0.695 (139/61)` and `0.520 (104/96)`).

7. **Numerical parity & `Table~S*` cross-references: PASS**
   - All `Table~S*` / `Figure~S*` / `Note~S5` references match compiled `supplement.pdf`, and values match frozen JSONs.

8. **Protected diff & host-path hygiene: PASS**
   - `git diff --stat 55286ff4 -- jnwb/ tests/ artifacts/process/frozen_validated.json artifacts/goal.md` empty (`PROTECTED_DIFF_EMPTY`).
   - Zero `/home/hamm` or `/mnt/` host paths across all 7 manuscript/package docs.

VERDICT: ACCEPT
