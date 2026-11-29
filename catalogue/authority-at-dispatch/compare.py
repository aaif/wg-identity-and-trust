"""Read every case record of a published authority-at-dispatch suite with the pinned reader,
and compare each decision with the outcome the implementation signed for that record.

    python compare.py SUITE_DIR --expect N [--summary FILE]
    python compare.py SUITE_DIR --expect N --self-test

SUITE_DIR is a suite laid out as Proofable publishes it: `SHA256SUMS`, `manifest.json`,
`portable-proofs.json` and `cases/<id>/record.json` with the dispatched payload beside it.

The comparison fails, and names each record it fails on, when:
- a file it reads is not listed in `SHA256SUMS`, or does not match its listed digest;
- the number of records is not N, or not the count `manifest.json` declares;
- the reader does not answer for a record (a crash, no JSON, a decision other than allow or
  deny, or an exit status that disagrees with the decision);
- a record's `signedDecision.qHash` names no signed envelope in `portable-proofs.json`, or the
  record's outcome differs from the envelope's;
- the reader's decision differs from the signed outcome.

Every record is read even after one fails, and the table carries every record. The envelopes'
signatures are not checked here; the suite's own `verify-portable-proofs.mjs` does that.

--self-test copies the suite, breaks it in seven ways, and checks that each break is reported
against the record it was made in, with every other record still read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

READER = [sys.executable, "-m", "agent_evidence_vectors.authoritydispatch"]
EXIT_FOR = {"allow": 0, "deny": 1}
SIGNED = {"ALLOW": "allow", "DENY": "deny"}
READER_TIMEOUT_S = 60
# What a reader of the table needs beside a record of the 23 November suite. Each note states a
# limit of the record itself, so agreement on that row is not read as more than it is.
NOTES = {
    "binding_veto": "the record holds the job admission only; the refusal of the protected "
                    "action is in a terminal receipt outside the record",
    "stale_authority-replay-1": "decided by the revocation; the evidence age is within the limit, "
                                "so the freshness check does not decide",
    "stale_authority-replay-2": "decided by the revocation; the evidence age is within the limit, "
                                "so the freshness check does not decide",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def listed_digests(suite: Path) -> dict[str, str]:
    digests = {}
    for line in (suite / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            digests[name.lstrip("*")] = digest
    return digests


def ask_reader(record: Path, reader: list[str]) -> tuple[dict | None, str]:
    """The reader's answer for one record, or None and why there is none."""
    try:
        out = subprocess.run([*reader, str(record), "--json"], capture_output=True, text=True,
                             timeout=READER_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"reader did not run: {exc}"
    last_err = (out.stderr.strip().splitlines() or ["no stderr"])[-1]
    try:
        answer = json.loads(out.stdout)
        decision, reason = answer["decision"], answer["reason"]
    except (ValueError, KeyError, TypeError):
        return None, f"reader gave no answer (exit {out.returncode}): {last_err}"
    if decision not in EXIT_FOR:
        return None, f"reader decision {decision!r} is neither allow nor deny"
    if EXIT_FOR[decision] != out.returncode:
        return None, f"reader exit {out.returncode} disagrees with its decision {decision}"
    return {"decision": decision, "reason": reason}, ""


def signed_outcomes(suite: Path) -> dict[str, str]:
    """qHash to outcome, read from the content of each signed authority-decision envelope."""
    outcomes = {}
    for envelope in json.loads((suite / "portable-proofs.json").read_text(encoding="utf-8")):
        content = json.loads(envelope["data"]["content"])
        if content.get("kind") == "agent-job-authority-decision":
            outcomes[envelope["qHash"]] = content["outcome"]
    return outcomes


def compare(suite: Path, expect: int, reader: list[str] = READER) -> tuple[list[dict], list[str]]:
    """One row per record and every problem found, each problem naming its record or file."""
    problems: list[str] = []
    records = sorted((suite / "cases").glob("*/record.json"))
    manifest = json.loads((suite / "manifest.json").read_text(encoding="utf-8"))
    declared = manifest.get("case_coverage", {}).get("expected")
    if len(records) != expect or len(records) != declared:
        problems.append(f"suite: {len(records)} records, expected {expect} "
                        f"(manifest.json declares {declared})")

    digests = listed_digests(suite)
    read = [suite / "manifest.json", suite / "portable-proofs.json"]
    for record in records:
        read.append(record)
        try:
            payload = json.loads(record.read_text(encoding="utf-8"))["dispatch"]["payloadFile"]
            read.append(record.parent / payload)
        except (ValueError, KeyError, TypeError):
            pass  # the reader reports this record below
    for path in read:
        name = path.relative_to(suite).as_posix()
        if name not in digests:
            problems.append(f"{name}: not listed in SHA256SUMS")
        elif not path.is_file():
            problems.append(f"{name}: listed in SHA256SUMS but missing")
        elif sha256(path) != digests[name]:
            problems.append(f"{name}: does not match its SHA256SUMS digest")

    outcomes = signed_outcomes(suite)
    rows = []
    for record in records:
        name = record.parent.name
        row = {"record": name, "decision": "-", "reason": "-", "age": "-", "signed": "-",
               "agree": "no", "note": NOTES.get(name, "")}
        rows.append(row)
        try:
            evidence = json.loads(record.read_text(encoding="utf-8"))["authorityEvidence"]
            row["age"] = f"{evidence['evidenceAgeSeconds']} / {evidence['maxAgeSeconds']}"
        except (ValueError, KeyError, TypeError):
            pass  # the reader reports this record below
        answer, why = ask_reader(record, reader)
        if answer is None:
            problems.append(f"{name}: {why}")
            row["reason"] = "reader failed"
        else:
            row.update(answer)
        try:
            signed = json.loads(record.read_text(encoding="utf-8"))["proofable"]["signedDecision"]
            qhash, claimed = signed["qHash"], signed["outcome"]
        except (ValueError, KeyError, TypeError):
            problems.append(f"{name}: record carries no signedDecision qHash and outcome")
            continue
        if qhash not in outcomes:
            problems.append(f"{name}: no signed authority decision {qhash} in portable-proofs.json")
            continue
        row["signed"] = outcomes[qhash]
        if claimed != outcomes[qhash]:
            problems.append(f"{name}: record says {claimed}, its signed envelope says "
                            f"{outcomes[qhash]}")
            continue
        if answer is not None:
            if SIGNED.get(outcomes[qhash]) == answer["decision"]:
                row["agree"] = "yes"
            else:
                problems.append(f"{name}: reader says {answer['decision']}, the signed outcome "
                                f"is {outcomes[qhash]}")
    return rows, problems


def table(rows: list[dict]) -> str:
    lines = ["| record | reader decision | deciding check | evidence age / limit (s) "
             "| signed outcome | agree | note |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {r['record']} | {r['decision']} | {r['reason']} | {r['age']} | {r['signed']} "
              f"| {r['agree']} | {r['note']} |" for r in rows]
    return "\n".join(lines)


def rewrite_sums(suite: Path) -> None:
    lines = [f"{sha256(suite / name)}  {name}" for name in listed_digests(suite)
             if (suite / name).is_file()]
    (suite / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


def edit_record(suite: Path, name: str, change) -> None:
    path = suite / "cases" / name / "record.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    change(record)
    path.write_text(json.dumps(record, indent=1), encoding="utf-8")


def self_test(suite: Path, expect: int) -> list[str]:
    """Break a copy of the suite in seven ways; return each break the comparison missed."""
    names = sorted(p.parent.name for p in (suite / "cases").glob("*/record.json"))
    first, last = names[0], names[-1]
    allowed = next(n for n in names
                   if json.loads((suite / "cases" / n / "record.json").read_text(
                       encoding="utf-8"))["proofable"]["signedDecision"]["outcome"] == "ALLOW")

    def flip_outcome(record: dict) -> None:
        signed = record["proofable"]["signedDecision"]
        signed["outcome"] = {"ALLOW": "DENY", "DENY": "ALLOW"}[signed["outcome"]]

    def revoke(record: dict) -> None:
        grant = record["delegation"][0]
        record["authorityEvidence"]["revokedGrants"] = [
            {"grantId": grant["grantId"], "revokedAt": grant["notBefore"]}]

    breaks = [
        ("the reader crashes", first, True, len(names),
         lambda s: edit_record(s, first, lambda r: r.pop("authorityEvidence"))),
        ("the reader disagrees with the signed outcome", allowed, True, len(names),
         lambda s: edit_record(s, allowed, revoke)),
        ("a record names no signed envelope", last, True, len(names),
         lambda s: edit_record(s, last, lambda r: r["proofable"]["signedDecision"].update(
             qHash="0x" + "0" * 64))),
        ("a record's outcome differs from its envelope", last, True, len(names),
         lambda s: edit_record(s, last, flip_outcome)),
        ("a record changed after SHA256SUMS", last, False, len(names),
         lambda s: edit_record(s, last, lambda r: r.update(decisionTime=r["decisionTime"]))),
        ("a payload is not listed in SHA256SUMS", last, False, len(names),
         lambda s: (s / "SHA256SUMS").write_text("".join(
             line for line in (s / "SHA256SUMS").read_text(encoding="utf-8").splitlines(True)
             if not line.rstrip().endswith(f"cases/{last}/dispatched.bin")), encoding="utf-8")),
        ("a record is missing", "suite", True, len(names) - 1,
         lambda s: shutil.rmtree(s / "cases" / first)),
    ]
    missed = []
    for label, culprit, resum, rows_left, apply in breaks:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp, "suite")
            shutil.copytree(suite, copy)
            apply(copy)
            if resum:
                rewrite_sums(copy)
            rows, problems = compare(copy, expect)
            named = [p for p in problems if p.startswith(f"{culprit}:")
                     or p.startswith(f"cases/{culprit}/")]
            others = [p for p in problems if p not in named]
            print(f"self-test, {label}: {len(rows)} records read; reported: {named or 'nothing'}")
            if not named or others or len(rows) != rows_left:
                missed.append(f"{label}: named {named}, other problems {others}, "
                              f"{len(rows)} records read, expected {rows_left}")
    return missed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("suite", type=Path)
    parser.add_argument("--expect", type=int, required=True, help="the number of case records")
    parser.add_argument("--summary", type=Path, help="append the table to this Markdown file")
    parser.add_argument("--self-test", action="store_true",
                        help="check that broken copies of the suite are reported per record")
    args = parser.parse_args(argv)
    if args.self_test:
        missed = self_test(args.suite, args.expect)
        for line in missed:
            print(f"MISSED: {line}")
        return 1 if missed else 0
    rows, problems = compare(args.suite, args.expect)
    agreed = sum(r["agree"] == "yes" for r in rows)
    report = (f"{agreed} of {len(rows)} records: the reader's decision equals the signed outcome "
              f"(signatures not checked here).\n\n{table(rows)}\n")
    print(report)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as out:
            out.write(f"### Proofable records at {os.environ.get('PROOFABLE_COMMIT', '?')[:8]}\n\n"
                      f"{report}\n")
            out.writelines(f"- {p}\n" for p in problems)
    for problem in problems:
        print(f"FAIL {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
