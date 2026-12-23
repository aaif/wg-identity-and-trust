"""Read every case record of a published authority-at-dispatch suite with the pinned reader,
and compare each decision with the outcome the implementation signed for that record.

    python compare.py SUITE_DIR --expect N [--summary FILE]
    python compare.py SUITE_DIR --expect N --self-test

SUITE_DIR is a suite laid out as Proofable publishes it: `SHA256SUMS`, `manifest.json`,
`trace.jsonl`, `portable-proofs.json` and `cases/<id>/record.json` with the dispatched payload
beside it.

Each record is tied to one signed authority-decision envelope in `portable-proofs.json`: the
envelope whose qHash the record names. `trace.jsonl` must list that qHash for the case that lists
the record, and the envelope's signed time, payload digest, status read time and status age limit
must equal the record's decisionTime, payloadSha256 (and the payload's own digest), observedAt
and maxAgeSeconds, the fields each record's `proofable.sources` says they come from. No two
records may name one envelope, and no qHash may appear twice in `portable-proofs.json`.

The comparison fails, and names each record or file it fails on, when:
- a file it reads is not listed in `SHA256SUMS`, or does not match its listed digest;
- the number of records is not N or not the count `manifest.json` declares, the number of
  envelopes is not the count `manifest.json` declares, or `trace.jsonl` lists a record the suite
  does not hold;
- a record cannot be read (not a file, not a JSON object, or a payload path outside its case
  directory);
- the reader does not answer for a record (a crash, no JSON, a decision other than "allow" or
  "deny", or an exit status that disagrees with the decision);
- a record is not tied to its envelope as above, or its outcome differs from the envelope's;
- the reader's decision differs from the signed outcome;
- a `stale_authority` record is decided by anything other than the revocation (`grant_revoked`),
  which is how the pinned suite decides both of them.

Every record is read even after one fails, and the table carries every record. The envelopes'
signatures are not checked here; the suite's own `verify-portable-proofs.mjs` does that.

The run inventory lists every envelope `portable-proofs.json` publishes, not only the ones a case
record names: its relation (authority decision or job outcome), the `trace.jsonl` line and case that
list it, the case record that names it or "no case file", and the job (attempt) it belongs to. An
envelope that has no case file, such as the job outcome of the ordered post-revocation probe, stays
in the inventory with its attempt and its source. The comparison also fails when `manifest.json`
lists an envelope that is not published, when `portable-proofs.json` publishes one the manifest does
not list, and when no `trace.jsonl` line lists a manifest envelope.

--self-test copies the suite, breaks it in fifteen ways, and checks that each break is reported
against the record or file it was made in, with every record still read.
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
from datetime import datetime
from pathlib import Path

READER = [sys.executable, "-m", "agent_evidence_vectors.authoritydispatch"]
EXIT_FOR = {"allow": 0, "deny": 1}
SIGNED = {"ALLOW": "allow", "DENY": "deny"}
READER_TIMEOUT_S = 60
DECISION_KIND = "agent-job-authority-decision"
# Cases the pinned suite decides by the revocation, and the reason the reader must give for them.
DECIDED_BY = {"stale_authority": "grant_revoked"}


class Unreadable(Exception):
    """A suite file that cannot be read in the layout the suite declares."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path, kind: type) -> dict | list:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Unreadable(f"not readable as JSON ({type(exc).__name__})") from exc
    if not isinstance(value, kind):
        raise Unreadable(f"holds a JSON {type(value).__name__}, not a JSON {kind.__name__}")
    return value


def listed_digests(suite: Path, problems: list[str]) -> dict[str, str]:
    digests = {}
    try:
        lines = (suite / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as exc:
        problems.append(f"SHA256SUMS: not readable ({type(exc).__name__})")
        return digests
    for line in lines:
        if line.strip():
            digest, _, name = line.partition(" ")
            digests[name.strip().lstrip("*")] = digest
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
    if not isinstance(decision, str) or decision not in EXIT_FOR or not isinstance(reason, str):
        return None, f"reader answer {decision!r}, {reason!r} is not allow or deny with a reason"
    if EXIT_FOR[decision] != out.returncode:
        return None, f"reader exit {out.returncode} disagrees with its decision {decision}"
    return {"decision": decision, "reason": reason}, ""


def load_record(record: Path) -> tuple[dict | None, Path | None, str]:
    """The record, its dispatched payload, and why either is missing ("" when neither is)."""
    try:
        data = read_json(record, dict)
    except Unreadable as exc:
        return None, None, f"record.json {exc}"
    dispatch = data.get("dispatch")
    name = dispatch.get("payloadFile") if isinstance(dispatch, dict) else None
    if not isinstance(name, str) or not name:
        return data, None, "record names no dispatch.payloadFile"
    payload = record.parent / name
    try:
        inside = payload.resolve().is_relative_to(record.parent.resolve())
    except (OSError, ValueError, RuntimeError):
        inside = False
    if not inside:
        return data, None, f"payloadFile {name!r} is outside the case directory"
    return data, payload, ""


def signed_decisions(suite: Path, problems: list[str]) -> tuple[dict[str, dict], set[str], int]:
    """qHash to the signed content of each authority-decision envelope, the qHashes published
    more than once, and the number of envelopes."""
    try:
        envelopes = read_json(suite / "portable-proofs.json", list)
    except Unreadable as exc:
        problems.append(f"portable-proofs.json: {exc}")
        return {}, set(), 0
    decisions: dict[str, dict] = {}
    seen: set[str] = set()
    repeated: set[str] = set()
    for index, envelope in enumerate(envelopes):
        try:
            qhash = envelope["qHash"]
            content = json.loads(envelope["data"]["content"])
            signed_ms = envelope["signedTimestamp"]
            if not isinstance(qhash, str) or not isinstance(content, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            problems.append(f"portable-proofs.json: envelope {index} has no qHash, signed "
                            "content and signed time")
            continue
        if qhash in seen:
            repeated.add(qhash)
        seen.add(qhash)
        if content.get("kind") == DECISION_KIND:
            decisions[qhash] = {**content, "signedTimestamp": signed_ms}
    for qhash in sorted(repeated):
        problems.append(f"portable-proofs.json: envelope {qhash} is published more than once")
    return decisions, repeated, len(envelopes)


def trace_cases(suite: Path, problems: list[str]) -> dict[str, tuple[str, set[str]]]:
    """Record path to its case id and the authority-decision qHashes trace.jsonl lists for it."""
    cases: dict[str, tuple[str, set[str]]] = {}
    try:
        lines = (suite / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as exc:
        problems.append(f"trace.jsonl: not readable ({type(exc).__name__})")
        return cases
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            case_id = entry["case_id"]
            paths = list(entry.get("v1_records") or [])
            hashes = list(entry.get("authority_decision_qHashes") or [])
            hashes += [entry[key] for key in ("authority_decision_qHash",
                                              "next_authority_decision_qHash") if entry.get(key)]
            if not all(isinstance(x, str) for x in [case_id, *paths, *hashes]):
                raise TypeError
        except (ValueError, KeyError, TypeError, AttributeError):
            problems.append(f"trace.jsonl: line {number} is not a case entry")
            continue
        for path in paths:
            if path in cases:
                problems.append(f"trace.jsonl: {path} is listed by more than one case")
            cases[path] = (case_id, set(hashes))
    return cases


def epoch_ms(stamp: object) -> int:
    if not isinstance(stamp, str):
        raise TypeError(f"{stamp!r} is not a timestamp")
    return round(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() * 1000)


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def seconds_ms(value: object) -> int | float:
    if not is_number(value):
        raise TypeError(f"{value!r} is not a number of seconds")
    return value * 1000


def tie_mismatches(data: dict, signed: dict, payload: Path | None) -> list[str]:
    """Each way the record's own values differ from the envelope it names."""
    mismatches = []
    try:
        evidence = data["authorityEvidence"]
        pairs = [
            ("decisionTime", epoch_ms(data["decisionTime"]), "signed time",
             signed["signedTimestamp"]),
            ("approvedAction.payloadSha256", data["approvedAction"]["payloadSha256"],
             "argsDigest", signed["argsDigest"]),
            ("authorityEvidence.observedAt", epoch_ms(evidence["observedAt"]), "statusReadAtMs",
             signed["statusReadAtMs"]),
            ("authorityEvidence.maxAgeSeconds", seconds_ms(evidence["maxAgeSeconds"]),
             "maxStatusAgeMs", signed["maxStatusAgeMs"]),
        ]
    except (ValueError, KeyError, TypeError) as exc:
        return [f"record and envelope fields cannot be compared ({type(exc).__name__} {exc})"]
    for ours, value, theirs, expected in pairs:
        if value != expected:
            mismatches.append(f"{ours} gives {value}, the envelope's {theirs} is {expected}")
    if payload is not None and payload.is_file() and sha256(payload) != signed["argsDigest"]:
        mismatches.append(f"{payload.name} does not hash to the envelope's argsDigest")
    return mismatches


def trace_entries(suite: Path) -> dict[str, dict]:
    """qHash to the trace.jsonl line, case and job that list it (decisions and terminal receipts)."""
    listed: dict[str, dict] = {}
    try:
        lines = (suite / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return listed
    for number, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
            case_id = entry["case_id"]
            hashes = list(entry.get("authority_decision_qHashes") or [])
            hashes += [entry[key] for key in ("authority_decision_qHash",
                                              "next_authority_decision_qHash") if entry.get(key)]
            receipt = entry.get("terminal_receipt")
            if isinstance(receipt, dict) and isinstance(receipt.get("qHash"), str):
                hashes.append(receipt["qHash"])
            job = entry.get("job_id")
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # compare() reports the line through trace_cases
        for qhash in hashes:
            if isinstance(qhash, str):
                listed.setdefault(qhash, {"line": number, "case": case_id, "job": job})
    return listed


def inventory(suite: Path, named: dict[str, list[str]], problems: list[str]) -> list[dict]:
    """One row per envelope portable-proofs.json publishes, whether or not a case record names it."""
    try:
        envelopes = read_json(suite / "portable-proofs.json", list)
        manifest = read_json(suite / "manifest.json", dict)
        references = manifest["portable_proofs"]["references"]
        listed = {r["qHash"]: r for r in references}
        published = [e["qHash"] for e in envelopes]
    except (Unreadable, KeyError, TypeError):
        return []  # the unreadable file is reported by compare()
    traced = trace_entries(suite)
    rows = []
    for qhash in published:
        reference = listed.get(qhash)
        entry = traced.get(qhash)
        if reference is None:
            problems.append(f"portable-proofs.json: publishes envelope {qhash}, which "
                            "manifest.json lists for no case")
        elif entry is None:
            problems.append(f"trace.jsonl: no line lists envelope {qhash} "
                            f"({reference.get('relation')}, manifest case "
                            f"{reference.get('case_id')})")
        rows.append({
            "envelope": qhash[:12], "relation": (reference or {}).get("relation", "unlisted"),
            "trace": f"line {entry['line']}, {entry['case']}" if entry else "no line",
            "manifest case": (reference or {}).get("case_id", "-"),
            "case file": ", ".join(named.get(qhash, [])) or "no case file",
            "attempt": (entry or {}).get("job") or "no job (refused before dispatch)"})
    for qhash in sorted(set(listed) - set(published)):
        problems.append(f"portable-proofs.json: manifest.json lists envelope {qhash}, which "
                        "is not published")
    return rows


def compare(suite: Path, expect: int, reader: list[str] = READER
            ) -> tuple[list[dict], list[str], dict[str, int], list[dict]]:
    """One row per record, every problem found (each naming its record or file), the counts and
    the run inventory."""
    problems: list[str] = []
    records = sorted((suite / "cases").glob("*/record.json"))
    try:
        manifest = read_json(suite / "manifest.json", dict)
    except Unreadable as exc:
        problems.append(f"manifest.json: {exc}")
        manifest = {}
    coverage = manifest.get("case_coverage")
    declared = coverage.get("expected") if isinstance(coverage, dict) else None
    if len(records) != expect or len(records) != declared:
        problems.append(f"suite: {len(records)} records, expected {expect} "
                        f"(manifest.json declares {declared})")

    loaded = {record: load_record(record) for record in records}
    digests = listed_digests(suite, problems)
    read = [suite / "manifest.json", suite / "portable-proofs.json", suite / "trace.jsonl"]
    for record, (_, payload, _) in loaded.items():
        read += [record] + ([payload] if payload is not None else [])
    for path in read:
        name = path.relative_to(suite).as_posix()
        if name not in digests:
            problems.append(f"{name}: not listed in SHA256SUMS")
        elif not path.is_file():
            problems.append(f"{name}: listed in SHA256SUMS but missing")
        elif sha256(path) != digests[name]:
            problems.append(f"{name}: does not match its SHA256SUMS digest")

    decisions, repeated, envelopes = signed_decisions(suite, problems)
    proofs = manifest.get("portable_proofs")
    published = proofs.get("count") if isinstance(proofs, dict) else None
    if envelopes != published:
        problems.append(f"portable-proofs.json: {envelopes} envelopes, manifest.json declares "
                        f"{published}")
    cases = trace_cases(suite, problems)
    held = {record.relative_to(suite).as_posix() for record in records}
    for path in sorted(set(cases) - held):
        problems.append(f"{Path(path).parent.name}: trace.jsonl lists {path}, which the suite "
                        "does not hold")

    named: dict[str, list[str]] = {}
    for record, (data, _, _) in loaded.items():
        try:
            qhash = data["proofable"]["signedDecision"]["qHash"]
            named.setdefault(qhash, []).append(record.parent.name)
        except (KeyError, TypeError):
            pass  # reported against the record below

    rows = []
    for record in records:
        name = record.parent.name
        first_problem = len(problems)
        row = {"record": name, "case": "-", "action": "-", "decision": "-", "reason": "-",
               "age": "-", "signed": "-", "agree": "no", "note": ""}
        rows.append(row)
        data, payload, why = loaded[record]
        if data is None:
            problems.append(f"{name}: {why}")
            row["reason"] = "record unreadable"
            continue
        if why:
            problems.append(f"{name}: {why}")
        case_id, case_hashes = cases.get(record.relative_to(suite).as_posix(), (None, set()))
        if case_id is None:
            problems.append(f"{name}: no case in trace.jsonl lists this record")
        else:
            row["case"] = case_id
        dispatch = data.get("dispatch")
        if isinstance(dispatch, dict) and isinstance(dispatch.get("tool"), str):
            row["action"] = dispatch["tool"]
        evidence = data.get("authorityEvidence")
        age = evidence.get("evidenceAgeSeconds") if isinstance(evidence, dict) else None
        limit = evidence.get("maxAgeSeconds") if isinstance(evidence, dict) else None
        numeric = is_number(age) and is_number(limit)
        if numeric:
            row["age"] = f"{age} / {limit}"

        answer, why = ask_reader(record, reader)
        if answer is None:
            problems.append(f"{name}: {why}")
            row["reason"] = "reader failed"
        else:
            row.update(answer)
            expected_reason = DECIDED_BY.get(case_id)
            if expected_reason and answer["reason"] != expected_reason:
                problems.append(f"{name}: case {case_id} is decided by {answer['reason']}, the "
                                f"pinned suite decides it by {expected_reason}")
            elif expected_reason and numeric and age <= limit:
                row["note"] = (f"decided by the revocation; evidence age {age} s is within the "
                               f"{limit} s limit, so the freshness check did not decide")

        try:
            signed = data["proofable"]["signedDecision"]
            qhash, claimed = signed["qHash"], signed["outcome"]
            if not isinstance(qhash, str):
                raise TypeError
        except (KeyError, TypeError):
            problems.append(f"{name}: record carries no signedDecision qHash and outcome")
            continue
        others = [other for other in named.get(qhash, []) if other != name]
        if others:
            problems.append(f"{name}: names envelope {qhash}, which {', '.join(others)} also "
                            "names")
        if qhash in repeated:
            problems.append(f"{name}: names envelope {qhash}, which portable-proofs.json "
                            "publishes more than once")
            continue
        if qhash not in decisions:
            problems.append(f"{name}: no signed authority decision {qhash} in portable-proofs.json")
            continue
        content = decisions[qhash]
        outcome = content.get("outcome") if isinstance(content.get("outcome"), str) else None
        if case_id is not None and qhash not in case_hashes:
            problems.append(f"{name}: envelope {qhash} is not one trace.jsonl lists for case "
                            f"{case_id}")
        problems += [f"{name}: {m}" for m in tie_mismatches(data, content, payload)]
        row["signed"] = str(outcome)
        if claimed != outcome or signed.get("reason") != content.get("reason"):
            problems.append(f"{name}: record says {claimed} {signed.get('reason')}, its signed "
                            f"envelope says {outcome} {content.get('reason')}")
        if answer is not None and SIGNED.get(outcome) != answer["decision"]:
            problems.append(f"{name}: reader says {answer['decision']}, the signed outcome is "
                            f"{outcome}")
        if answer is not None and len(problems) == first_problem:
            row["agree"] = "yes"
    counts = {"envelopes": envelopes, "decisions": len(decisions)}
    return rows, problems, counts, inventory(suite, named, problems)


def cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(rows: list[dict]) -> str:
    keys = ["record", "case", "action", "decision", "reason", "age", "signed", "agree", "note"]
    lines = ["| record | case | action | reader decision | deciding check "
             "| evidence age / limit (s) | signed outcome | agree | note |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += ["| " + " | ".join(cell(r[k]) for k in keys) + " |" for r in rows]
    return "\n".join(lines)


def inventory_table(rows: list[dict]) -> str:
    keys = ["envelope", "relation", "trace", "manifest case", "case file", "attempt"]
    lines = ["| envelope | relation | trace.jsonl | manifest case | case file | attempt (job) |",
             "| --- | --- | --- | --- | --- | --- |"]
    lines += ["| " + " | ".join(cell(r[k]) for k in keys) + " |" for r in rows]
    return "\n".join(lines)


def rewrite_sums(suite: Path) -> None:
    lines = [f"{sha256(suite / name)}  {name}" for name in listed_digests(suite, [])
             if (suite / name).is_file()]
    (suite / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_record(suite: Path, name: str) -> dict:
    return json.loads((suite / "cases" / name / "record.json").read_text(encoding="utf-8"))


def edit_record(suite: Path, name: str, change) -> None:
    path = suite / "cases" / name / "record.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    change(record)
    path.write_text(json.dumps(record, indent=1), encoding="utf-8")


# A reader that answers one record (named by its first argument) with a list for a decision and
# passes every other record to the pinned reader.
LIST_READER = """
import json, subprocess, sys
culprit, record, *rest = sys.argv[1:]
if f"/{culprit}/" in record.replace("\\\\", "/"):
    print(json.dumps({"decision": ["allow"], "reason": "authorized"}))
    raise SystemExit(0)
raise SystemExit(subprocess.run([*READER, record, *rest]).returncode)
""".replace("READER", repr(READER))


def self_test(suite: Path, expect: int) -> list[str]:
    """Break a copy of the suite in fifteen ways; return each break the comparison missed."""
    names = sorted(p.parent.name for p in (suite / "cases").glob("*/record.json"))
    outcome = {n: read_record(suite, n)["proofable"]["signedDecision"]["outcome"] for n in names}
    qhash = {n: read_record(suite, n)["proofable"]["signedDecision"]["qHash"] for n in names}
    case_of = {Path(path).parent.name: case for path, (case, _) in trace_cases(suite, []).items()}
    first, last = names[0], names[-1]
    allowed = [n for n in names if outcome[n] == "ALLOW"]
    same_case = next((a, b) for a in names for b in names
                     if a < b and case_of.get(a) == case_of.get(b) and outcome[a] == outcome[b])
    other_case = next((a, b) for a in allowed for b in allowed if case_of.get(a) != case_of.get(b))

    def flip_outcome(record: dict) -> None:
        signed = record["proofable"]["signedDecision"]
        signed["outcome"] = {"ALLOW": "DENY", "DENY": "ALLOW"}[signed["outcome"]]

    def revoke(record: dict) -> None:
        grant = record["delegation"][0]
        record["authorityEvidence"]["revokedGrants"] = [
            {"grantId": grant["grantId"], "revokedAt": grant["notBefore"]}]

    def name_envelope(of: str):
        return lambda record: record["proofable"]["signedDecision"].update(qHash=qhash[of])

    def publish_twice(s: Path) -> None:
        envelopes = json.loads((s / "portable-proofs.json").read_text(encoding="utf-8"))
        envelopes.append(next(e for e in envelopes if e["qHash"] == qhash[last]))
        (s / "portable-proofs.json").write_text(json.dumps(envelopes), encoding="utf-8")

    def record_as_directory(s: Path) -> None:
        (s / "cases" / last / "record.json").unlink()
        (s / "cases" / last / "record.json").mkdir()

    manifest_refs = json.loads((suite / "manifest.json").read_text(encoding="utf-8"))[
        "portable_proofs"]["references"]
    probe = next(r["qHash"] for r in manifest_refs
                 if r["case_id"].endswith("_ordered") and r["relation"] == "job-outcome")

    def drop_probe_envelope(s: Path) -> None:
        envelopes = json.loads((s / "portable-proofs.json").read_text(encoding="utf-8"))
        kept = [e for e in envelopes if e["qHash"] != probe]
        (s / "portable-proofs.json").write_text(json.dumps(kept), encoding="utf-8")

    def drop_probe_from_trace(s: Path) -> None:
        lines = (s / "trace.jsonl").read_text(encoding="utf-8").splitlines(True)
        (s / "trace.jsonl").write_text("".join(l.replace(probe, "0x" + "0" * 64) for l in lines),
                                       encoding="utf-8")

    outside = str((suite / "cases" / first / "dispatched.bin").resolve())
    list_reader = [sys.executable, "-c", LIST_READER, last]
    # (what breaks, the records or files it must be reported against, re-sum SHA256SUMS,
    #  records the table must still carry, the change, the reader)
    breaks = [
        ("the reader crashes", [first], True, len(names),
         lambda s: edit_record(s, first, lambda r: r.pop("authorityEvidence")), READER),
        ("the reader disagrees with the signed outcome", [allowed[0]], True, len(names),
         lambda s: edit_record(s, allowed[0], revoke), READER),
        ("the reader answers with a list for a decision", [last], True, len(names),
         lambda s: None, list_reader),
        ("a record names no signed envelope", [last], True, len(names),
         lambda s: edit_record(s, last, lambda r: r["proofable"]["signedDecision"].update(
             qHash="0x" + "0" * 64)), READER),
        ("a record names another case's envelope with the same outcome", list(other_case), True,
         len(names), lambda s: edit_record(s, other_case[0], name_envelope(other_case[1])),
         READER),
        ("a record names another record's envelope in its own case", list(same_case), True,
         len(names), lambda s: edit_record(s, same_case[1], name_envelope(same_case[0])),
         READER),
        ("an envelope is published twice", ["portable-proofs.json", last], True, len(names),
         publish_twice, READER),
        ("a record's outcome differs from its envelope", [last], True, len(names),
         lambda s: edit_record(s, last, flip_outcome), READER),
        ("a record names a payload outside its case directory", [last], True, len(names),
         lambda s: edit_record(s, last, lambda r: r["dispatch"].update(payloadFile=outside)),
         READER),
        ("a record.json is a directory", [last], True, len(names), record_as_directory, READER),
        ("a record changed after SHA256SUMS", [last], False, len(names),
         lambda s: edit_record(s, last, lambda r: r.update(decisionTime=r["decisionTime"])),
         READER),
        ("a payload is not listed in SHA256SUMS", [last], False, len(names),
         lambda s: (s / "SHA256SUMS").write_text("".join(
             line for line in (s / "SHA256SUMS").read_text(encoding="utf-8").splitlines(True)
             if not line.rstrip().endswith(f"cases/{last}/dispatched.bin")), encoding="utf-8"),
         READER),
        ("a record is missing", ["suite", first], True, len(names) - 1,
         lambda s: shutil.rmtree(s / "cases" / first), READER),
        ("the probe's job outcome is not published", ["portable-proofs.json"], True, len(names),
         drop_probe_envelope, READER),
        ("no trace line lists the probe's job outcome", ["trace.jsonl"], True, len(names),
         drop_probe_from_trace, READER),
    ]
    missed = []
    for label, culprits, resum, rows_left, apply, reader in breaks:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp, "suite")
            shutil.copytree(suite, copy)
            apply(copy)
            if resum:
                rewrite_sums(copy)
            rows, problems, _, _ = compare(copy, expect, reader)
            hit = {c: [p for p in problems if p.startswith((f"{c}:", f"cases/{c}/"))]
                   for c in culprits}
            named = [p for found in hit.values() for p in found]
            others = [p for p in problems if p not in named]
            print(f"self-test, {label}: {len(rows)} records read; reported: {named or 'nothing'}")
            if not all(hit.values()) or others or len(rows) != rows_left:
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
    rows, problems, counts, run_inventory = compare(args.suite, args.expect)
    agreed = sum(r["agree"] == "yes" for r in rows)
    report = (f"{agreed} of {len(rows)} records: the record is tied to its own signed envelope "
              "and the reader's decision equals that envelope's outcome (signatures not checked "
              f"here). portable-proofs.json publishes {counts['envelopes']} envelopes, "
              f"{counts['decisions']} of them authority decisions.\n\n{table(rows)}\n\n"
              f"Run inventory, every published envelope ({len(run_inventory)}):\n\n"
              f"{inventory_table(run_inventory)}\n")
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
