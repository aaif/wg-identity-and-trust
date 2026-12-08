# Outstanding Agenda Topics

This file tracks proposed Identity & Trust Working Group presentations and unresolved discussion topics. It complements the [running meeting notes](https://docs.google.com/document/d/1JfVIQBbxpMT28poaEyAwnINXRC9ZuLPg5q08G6CjPCM/edit?usp=sharing), which remain the record of scheduled agendas, discussion, and decisions.

## How to use this list

- Add a topic before a meeting and identify an owner who can drive the next step.
- State the desired outcome: information sharing, design feedback, a documented decision, or a follow-up artifact.
- Update the status when the item is scheduled, discussed, converted to an issue or pull request, or closed.
- Link the resulting notes or artifact so future participants can find the outcome.

## Presentation queue

- **Per-agent certificates with a signed mandate, and receipts for each tool call** - Owner: Malte Wagenbach (Vantar Group LLC, Stet). Desired outcome: design feedback on how a certificate that names the operator, the responsible person, the allowed actions and the amount limits relates to the Reference Architecture text on accountability and revocation, and a view on whether hash-only tool-call receipts are enough for the dispute evidence in #33. Content: one certificate per agent, signed by an issuer and listed in a public issuance log with revocation; a mandate check before each tool call (allow, ask a person, deny) and a signed, hash-chained receipt after it; a verifier that flags calls outside the mandate, over a limit, or without the needed approval, and a build that changed since issuance. Evidence: github.com/Vantar-AI/stet (MIT), AGENT-CERT.md and RECEIPTS.md with JSON Schema and test vectors, runnable hook examples for the Claude Agent SDK and the OpenAI Agents SDK under examples/. Scope: implementation input; no AAIF conformance claim. 20 minutes plus questions. Proposed date: first free slot in January 2027. Status: proposed.
