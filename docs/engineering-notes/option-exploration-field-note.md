# Option exploration: generated trees, challenge pass, and session boundaries

**Inspected baseline:** [`main` at `74861a08484d2d585bfc57c8a287dc8b453363e4`](https://github.com/Hrithikesh-Computer/possibility-explorer/commit/74861a08484d2d585bfc57c8a287dc8b453363e4).

## Problem framing

The application helps a user explore a problem by building a hierarchical option tree and then challenging that tree for overlooked options, assumptions, conflicts, missing information, and questions. The output is decision support, not exhaustive search or an automated decision.

## Verified module/test boundaries

The README describes multiple selectable inference providers and explicitly states that provider credentials, quotas, model availability, and rate limits are independent. The app does not silently switch providers or make paid requests.

The tests establish two useful local contracts:

- `tests/test_explorer.py` injects a `FakeProvider`, returns a structured tree on the first call and a challenge result on the next, and verifies the parent/child structure.
- `tests/test_storage.py` verifies that history is isolated by browser-session key, quota is enforced per session/window, and a legacy SQLite database migration does not expose legacy rows through the new session scope.

## Data flow

```mermaid
flowchart TD
  A[Problem and context] --> B[Configured provider]
  B --> C[Structured option tree]
  C --> D[Challenge pass]
  D --> E[Options, assumptions, conflicts, gaps]
  E --> F[User review and decision]
  G[Browser session key] --> H[SQLite HistoryStore]
  H --> I[Session-scoped history and quota]
```

This is a logical summary of the README and test seams, not a claim that every deployment uses the same storage backend. The README documents legacy shared-password/local SQLite as the default and OIDC plus Firestore as an opt-in configuration requiring separate account-side setup.

## Failure modes and limits

- Provider quota, availability, or model changes can interrupt generation; a 429/503 may require waiting or manually choosing another configured provider.
- Provider fallback is not automatic; the user chooses another provider.
- The output may omit options or preserve incorrect assumptions; it is not exhaustive.
- Session isolation tests cover the `HistoryStore` contract; they do not constitute a security audit of a hosted deployment.
- OIDC/Firestore is not enabled merely because support exists in source; complete and verify the account-side setup first.

## Verification

The inspected test files are the proof anchors. The repository's canonical test command should be taken from its current README/CI configuration before a release claim; this note does not infer a command from the test filenames.

## Open measurements

- Hosted cold-start duration: `PENDING_MEASUREMENT`
- Provider-specific success/rate-limit behavior by model and region: `PENDING_MEASUREMENT`
- Tree quality, coverage, and user decision outcomes: `NOT_MEASURED`

## Proof anchors

- `README.md` — provider and authentication/storage boundaries.
- `tests/test_explorer.py` — fake-provider tree/challenge contract.
- `tests/test_storage.py` — session isolation, quota, and migration contract.


---

## Editorial provenance

This note is part of the Ritikesh Nimje engineering portfolio. It documents inspected repository artifacts; implementation authorship and third-party attribution remain governed by Git history and the repository's `LICENSE`/`NOTICE` files. The writing convention is consistent across projects: shipped behavior, failure boundary, verification, and open evidence.
