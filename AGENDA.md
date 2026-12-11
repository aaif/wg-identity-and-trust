# Outstanding Agenda Topics

This file tracks proposed Identity & Trust Working Group presentations and unresolved discussion topics. It complements the [running meeting notes](https://docs.google.com/document/d/1JfVIQBbxpMT28poaEyAwnINXRC9ZuLPg5q08G6CjPCM/edit?usp=sharing), which remain the record of scheduled agendas, discussion, and decisions.

## How to use this list

- Add a topic before a meeting and identify an owner who can drive the next step.
- State the desired outcome: information sharing, design feedback, a documented decision, or a follow-up artifact.
- Update the status when the item is scheduled, discussed, converted to an issue or pull request, or closed.
- Link the resulting notes or artifact so future participants can find the outcome.

## Presentation queue

- **TEE + execution proofs: output integrity when attestation fails open** - Owner: Adithya Dinesh (StarkWare). Desired outcome: design feedback on how verifiable execution pairs with attestation in the Reference Architecture (§3.4, §5 Principle 8, and #25), how it maps to evidence-strength appraisal (#5), and whether this pattern belongs in I&T, S&P, or the proposed Attestation & Evidence WG. Content: follows up on the early attestation failure modes in #29 (relay, diversion, fail-open verifiers) and the attestation-evidence boundary in #26. For deterministic steps over committed inputs and pinned policy/state roots, an agent commits to its input with fresh randomness (c = H(x || r)) before sending it over an attested channel; the service inside the TEE computes y = P(x) and returns y with a succinct execution proof (for example, a hash-based STARK) bound to the program hash, c, y, and a fresh request/session challenge. The TEE protects input confidentiality; the proof lets the relying party (or a later third-party auditor, when zero-knowledge blinding is enabled) verify output integrity without keeping the hardware vendor or machine-ID supplier in the integrity TCB, shifting the integrity TCB to the agreed program hash and proof verifier. Honest limits: proving is practical today for deterministic tools, mandate/policy checks, and verifier logic, not full model inference; stateful tools still need authenticated state commitments; and the proof shows P ran faithfully, not that P is the right program. Evidence: design note and diagram drafted in muhammad-usama-sardar/intra-handshake-fail#49; small open reference run to follow before the session. Scope: design input; no AAIF conformance claim. 10 to 15 minutes plus questions. Proposed date: first open Thursday in January 2027 (or paired after #29 if chairs prefer). Status: proposed.
