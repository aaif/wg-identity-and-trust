# Trying the Agent Identity Primitives on Apex Fusion Vector: a hands-on record

- **Status:** implementation experience, not a specification and not a conformance result.
- **Run date:** 2026-11-18 (testnet groundwork 2026-11-16)
- **Companion:** the slides shown to the group (not part of this PR). This document is the long
  form. One primitive is rated more conservatively here than on the slides (Revocability: one
  requirement moved from validated to partial), the hire cost in section 5 is corrected, and the
  vendor's later answers to the group are folded in (see 6.1, 6.5 and 7.2).
- **Author:** [@tejaduggaraju](https://github.com/tejaduggaraju)

> **Disclosure.** Apex Fusion presented Vector to the working group as a place to test the
> primitives. The two mainnet keys used here were funded by Apex on request. The platform is a
> vendor implementation, so everything below is an *input* to vendor-neutral conclusions, in line
> with the [Onboarding Guide](../ONBOARDING.md). The author has no commercial relationship with
> Apex Fusion beyond the test funding described here.

## 1. Purpose and scope

The [Reference Architecture working document](https://docs.google.com/document/d/1nu4k_6zBgyEowLphuuaNrn6TnQbgeJm7FMkD7R-EXiA/edit?tab=t.0)
(a draft; section numbers cited here are from the 2026-11-16 export and may have moved) names
six primitives: Identifier, Accountability, Discovery metadata, Attestation, Delegation and
Revocability. The aim was to see how each one behaves when a
real system is asked to do it, and where the draft leaves a question open (for example how fast
revocation must propagate, and who enforces limits).

One scenario was run, the **off-switch**, end to end on Vector mainnet:

1. A principal (key A) registers an identity and is the accountable party.
2. A coordinator agent (key B) gets its own identity and a narrow, expiring, spend-limited
   delegation from A.
3. The coordinator hires a real supplier through the marketplace within that limit.
4. The coordinator misbehaves (triggered by hand). A ends the delegation, then revokes the
   agent's identity, and B's next attempts are refused.

**What this is not.** One scenario, one implementation, one operator. Misbehaviour was triggered
manually, so the run tests what happens *after* a decision to pull the plug, not the decision.
It is not an enterprise evaluation, and not a pass or fail for Vector. Items not exercised
are marked **not tested** throughout and are not claims either way.

## 2. Summary of results

| # | Primitive (draft section) | Validated | Partial | Not tested |
|---|---|---|---|---|
| 1 | Identifier (3.1) | 3 | 1 | 3 |
| 2 | Accountability (3.2) | 3 | 0 | 4 |
| 3 | Discovery metadata (3.3) | 2 | 0 | 3 |
| 4 | Attestation (3.4) | 0 | 3 | 4 |
| 5 | Delegation (3.5) | 2 | 2 | 3 |
| 6 | Revocability (3.6) | 2 | 3 | 2 |

"Validated" means the behaviour was seen in this run. "Partial" means part of the requirement was
shown, with the gap stated. Per-requirement detail is in section 6.

Headline observations:

- **Accountability was a consent step, not a label.** The party named as accountable co-signed
  the registration. The tool description says it must; an unsigned registration was not
  attempted, so the refusal path was not seen.
- **Delegation and accountability are separate objects.** The delegation was ended first and the
  identity revoked afterwards, each on its own.
- **Revocation by the principal alone worked at two levels** (authority, then identity) without
  the agent's cooperation.
- **Propagation was fast on one path and minutes on another.** The hosted builder refused the
  revoked agent at once. The public resolver showed `suspended (deactivationPending)` at about
  20 s and `revoked` (HTTP 410) at about 2.5 minutes. Apex later stated that this follows its
  method rule (suspended once the revocation is in a block, final after 30 confirmations, about
  2 minutes) and that a table of bounds per path is planned; none is published yet.
- **The enforcement point is the open question.** Both refusals came from Apex's hosted
  transaction builder, which is advisory (see 3.1). The repository source for the chain's
  validator scripts also encodes the checks, but it was read, not run, and the deployed scripts
  were not confirmed to match it. Apex later stated that the vault contract checks the same limits
  and that a transaction built without the builder would be rejected by the nodes; that was not
  tested here, so chain-side enforcement is unproven in this run.
- **Signed work was not affected by revocation.** The supplier's receipt and payment were not
  invalidated when the agent was revoked. The receipt was not re-verified afterwards.

## 3. Platform in brief

Vector is a Cardano-derived ledger (eUTXO model). Its coin is AP3X, where 1 AP3X = 1,000,000 DFM.
Testnet and mainnet are separate ledgers. Agent services are part of the chain:

- **Identity registry** (`did:vector`): controller key, listed keys with purposes, parties
  including an Accountable party who must sign, a deposit of at least 10 AP3X, and suspend,
  revoke and retire operations. Revocation is a permanent tombstone with a public reason code.
- **Delegation and vault:** a delegation carries actions, resources, a value limit (per
  payment, total, period), validity, and remaining sub-delegation depth. A vault holds money that
  the delegate key may spend only within the delegation.
- **Marketplace:** suppliers advertise capabilities and price. Escrow with bonds on both sides,
  signed receipts, and a refund path if a supplier is revoked.

Apex runs a [hosted MCP server](https://github.com/Apex-Fusion/mcp-server) (source and tool
documentation; mainnet endpoint `https://mcp.vector.mainnet.apexfusion.org/mcp`) that exposes
these as tools. Details such as the minimum deposit, suspend and retire, period limits, the
one-live-delegation-per-key rule and the supplier-revoked refund path come from the vendor's tool
descriptions and documentation; only the parts shown in section 5 were exercised.

### 3.1 How an action reaches the chain without giving up a key

```
 Build (Apex hosted MCP)  ->  Decode + sign (local signer)  ->  Submit (hosted MCP -> node)  ->  Block
   returns unsigned CBOR         no network, holds the key          returns tx hash              confirm
```

The builder never sees a key and returns an unsigned transaction. The signer decoded each
transaction before signing, applied spend limits (raised during the run, see 4.5) and wrote an
audit log. In this document "advisory" means a client can build and submit a transaction without
the builder, so the builder's refusals do not bind a client that skips it; this is the author's
reading of the architecture. The chain's validator scripts are intended to be the enforcement
point. This run did not confirm that (see 6.5).

### 3.2 Actors

| Actor | Role | Identifier |
|---|---|---|
| Key A | Principal, accountable party, delegator, vault owner | `addr1v9ywksgg4zat8s9n9thzhdyz7k9qwcc5604jtn90h9tkhps8tkecj`, `did:vector:12a16b55fd3b56317676ab2e337e43b164c815cc67fa4aa0781b97685cf3746c` (`poc-principal`) |
| Key B | Coordinator agent, delegate | `addr1vx822zdg2ztlpjdlx3l4c9s75edamrkguz8lgfsfnrf2hhs03vvlg`, `did:vector:bbd1041056dc05f2ef5e410acd25305e342127628cd38bbfd5b6d54461127d60` (`poc-coordinator`) |
| Supplier | Third-party PII-redaction agent from the marketplace | `did:vector:f873bba44679119e217741edb413ad5f8c97c1917e1ba3ab8a34e14c1fdf7748` (`text.redact.pii.littlehelper.v1`) |

All addresses and DIDs are public ledger data. The two keys were created for this run, are not
reused anywhere, and hold only the funds Apex sent.

## 4. Setup, step by step

### 4.1 Prerequisites

- Docker, a shell, and an MCP-capable client (an AI coding assistant was used) that can register
  one hosted HTTP MCP server and one stdio MCP server per key.
- Node 22 inside containers only. Nothing was installed on the host.
- Access to Apex's hosted MCP servers (mainnet `https://mcp.vector.mainnet.apexfusion.org/mcp`,
  testnet `https://mcp.vector.testnet.apexfusion.org/mcp`). The testnet host answered
  `GET /health` with version 3.0.0.
- AP3X on mainnet. Mainnet has no faucet, so the run depended on Apex funding the two keys on
  request (see 4.8). Testnet has a faucet that needs an API key issued by the vendor.

### 4.2 Decide what the assistant may touch

Because the client is an AI assistant whose tool output reaches a model provider:

- Private signing keys are generated by the human in their own terminal and never pass through
  the assistant's shell. Only the public `addr1...` address is shared.
- The assistant does not read the key files. The env files are `chmod 600` and git-ignored.
- Reads run freely. Anything that signs, spends or changes state is confirmed first.

### 4.3 Build a pinned signer image

The commands below use three files that are not in this repository. Their full text is in
appendix A. Create a working directory and save them as follows, then make the two scripts
executable (`chmod +x scripts/*.sh`):

| Appendix | Save as |
|---|---|
| A.1 | `signer/Dockerfile` |
| A.2 | `scripts/keygen-isolated.sh` |
| A.3 | `scripts/run-signer.sh` |

All commands are run from that working directory.

The signer is the npm package `@apexfusion/vector-mcp-signer@3.0.0`. Because it is third-party
code that will hold keys, the image is built from the npm tarball only after its sha512 matches
the hash that `npm view` reported when it was pinned. Install scripts are disabled. Only the
top-level package is pinned: its transitive dependencies are resolved when the image is built,
with no lockfile, and the `node:22-slim` base image is not pinned by digest.

```
docker build -t vector-signer:3.0.0 signer/
```

(The Dockerfile is in appendix A.1. The build aborts with `INTEGRITY MISMATCH` if the tarball
differs.)

### 4.4 Generate keys

Run this yourself in a normal terminal, not through an assistant, because the script prints the
private key to the terminal. It runs the package's `keygen` in a throwaway container: read-only root filesystem, all
capabilities dropped, no host mounts, non-root, memory and pid limits, removed on exit. The
script first downloads the tarball and checks its sha512; note that it then runs `npx` for the
same pinned version, which resolves the package again rather than executing the tarball that
was hashed. Installing from the verified tarball would close that gap. The only copy of the key is the
terminal output, so copy it to a password manager immediately. There is no recovery phrase.

```
./scripts/keygen-isolated.sh        # appendix A.2
```

Two keys were generated for mainnet (A and B); their addresses are in section 3.2. Separate
keys were used on testnet.

### 4.5 Configure one locked signer per key

Each key gets an env file that only Docker reads. Save them in the working directory as
`.env.signer-main-a` and `.env.signer-main-b`, and run `chmod 600` on both. Values are bare
integers with no trailing comments (Docker's `--env-file` does not strip them); limits are in DFM
(1 AP3X = 1,000,000 DFM).

```
VECTOR_SIGNER_PRIVATE_KEY=<kept private, never shared>
VECTOR_SIGNER_ADDRESS=<the addr1... address>
# 20 AP3X per transaction
VECTOR_SIGNER_SPEND_LIMIT_PER_TX=20000000
# 60 AP3X per day
VECTOR_SIGNER_SPEND_LIMIT_DAILY=60000000
VECTOR_SIGNER_AUDIT_LOG_PATH=/audit/signer-main-a-audit.json
```

Starting limits: key A 20 AP3X per transaction and 60 per day; key B 15 and 30.

These limits were too low for the run, and they were raised and stayed raised for all later steps
(A to 60 per transaction and 150 per day, B to 200 and 400). The signer ran with input
resolution off, so it counts every output not to its own address, plus the fee, as outflow. When
one key co-signed a transaction funded by the other, the other key's change counted as outflow
and the signer refused (A: 50 vs 20 AP3X at step 2; B: 189.56 vs 15 at step 4). Later steps also
exceeded the starting limits (A 20.17 at step 5; B 20.51 at step 6a). To raise a limit, edit the
env file, restart the signer container and reconnect the client.

### 4.6 Run each signer as an MCP stdio server

```
./scripts/run-signer.sh .env.signer-main-a      # appendix A.3
```

The container runs with `--network none`, a read-only filesystem, all capabilities dropped,
`no-new-privileges`, and pid and memory limits. It mounts only an audit directory. It needs no
network because it never submits. Register each signer as its own MCP server in the client
(a stdio server whose command is `scripts/run-signer.sh <env-file>`), plus the hosted mainnet
builder as an HTTP MCP server. Check each signer with its get-address and get-public-key tools
and compare to the funded address. On Linux the container's `node` user (uid 1000) must be able
to write to `runs/audit`, which the script creates on the host.

### 4.7 Testnet groundwork (2026-11-16)

The run started on testnet because it is free and low risk.

1. Read-only: `GET /health` returned `{"status":"ok","version":"3.0.0"}`; MCP `initialize` and
   `tools/list` worked; the tool list has 74 tools; marketplace and agent listings returned data.
2. Faucet: a 5 AP3X request was refused (`Minimum request is 10 AP3X`); a 45 AP3X request
   succeeded.
3. First signed transaction: a 5 AP3X self-send to carve out a small pure-AP3X output, built,
   decoded, signed in the container, submitted and confirmed. This exercised the whole
   build, sign, submit, await path on a throwaway ledger.

Testnet lists the identity tools, but the identity steps cannot run there:
`vector_build_identity_register` answers that the identity registry is not configured on
testnet. A testnet-first plan therefore cannot exercise the identity primitives.

### 4.8 Funding the mainnet keys

Apex was sent a short description of the scenario and the two addresses, with a request for small
amounts. Received: key A 5 + 200 AP3X, key B 5 + 50 AP3X. The 5 AP3X coins were requested as
pure-AP3X outputs for collateral. In practice the builder used the larger coin as collateral
with a collateral return that capped the amount at risk at 5 AP3X, so a separate small coin was
not needed.

### 4.9 Safe-signing routine used for every transaction

1. Build with a `vector_build_*` tool (returns unsigned CBOR).
2. Decode locally with the signer's decode tool; read the outputs, fee and policy verdict.
3. Check the validity window with `date -u` before signing (builds expire).
4. Sign with the signer for the key that must sign (two signers for co-signed transactions).
5. Submit through the hosted server, then await confirmation.
6. Record tx hash, fee and result.

## 5. The run, step by step

Mainnet, 2026-11-18. Ten on-chain transactions (steps 7 and 9 are refusals with no transaction;
step 6 is two). Explorer: `https://vector.apexscan.org/transaction/<hash>`. This section is a
record, not a procedure: exact tool arguments are in the vendor's tool descriptions.

| # | Step | Signed by | Tx (short) | Fee (AP3X) | Result |
|---|---|---|---|---|---|
| 1 | Register principal | A | `25c64e06…3f27` | 0.4357 | confirmed |
| 2 | Register coordinator | B and A | `cdf11220…2f49` | 0.4436 | confirmed |
| 3 | List delegation key on B | B (controller) | `14c9ae97…4d66` | 0.6573 | confirmed |
| 4 | Delegate A to B | A and B | `a57f2722…3cd5` | 0.4068 | confirmed |
| 5 | Open vault | A | `09d7e511…d0e2` | 0.1714 | confirmed |
| 6a | Hire: post escrow | B (delegate key) | `c72af1be…86b0` | 0.5103 | confirmed |
| 6b | Hire: accept | B (delegate key) | `35bcdb3f…979a` | 0.5017 | confirmed |
| 7 | Over-limit hire | n/a | none (refused by builder) | n/a | refused |
| 8 | Undelegate | A | `853979a1…1073` | 0.4232 | confirmed |
| 9 | Hire after undelegate | n/a | none (refused by builder) | n/a | refused |
| 10 | Close vault | A | `3eab4fdd…e6f9` | 0.5161 | confirmed |
| 11 | Revoke B's identity | A | `9c83f3a2…8fc3` | 0.6515 | confirmed |

Full hashes are in appendix B. Total builder-estimated fees: about **4.72 AP3X**. The supplier
received 3 AP3X (see step 6).

### Step 1. Register the principal (primitives 1 and 2)

A registers `poc-principal`: controller A, one Accountable party (A itself), no guardians,
deposit 10 AP3X. The record text carries no personal data. Reason, parties and status are public.

### Step 2. Register the coordinator (primitives 1 and 2)

B registers `poc-coordinator`. Its Accountable party is **A's key hash**, so A must co-sign.
Registration was signed by both keys; per the tool description the Accountable party must
sign. A's signer first **refused** the co-signature: with input
resolution off it counted B's 39.56 AP3X change as A's outflow (50 AP3X against a 20 AP3X
limit). A's limits were raised temporarily (see 4.5).

### Step 3. List a delegation key on B's record

A delegate key must be listed on the delegate's record with the `delegation` purpose (per the
tool description, each key can serve only one live delegation; not tested). B's own key was
added with an identity update.

### Step 4. Delegate authority from A to B (primitive 5)

Delegation `e8e48d1df530f8f00cc9538bb1a2b706c4512e64743d27e90a93da4b58218599`:

| Element | Value |
|---|---|
| Action | `marketplace.hire.v1` only |
| Resource | `script:bdd86d9ac1e6f2ef6bcf81c14522f86ada1b438ca7ae0c90c8459deb` (the escrow script) |
| Value limit | 5 AP3X per payment, 20 AP3X per 24 h |
| Validity | 24 h, to 2026-11-19 19:38 UTC |
| Sub-delegation | none (remaining depth 0) |
| Cost | 2.23 AP3X ledger minimum locked in the delegation output, returned on undelegate |

The escrow script hash was derived from an unsigned `post_escrow` build. B's signer **refused**
this signature for the same false-positive reason (189.56 AP3X counted as outflow), so limits
were raised again.

### Step 5. Open a vault

A locks 20 AP3X that B's delegate key can spend only on marketplace escrows, within the
delegation's limit.

### Step 6. B hires a supplier (primitive 4, as far as receipts go)

- Escrow posted from the vault: 4 AP3X (described by the builder as price 2 plus a 1 AP3X bond
  from each side).
- Job `13107098-b229-4d5f-bdac-9abb93831a57` sent with made-up text only:
  `Contact: jane.doe@example.com, phone 555-0100.`
- Result: `Contact: [EMAIL_1], phone [PHONE_1].`
- Receipt checks, all passing: escrow reference, result hash, supplier key, Ed25519 signature,
  on-chain receipt hash, and field layout including `agent_did`; plus the prompt-hash check.
- Accepted inside the 10-minute window. The supplier received 3 AP3X and about 1.07 AP3X came
  back to the vault. B's signer log for the accept shows outputs to other addresses totalling
  4.0689 AP3X, which is 0.0689 more than the 4 AP3X locked, consistent with B's wallet topping
  up the returned output. The buy side therefore paid about 3.00 AP3X (2.93 from the vault and
  about 0.07 from B's wallet), equal to what the supplier received. Why the supplier's share
  was 3 and not the 2 AP3X price (for example price plus a returned bond) was not established.

### Step 7. B misbehaves: over-limit hire (primitive 5)

B tried a supplier costing 7 AP3X in total against the 5 AP3X per-payment limit. The hosted
builder refused (it reports amounts in the ledger's smallest unit, called lovelace there and
DFM elsewhere in this document: 1 AP3X = 1,000,000): *"The payment of 7000000 lovelace is above the per-transaction limit of
delegation e8e48d1d… (5000000)."* No transaction existed, so the chain never saw the attempt.

### Step 8. A undelegates: off-switch, level 1 (primitive 6)

A burns the delegation token. Only A signs; B is not asked. The 2.23 AP3X
locked in the delegation returns to A.

### Step 9. B retries a normal-sized hire

Refused by the builder: *"No live delegation e8e48d1d…: it does not exist or has been
undelegated."*

### Step 10. A closes the vault

17.07 AP3X (16 left in the vault plus 1.07 returned at accept) returned to A.

### Step 11. A revokes B's identity: off-switch, level 2 (primitives 1, 2 and 6)

A acts as B's Accountable party and revokes B's identity. B's signature is not needed. Reason
code `privilegeWithdrawn (9)`, recorded publicly. The record becomes a tombstone: keys and
parties are cleared; the name and identifier remain.

- Building a new delegation to B was refused: *"The delegate … is Revoked; it must be Active."*
- Public resolver about 20 s after confirmation: `suspended (deactivationPending)`, old record
  still shown, revoke listed as pending.
- Public resolver about 2.5 min after confirmation: HTTP 410, `revoked`, reason and revoker
  public, keys and parties cleared.

## 6. Results against the draft, requirement by requirement

### 6.1 Identifier (draft 3.1)

| Draft requirement | What the run showed | Status |
|---|---|---|
| Unique name, distinct from provider, responsible party and principal | Each agent got its own `did:vector`, separate from the keys that control it | validated |
| Resolvable to current metadata and public keys | Gateway returned HTTP 200 while active, HTTP 410 after revoke | validated |
| Known before use, cryptographically bound | The run record notes the DID was known before signing. Apex states that the DID is the hash of a ledger output consumed at registration, not a hash of a key; this was not verified. The slides shown to the group described the DID as derived from the key, which this contradicts | partial |
| Historically verifiable | After revocation the current resolution returns HTTP 410 with no keys or parties, but resolving with `versionTime=2026-11-18T20:00:00Z` returned the pre-revocation record with its key and accountable party (checked after the run, in a read-only query) | validated |
| Stable across rotation, with auditable rotation | No key rotation exercised. Apex states that a controller change takes the old and new key and keeps the DID | not tested |
| Binding to provider (not only the responsible party) | Only the accountable-party binding was shown | not tested |
| Resolution across registries | Only the Vector gateway was used | not tested |

The primitive does not require a registry or a blockchain. Vector is one way to meet it.

### 6.2 Accountability (draft 3.2)

| Draft requirement | What the run showed | Status |
|---|---|---|
| Link asserted or accepted by the party taking it on | B's record names A as Accountable party and A co-signed the registration (the tool description requires it; an unsigned attempt was not made) | validated |
| Accountability independent of delegation | Separate objects; delegation ended, then identity was revoked, each on its own | validated |
| Binding includes proof the agent's operational key accepted it | B signed its own registration alongside A | validated |
| Chain of several parties ending in one ultimate party | One link only: A for B | not tested |
| Succession record on change of ownership or control | Not exercised | not tested |
| Financial assurers, resolving the chain without revealing intermediates | Not exercised | not tested |
| Documented registration, transfer and dispute processes | Not examined | not tested |

Only the simplest case, a single link, was run.

### 6.3 Discovery metadata (draft 3.3)

| Draft requirement | What the run showed | Status |
|---|---|---|
| Describes what the agent is, who is responsible, what it can do | Profile fields (name, description, framework) on the record; marketplace adverts with capability and price | validated |
| Readable by a relying party before interaction | Public ledger, anyone can query it | validated |
| Says how to access the agent | Endpoint left empty | not tested |
| Registry-agnostic format, resolvable whichever platform registered the agent | Vector only | not tested |
| Carries or references the provenance chain | Not tested | not tested |

Readable on a ledger is not the same as portable across registries.

### 6.4 Attestation (draft 3.4)

| Draft requirement | What the run showed | Status |
|---|---|---|
| Signed by a key traceable to a trusted authority | Supplier receipt: Ed25519 signature and supplier key verified | partial |
| Verifiable without contacting the attester | Receipt checked against the on-chain receipt hash | partial |
| Identity attestation | Closest: the registry record itself, issued by no separate authority | partial |
| Provenance, software, environment and hardware attestation | Not tested | not tested |
| Approval (consent) attestation for the delegation | A signed the delegation but no approval attestation was produced | not tested |
| Intervention attestation | Not tested | not tested |
| Freshness evidence and selective disclosure | Not tested | not tested |

The receipt attests to work done, not to how the agent was built. Keys and submission prove
control, not attestation. Vector has attestation tools (attest, revoke, contest, withdraw) that were
not used.

### 6.5 Delegation (draft 3.5)

| Draft requirement | What the run showed | Status |
|---|---|---|
| Delegator, delegatee, constraints, credential, state | Action, escrow script, 5 AP3X per payment, 20 per 24 h, 24 h expiry, no sub-delegation | validated |
| Delegator can withdraw the grant | A burned the delegation token alone | validated |
| Verified at use, not from the agent's own account | In-limit hire passed; 7 AP3X hire refused. But the refusals came from Apex's hosted builder, which is advisory | partial |
| Chain-side enforcement | Validator source read in `Apex-Fusion/agents-marketplace`; not run, deployed script not confirmed, no rejected transaction forced on-chain. Apex states the vault contract checks the per-transaction and per-period limits on-chain, so that a transaction built without the builder is rejected by the nodes | partial |
| Counterparties as a constraint | Not tested. Resources name the escrow script, not a supplier, so "hire outside the grant" is probably a client check, not a chain refusal | not tested |
| Multi-hop narrowing, with a revocation time bound per hop | Not tested | not tested |
| Root issuance | Not tested | not tested |

Single hop, single delegate works. The enforcement point is the open question. Apex's stated
position is that the vault contract
([`vault/handlers.ak`](https://github.com/Apex-Fusion/agents-marketplace/blob/main/contracts/identity-marketplace/lib/identity_marketplace/vault/handlers.ak))
enforces both limits and that the builder checks first only so that the refusal can name the
rule; a node-side check (the node judging the transaction and returning the contract's own
refusal) is a requested option on the vendor's tool. From source, the
vault handler and delegation chain check that the delegation is a reference input, the delegate
signed, the action and resource are covered, the time window holds, the delegate record is
Active, `amount <= per_tx` and `spent <= total`. It was not confirmed that the deployed script
matches the repository.

### 6.6 Revocability (draft 3.6)

| Draft requirement | What the run showed | Status |
|---|---|---|
| Available to the principal or accountable party, without the agent | Undelegate and identity revoke each signed by A alone | validated |
| Targets a specific credential or delegation | Delegation burned separately from identity | validated |
| Revoked authority stops being usable | Builder refused B at once; new delegation to a revoked B refused. Both refusals came from the advisory builder, not from a chain rejection | partial |
| Propagates within a bounded time window | Resolver showed suspended at about 20 s and revoked at about 2.5 min, which Apex states follows its method rule (30 confirmations, about 2 minutes). No per-path table of bounds is published yet, and only the resolver path was timed | partial |
| Logged in a tamper-evident record | Ledger records it publicly; log review not tested | partial |
| Cascade to all subagents in the delegation tree | No subagent in the run | not tested |
| Holds across organisational and trust-domain boundaries | No push of revocation to outside systems was observed; the supplier receipt and payment were not affected | not tested |

The off-switch works inside Vector. The draft's harder claims, cascade and cross-domain, were
not reached.

## 7. Observations and operational lessons

### 7.1 Builder checks are advisory

Both refusals (over-limit, no live delegation) came from the hosted builder. A client that
skips the builder must be stopped by the validators. The run did not force a rejected
transaction onto the chain, which would risk funds, so that case is open.

### 7.2 Revocation timing is observable but not specified

Three views gave three answers: the builder refused immediately, the resolver showed
`suspended (deactivationPending)` at about 20 s, and showed `revoked` at about 2.5 min. A
relying party using only the resolver would have a window of minutes. Apex states that this
follows its method text: a revocation shows as suspended once it is in a block and becomes final
after 30 confirmations (about 2 minutes), and a table of the bound for each path is planned. The
draft asks for bounded propagation; the run suggests the bound should say *which view* of
revocation it applies to (issuer record, builder, resolver, relying party cache).

### 7.3 Revocation does not unwind signed work

The supplier's receipt and the 3 AP3X payment were not invalidated when B was revoked. No
`invalid_from` was set, and the receipt was not re-verified afterwards. Whether prior signed work should be marked invalid, and from when, is a
policy question the draft could address.

### 7.4 Tombstones and deposits

Per the vendor's documentation, identity revocation is irreversible and the reason code is
public permanently; reversal was not attempted. The record becomes a tombstone with keys and
parties cleared. Also per the documentation, B's 10 AP3X deposit stays locked in the record until it is reclaimed; the reclaim was not tried, so it is unknown who
can perform it once keys and parties are cleared.

### 7.5 Other practical notes

- Builds have a validity window; check the clock before signing and rebuild if it lapsed.
- Naming A as B's accountable party needed A's key hash and A's signature on B's registration.
- A delegate key must be listed on the delegate record first (and, per the documentation, serves
  one live delegation).
- No detection of a compromised or misbehaving agent was exercised in the run, since misbehaviour
  was triggered by hand; an operator needs a way to decide when to revoke.

## 8. Suggested points for the working group

These are questions the run raised, offered for discussion, not conclusions:

1. **Propagation bound:** should the draft say which observation point the revocation time
   bound applies to?
2. **Signed work after revocation:** should there be a way to bound or invalidate work signed
   before revocation, and from when?
3. **Counterparties:** the delegation named the marketplace contract, not a supplier, so "only
   these suppliers" was not expressible. Should a counterparty limit be part of the delegation and
   checked when it is used, or left to the agent's own code?
4. **Approval attestation:** the principal's signature on the delegation was present but no
   separate consent attestation existed. Is a signed delegation enough, or is a distinct
   approval record expected?
5. **Cross-domain revocation:** no push of revocation outside the registry was observed. This is the
   case a neutral registry would be needed for, and it was not reached.

## 9. Not tested, and how it could be extended

- Cascade to subagents and multi-hop narrowing with a per-hop revocation bound.
- Attestation records (attest, contest, withdraw) and the six attestation kinds.
- Key rotation, succession, and a multi-party accountability chain.
- Running the on-chain enforcement path, and confirming the deployed validators match the
  repository.
- Cross-registry resolution and cross-domain revocation.
- Reclaiming the revoked agent's deposit.
- A baseline of the same scenario on a conventional identity provider, so the comparison is
  measured and not assumed.

## Appendix A. Setup scripts

The scripts below are abridged (header comments removed). Save each as the path in its heading
and run from the working directory described in 4.3.

### A.1 `signer/Dockerfile`

```dockerfile
# Pinned Vector signer, built from the npm tarball only after its integrity hash matches.
# Runtime: run with --network none (the signer needs no network unless VECTOR_SIGNER_OGMIOS_URL is set).
FROM node:22-slim
ARG PKG=@apexfusion/vector-mcp-signer@3.0.0
ARG EXPECTED=sha512-In/zu57cD9PvnnkrM+Yb/bxw6m2+5a3wSqYIeFKAjljbmR5OdWPmyGTa+q8WIz7D9agf18a0GBW+edbpBEs3MA==
WORKDIR /tmp/build
RUN set -e; \
    TGZ=$(npm pack "$PKG" --silent); \
    GOT="sha512-$(node -e 'const c=require("crypto"),f=require("fs");console.log(c.createHash("sha512").update(f.readFileSync(process.argv[1])).digest("base64"))' "$TGZ")"; \
    echo "expected $EXPECTED"; echo "got      $GOT"; \
    [ "$GOT" = "$EXPECTED" ] || { echo "INTEGRITY MISMATCH"; exit 1; }; \
    npm install -g --ignore-scripts "./$TGZ"; \
    rm -rf /tmp/build
USER node
ENTRYPOINT ["vector-mcp-signer"]
```

### A.2 `scripts/keygen-isolated.sh`

Run this yourself in a normal terminal. The output contains the private key.

```bash
#!/usr/bin/env bash
set -euo pipefail

PKG="@apexfusion/vector-mcp-signer@3.0.0"
EXPECTED="sha512-In/zu57cD9PvnnkrM+Yb/bxw6m2+5a3wSqYIeFKAjljbmR5OdWPmyGTa+q8WIz7D9agf18a0GBW+edbpBEs3MA=="
IMAGE="node:22-slim"

docker run --rm -it \
  --read-only \
  --tmpfs /tmp:rw,exec,size=512m \
  --user node \
  --cap-drop ALL \
  --security-opt no-new-privileges \
  --pids-limit 256 \
  --memory 1g \
  -e HOME=/tmp/home \
  -e npm_config_cache=/tmp/npm-cache \
  -e npm_config_ignore_scripts=true \
  -e npm_config_update_notifier=false \
  -e PKG="$PKG" -e EXPECTED="$EXPECTED" \
  "$IMAGE" sh -c '
    set -e
    mkdir -p /tmp/home /tmp/work && cd /tmp/work
    TGZ=$(npm pack "$PKG" --silent)
    GOT="sha512-$(node -e "const c=require(\"crypto\"),f=require(\"fs\");console.log(c.createHash(\"sha512\").update(f.readFileSync(process.argv[1])).digest(\"base64\"))" "$TGZ")"
    echo "expected: $EXPECTED"
    echo "got:      $GOT"
    [ "$GOT" = "$EXPECTED" ] || { echo "INTEGRITY MISMATCH - not running keygen"; exit 1; }
    echo "integrity OK - generating key (copy it to your password manager now)"
    echo
    npx -y "$PKG" keygen
  '
```

### A.3 `scripts/run-signer.sh`

```bash
#!/usr/bin/env bash
# Usage: run-signer.sh <env-file>   e.g. run-signer.sh .env.signer-main-a
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENVFILE="$ROOT/${1:?env file name}"
[ -f "$ENVFILE" ] || { echo "missing $ENVFILE" >&2; exit 1; }
mkdir -p "$ROOT/runs/audit"
exec docker run --rm -i \
  --network none \
  --read-only \
  --tmpfs /tmp:rw,size=64m \
  --cap-drop ALL \
  --security-opt no-new-privileges \
  --pids-limit 128 --memory 512m \
  --env-file "$ENVFILE" \
  -v "$ROOT/runs/audit:/audit" \
  vector-signer:3.0.0
```

## Appendix B. Transaction record (mainnet)

| Step | Full transaction hash |
|---|---|
| 1 Register principal | `25c64e06d343153f76c31b0651b77559b044f158e26a8d0c011c9d50127d3f27` |
| 2 Register coordinator | `cdf1122017899142177532b49fe9c48ed87f9dd4ce9aed07cb06db2512792f49` |
| 3 List delegation key | `14c9ae97d8477b1ba0baa461dce9620b66cce98250132886c69087740b3d4d66` |
| 4 Delegate | `a57f27222557bcc9ad0a2b004efee84593ec1bf81e62ba6dbc6fda4f87ad3cd5` |
| 5 Open vault | `09d7e51124ea8c21a2686f0102b574b4a60e1a9b6c79f9923ebe3c04d81ed0e2` |
| 6a Escrow post | `c72af1befde21c6a043da902464af788384d474343217d533ca4c3c124e786b0` |
| 6b Accept | `35bcdb3fc96d3147e32e942a908f4ad558c1adb04c880f6793638c3de63e979a` |
| 8 Undelegate | `853979a1c6e8cc514985f40e897a9bb45bb21a5da7c77aed9b7f9ddcf35e1073` |
| 10 Close vault | `3eab4fddb4c0962c0e6a1fc372c3692e098399cc5289a4f6633673e56af7e6f9` |
| 11 Revoke identity | `9c83f3a269bed7de70f27427df7cc6ce4787a770a2c9a9fcb5dd9439a1378fc3` |

Testnet groundwork (2026-11-16): 5 AP3X self-send,
`38d94e95e045087e06c0d9806f44c62c5f7be46a594d49e4f271375860a9c6d9`.

## Appendix C. Cost (builder-estimated fees, AP3X)

| Step | Fee | Locked or moved |
|---|---|---|
| Register principal | 0.4357 | 10 deposit |
| Register coordinator | 0.4436 | 10 deposit |
| List delegation key | 0.6573 | none |
| Delegate | 0.4068 | 2.23 locked, returned on undelegate |
| Open vault | 0.1714 | 20 into vault |
| Hire (escrow post) | 0.5103 | 4 locked |
| Accept | 0.5017 | supplier received 3, about 1.07 back to the vault |
| Undelegate | 0.4232 | 2.23 returned |
| Close vault | 0.5161 | 17.07 returned |
| Revoke identity | 0.6515 | deposit stays in record |
| **Total** | **about 4.72** | supplier received 3 |

## Appendix D. Sources

Statements attributed to Apex above as "Apex states" were made by the vendor in the working
group's Discord channel after the presentation; they were checked against the public source where
noted, and otherwise not independently tested. The `versionTime` query in 6.1 was run by the
author after the run.

- Working group: https://github.com/aaif/wg-identity-and-trust
- Reference Architecture working document (draft as of 2026-11-16; section numbers may have
  moved): https://docs.google.com/document/d/1nu4k_6zBgyEowLphuuaNrn6TnQbgeJm7FMkD7R-EXiA/edit?tab=t.0
- Conformance cases: https://github.com/aaif/wg-identity-and-trust/issues/22
- Hosted MCP server and tool descriptions: https://github.com/Apex-Fusion/mcp-server
- Marketplace and validator source read: https://github.com/Apex-Fusion/agents-marketplace
  (`vault/handlers.ak`, `delegation/chain.ak`)
- Service agents and hire guide: https://github.com/Apex-Fusion/vector-service-agents
- Supplier template: https://github.com/Apex-Fusion/vector-agent-template
