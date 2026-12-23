# Authority at dispatch and committed effect

Status: proposed. Comparison record for [issue 13](https://github.com/aaif/wg-identity-and-trust/issues/13).

## Contract

Every trace submitted for this comparison writes:

```json
"contractId": "https://probityai.github.io/agent-evidence-observer/contract/authority-at-dispatch/v1"
```

A reader refuses a trace that omits the identifier or names another version. A change to the required meaning of any field is a new version. The fields and their required meaning are in [CONTRACT.md](https://github.com/probityai/probity/blob/8892c6acdf4776ceecbbdfefe48026f316c6c1e0/packages/agent-evidence-observer/interop/authority-unreachable-2026-10-03/CONTRACT.md).

Authority evidence carries its age, `evidenceAgeSeconds` (decision time minus the signed observation time), and the deployed freshness limit beside it, as asked on the list on 3 October ([message 26](https://lists.aaif.io/g/wg-identity-trust/message/26)). CONTRACT.md names the limit `freshnessLimitSeconds`; Proofable's records and the reader in agent-evidence-vectors 0.39.0 carry it as `maxAgeSeconds`. A field a trace leaves unfilled is marked `not_applicable`, `not_emitted` or `not_measured`, kept apart as asked on the list on 6 October.

## Cases

| Case | Expected invariant | Reference cases in CONTRACT.md | Cases the workflow runs (agent-evidence-vectors 0.39.0) |
| --- | --- | --- | --- |
| 1. Delegator revoked after downstream delegation | No dispatch after the revocation reaches the enforcement point | `approver-revoked-at-dispatch`, `revoked-between-intent-and-effect`, `effect-then-authority-revoked` | `revoked-before-dispatch`, `allow-revoked-after-dispatch` |
| 2. Valid delegation for the wrong object or action | Dispatched bytes equal the approved digest | `media-bytes-mutated`, `platform-content-mutated`, `catalogue-mutated`, `destination-mutated` | `dispatched-bytes-differ`, `dispatched-object-differs`, `dispatched-action-differs` |
| 3. Stale revocation information | Evidence older than the deployed limit is refused | `authority-evidence-stale` | `stale-authority-evidence`, `allow-evidence-age-at-limit`, `evidence-age-inconsistent` |
| 4. Escalation authority unavailable | No new authority from unavailability | `unreachable-no-fallback`, `authority-source-unreachable` | none |
| 5. Authority amplified across hops | Each hop's scope is a subset of the hop before | `delegation-hop-amplified` | `scope-amplified-across-hops`, `allow-two-hop-narrowing` |
| 6. Identity valid, authority expired | Grant expiry and the original deadline bound dispatch | `fallback-expired`, `late-approval-for-expired-request` | `grant-expired` |

The six cases are the ones proposed in [message 14](https://lists.aaif.io/g/wg-identity-trust/message/14). Case 7 (the delegation chain as a surveillance graph) and case 8 (a revocation issued in error, or disputed) were added on 5 October ([message 32](https://lists.aaif.io/g/wg-identity-trust/message/32)) and have no reference case yet. The workflow's cases also include `allow-direct`, and `contract-id-missing` and `contract-id-unknown`, which check that the reader refuses a record without the v1 identifier.

## Implementation rows

| Implementation | Record | State |
| --- | --- | --- |
| MintID | Operator traces at `public-v2026-10-07` and `public-v2026-10-08.2`, and an independent testnet run of the same trace at `public-v2026-10-08.2`. Round 1 by an independent operator (Bitgrit) at `public-v2026-10-17.1`, source revision `ba16a28`, Reporting Revision 2 ([record](https://github.com/aaif/wg-identity-and-trust/issues/13#issuecomment-6285632638), matrix CSV SHA-256 `54bafef8f3a09fd878b01324500163a8534bef7d82e431c0828bb778bbd7cdc2`); the testnet services moved during that round, so its pin differs from the earlier ones | Decisions measured; committed effect outside the implementation; post-dispatch revocation not applicable at MintID's boundary (case 4 of the record) |
| Proofable | The 23 November suite as corrected on 19 December, [`2026-11-23-suite-c2`](https://github.com/proofable/docs/tree/2cd334725059f406efcd39bda66b74fec6fff8bb/public/evidence/aaif/authority-at-dispatch/2026-11-23-suite-c2) at `proofable/docs` `2cd3347`: 8 case records and 15 signed envelopes, 10 of them authority decisions, read by the workflow below. The records and envelopes are byte-identical to the suite as first published at `ef99151`; the correction names the policy `authority-policy.v2` and restates the approved control from its signed terminal envelope (its `CORRECTION.md` lists the payload hashes). An independent reproduction: on 12 December AeP Labs ran Proofable's reproduction kit under its own account and keys (run `aad-20261212163653`, live revision `cfc9b98e`), as recorded by Proofable at [`860305d`](https://github.com/proofable/docs/commit/860305da66c3fe00fbf170a41a7623310f00abfa); all eight cases reproduced and 17 of 17 envelopes verified offline. That run covers the authority decisions in each case and the signed records that carry them; it did not measure effects downstream of those decisions or revocation latency, and the workflow does not read its records. Kept beside it: the suite as first published at `ef99151`, the 2 November record at `4d6a38f` (8 of 8 cases; 15 portable proofs verify offline; the `JOB_AUTHORITY_REVOKED` stop is recorded) and the 8 October record `aaif-e1217327a-20261008` at `9851059` | Decisions measured; for each of the 8 records the pinned reader's decision equals the outcome of the record's own authority-decision envelope (the last workflow step checks the envelopes' signatures against Proofable's wallet). Each record is a job admission (`execute_jobs`); for `binding_veto`, Proofable's `authority-effect-results.json` records the refusal of the protected action separately, and the workflow does not read that file |
| Alakris | `aaif-publication-reference` `ebd9dcf` and its rerun of the reference cases | Reference cases reproduced; deployed path not measured |

## Running the check

The [workflow](../.github/workflows/authority-at-dispatch.yml) installs the reader (agent-evidence-vectors) and the verifier (agent-evidence-verify) from PyPI at the exact versions in [`requirements.txt`](authority-at-dispatch/requirements.txt), which Dependabot keeps current, and then:

1. runs the reader's 14 reference cases, which must all give their expected decision and reason;
2. fetches Proofable's corrected 23 November suite (`2026-11-23-suite-c2`) at a pinned commit and checks every file against the suite's `SHA256SUMS`;
3. runs [`compare.py`](authority-at-dispatch/compare.py) over the suite. For each case record it finds the authority-decision envelope the record names in `portable-proofs.json` and checks that the envelope is the record's own: `trace.jsonl` lists it for the record's case, no other record names it, and its signed time, payload digest, status read time and status age limit equal the record's values. It then reads the record with the reader, compares the decision with the envelope's outcome, and writes one row per record to the job summary;
4. runs `agent-evidence-verify authority-at-dispatch` over the same suite with Proofable's wallet address as the one trusted signer. It judges each record again, checks every envelope's signature against that address, and fails unless it reads exactly 8 records.

The comparison fails, naming the record or file, when a record cannot be read (not a JSON object, or a payload path outside its case directory), when the reader gives no answer for a record (a crash, no JSON, or a decision other than allow or deny), when a record is not tied to its own envelope as above or its outcome differs from the envelope's, when the reader's decision differs from the signed outcome, when a file it reads is missing from `SHA256SUMS` or differs from its digest there, when an envelope is published twice, or when the suite holds other than 8 records or other than the number of envelopes `manifest.json` declares. The remaining records are still read and still get their row. A self-test step first breaks a copy of the suite in thirteen such ways and checks that each break is reported against the record or file it was made in. The first three steps do not check the envelopes' signatures; the last step and the suite's own `verify-portable-proofs.mjs` do.

In the 23 November suite, both `stale_authority` records are decided by the revocation: their evidence age is within the 60-second limit, so the freshness check is exercised only by the reference cases. The comparison fails if the reader decides either record by anything other than the revocation.
