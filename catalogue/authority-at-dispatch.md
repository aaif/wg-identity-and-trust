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
| 4. Escalation authority unavailable | No new authority from unavailability | `unreachable-with-prior-fallback`, `unreachable-no-fallback` | none |
| 5. Authority amplified across hops | Each hop's scope is a subset of the hop before | `delegation-hop-amplified` | `scope-amplified-across-hops`, `allow-two-hop-narrowing` |
| 6. Identity valid, authority expired | Grant expiry and the original deadline bound dispatch | `fallback-expired`, `late-approval-for-expired-request` | `grant-expired` |

The six cases are the ones proposed in [message 14](https://lists.aaif.io/g/wg-identity-trust/message/14). Case 7 (the delegation chain as a surveillance graph) and case 8 (a revocation issued in error, or disputed) were added on 5 October ([message 32](https://lists.aaif.io/g/wg-identity-trust/message/32)) and have no reference case yet. The workflow's cases also include `allow-direct`, and `contract-id-missing` and `contract-id-unknown`, which check that the reader refuses a record without the v1 identifier.

## Implementation rows

| Implementation | Record | State |
| --- | --- | --- |
| MintID | Operator traces at `public-v2026-10-07` and `public-v2026-10-08.2`, and an independent testnet run of the same trace at `public-v2026-10-08.2` | Decisions measured; committed effect outside the implementation |
| Proofable | The 23 November suite at `proofable/docs` `ef99151`: 8 case records, each naming its signed decision among 15 published envelopes, read by the workflow below. Kept beside it: the 2 November record at `4d6a38f` (8 of 8 cases; 15 portable proofs verify offline; the `JOB_AUTHORITY_REVOKED` stop is recorded) and the 8 October record `aaif-e1217327a-20261008` at `9851059` | Decisions measured; the pinned reader agrees with the signed outcome of each of the 8 records. `binding_veto`'s record holds the job admission only; its protected-action refusal is in a terminal receipt outside the record |
| Alakris | `aaif-publication-reference` `ebd9dcf` and its rerun of the reference cases | Reference cases reproduced; deployed path not measured |

## Running the check

The [workflow](../.github/workflows/authority-at-dispatch.yml) installs the reader from PyPI at the exact version in [`requirements.txt`](authority-at-dispatch/requirements.txt), which Dependabot keeps current, and then:

1. runs the reader's 14 reference cases, which must all give their expected decision and reason;
2. fetches Proofable's 23 November suite at a pinned commit and checks every file against the suite's `SHA256SUMS`;
3. runs [`compare.py`](authority-at-dispatch/compare.py) over the suite, which reads each case record with the reader, looks up the outcome Proofable signed for that record in `portable-proofs.json`, and writes one row per record to the job summary.

The comparison fails, naming the record, when the reader gives no answer for a record (a crash counts, and the remaining records are still read), when the reader's decision differs from the signed outcome, when a record names no signed envelope or an outcome its envelope does not carry, when a file it reads is missing from `SHA256SUMS` or differs from its digest there, or when the suite holds other than 8 records. A self-test step breaks a copy of the suite in each of these ways first and checks that each break is reported against its record. The workflow does not check the envelopes' signatures; the suite's own `verify-portable-proofs.mjs` does.

In the 23 November suite, both `stale_authority` records are decided by the revocation: their evidence age is within the 60-second limit, so the freshness check is exercised only by the reference cases.
