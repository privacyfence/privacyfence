# Deviations: confluence-download-personal-data

Written by the implement orchestrator after each phase merge; workers never edit this file.
Every deviation from the plan is listed under its phase. "None." means the phase followed the plan.

## p1-gate-and-connector

- worker: none reported by the worker
- retry: worker reported status blocked only because of the already-known test_code_no_history failure on the plan-authored openspec proposal and because tld was unavailable to it; the code was complete, so the orchestrator reviewed, ran the acceptance commands itself and merged without a retry
- review: orchestrator ran roles required (none) and verify; scope check found no out-of-scope paths

## p2-user-texts

- worker: none reported by the worker
- review: worker ran no tld steps and no dod table (tld unavailable to it); orchestrator ran roles required (none) and verify
- review: tests/unit/test_code_no_history.py was already red on the feature branch before this merge: the plan-authored openspec/changes proposal.md cites a bare issue number; not caused by this phase, p3 must fix it before archiving

## p3-retire

- worker: proposal.md of the spec change cites issue 1215 by its full URL instead of the bare number, so the no-history guard passes (orchestrator instruction added to the brief)
- retry: worker reported blocked: workers have no tld installed (empty plugin directory), so the spec archive and the tld checks could not run there; a follow-up message confirmed it with raw diagnostics
- review: owner decision taken during the run: the orchestrator ran tld ops spec archive, spec validate and the docs-index check itself on the p3 branch and committed the archive (commit acb2485dc) as part of p3; this is an exception to the orchestrator-does-no-phase-work rule, approved by the owner in the conversation
- review: step 8 (qa-record-fixture dispatch) was not done by the worker; the orchestrator dispatches it after the merge; roles required found none; scope check found no out-of-scope paths

## Final review

- pending

## Finishing

- pending
