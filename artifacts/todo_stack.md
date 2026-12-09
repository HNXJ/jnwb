# 0.2.20

Items run in the order listed. Items are deleted when done. 0.2.19's closure: `artifacts/rulings/2026-12-07.md`.

Scope (ruled 2026-12-07, `artifacts/rulings/2026-12-07.md`, R1–R10): architectural, `jnwb.mne` interoperability, package organization, and performance optimization release reconciling the 18 `release_plan.json` items. Wave 0 (rulings R1–R10, opening audit, stacks, `0.2.19` baseline receipt) closed at opening.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Up to three concurrent lanes (interoperability, numerical performance, scientific validation); a public signature, estimand, or skill change follows Hamm's approved `R1–R10` rulings; edits to `artifacts/process/frozen_validated.json` functions require R4 parity + independent re-verification.

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

## Wave 1: organization and repository form

Wave 1 complete (`20-04`, `20-05`, `17-134..141`, `17-135..137`).

## Wave 2: first-class jnwb.mne

Wave 2 complete (`20-06`, `20-07`, `20-08`, `20-09`).

## Wave 3: performance optimization

Wave 3 complete (`20-10`, `20-11`, `20-12`, `20-13`, `20-14`).

## Wave 4: scientific capabilities and dashboard cards

Wave 4 complete (`18-14`, `18-15`, `17-156`, `16-12`, `17-102`; `19-35..37` and `21-02` deferred to `0.2.21` per R8, `artifacts/roadmap.md`).

## Wave 5: docs, review and release qualification

Wave 5a complete (`17-151`, `17-162`, `17-129`).

## Wave 6: verification efficiency and contract consolidation

Wave 6 complete (`20-16`, `20-17`).

## Wave 7: MNE-JNWB and JaxFNE interoperability

Wave 7 complete (`20-18`, `20-19`, `20-20`).

## Wave 8: scientific correctness and architecture deduplication

Wave 8 complete (`20-21`, `20-22`).

## Wave 9: profile-driven CPU, GPU, and JAX optimization

Wave 9 complete (`20-23`, `20-24`; `_convolve_cpu` intentionally kept `float64`/`complex128` to preserve `test_probe10`'s `< 1e-5` precision contract).

## Wave 10: documentation, skill condensation, GDSS & Neon audit

Wave 10 skill condensation (`20-25`), public docs (`20-26`), GDSS challenge (`20-27`), Gemini Neon R1–R3 deep audit (`20-28`), and `dev` RC requalification (`20-29`) complete (`artifacts/evidence/0.2.20/skill_condensation_receipt.md`, `gdss_challenge_receipt.md`, `neon_audit_r1.md`..`r3.md`).

## Wave 11: consumer audit `F1–F20`, `JNWB-033`, and repository detox (ruled 2026-12-09)

Wave 11 complete (`20-30..20-34`: OXM `F1–F20`, `JNWB-033`, `.claude/` untracked/gitignored, Neon R4 + delta critic `ACCEPT`, full qualification at `955b7cf9`).

### 20-15 Release qualification, remote CI, and publication

Release: release-step-0.2.20.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`.
- 20-15: `0.2.20` released 2026-12-09 at `4f3c0ec3c009e0c34b0468261c249a70553f227b` (`artifacts/rulings/2026-12-09.md`): `main@4f3c0ec3` `CI/CD` `48404354643` and `dashboard` `48404354439` (`gh-pages@63ab3457`) succeeded; tag `v0.2.20` `CI/CD` `48412491495` succeeded across TestPyPI, PyPI (byte-identical wheel/sdist SHA-256), and GitHub Release; `release_gate.py --published` rc `0` (zero skipped steps, `11931 passed`) and fresh-env `pip check` + `smoke_installed.py` (`0.2.20`) passed. Check met; the item leaves with a future cycle opening.
