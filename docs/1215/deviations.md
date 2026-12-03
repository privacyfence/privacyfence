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
- review: qa-record-fixture run https://github.com/privacyfence/privacyfence/actions/runs/47053188623 (confluence) succeeded and committed one fixture change outside any phase: tests/fixtures/live/confluence/get_page.json swaps two placeholder ids (qa-placeholder-id-1 and -2); read as docs/connector-qa.md says, no account identifier, tenant URL or private content, unrelated to this change, replay tests pass
- review: fix-1: design change decided by the owner during the run: main gained its own ADR 0340 (Peek page HTML) while this work ran, so our ADR was renumbered from 0340 to 0341 (file, index rows, Status lines of ADRs 0173, 0216 and 0338, the reference doc link and four code comments); plan sections 3.5 and 4, the p3 brief and the manifest final_checks still name 0340 because the pinned plan file is not edited
- conflict: fix-1: merge with main conflicted in CHANGELOG.md and docs/adr/README.md (both sides added entries); resolved by keeping both, main entries first in the index
- review: fix-1: the worker had no tld (empty plugin directory); the orchestrator ran roles required (none), verify, the docs-index check and spec validate
- retry: fix-2: sent back after the first final review: the unscanned-content wording in ADR 0341 and docs/approvals-and-policy.md now lists images (no OCR), types other than text, PDF or Office, empty files, files over 5 MB, files with no extractable text and failed previews; worker had no tld, orchestrator ran roles required (none) and verify

## Final review

- final: first final review (changes, 1 blocking): the unscanned-content wording in ADR 0341 and docs/approvals-and-policy.md called images readable types, but Confluence never text-scans an image (no OCR), so an image attachment under 5 MB is auto-accepted by a covering token rule unscanned; the wording is corrected by fix-2. The pinned plan manual step ma1 also names images as a readable type: use a text, PDF or Office attachment there
- final: second final review approved with 2 non-blocking findings, both handled in the Finishing fix round

## Finishing

- final: fix round: 6 fixed, 3 declined
- final: scope disposition: no phase had out-of-scope paths, so nothing is accepted or reverted; the bot's QA fixture commit swapped placeholder ids in tests/fixtures/live/confluence/get_page.json (recorded under p3-retire)
