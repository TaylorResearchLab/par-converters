#!/usr/bin/env python3
"""Run a pinned DisMech corpus translation and write a reproducibility log."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], log: list[str], cwd: Path) -> None:
    rendered = " ".join(command)
    log.append(f"$ {rendered}")
    process = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    if process.stdout:
        log.append(process.stdout.rstrip())
    if process.stderr:
        log.append(process.stderr.rstrip())
    log.append(f"exit: {process.returncode}")
    log.append("")
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--profile", type=Path, default=root / "profiles" / "dismech.source-profile.yaml")
    parser.add_argument("--schema", type=Path, default=root / "schema" / "JKG_Schema.json")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--sample", type=int, help="development sample only; omit for a release-wide run")
    args = parser.parse_args()

    work_dir = args.work_dir.resolve()
    report_dir = args.report_dir.resolve()
    corpus_dir = work_dir / "corpus"
    manifest = corpus_dir / "corpus_manifest.json"

    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    log: list[str] = [
        "DISMECH -> JKG PAR TRANSLATION RUN",
        f"generated_utc: {datetime.now(timezone.utc).isoformat()}",
        f"python: {platform.python_version()}",
        f"requested_ref: {args.ref}",
        "scope: JKG schema conformance and translator mechanics only; no scientific-content validation.",
        "",
        "FILE SHA-256",
    ]

    pinned_files = [
        root / "code" / "dismech_to_par.py",
        root / "code" / "fetch_corpus.py",
        root / "code" / "corpus_report.py",
        root / "code" / "schema_negative_controls.py",
        args.profile.resolve(),
        args.schema.resolve(),
    ]
    for path in pinned_files:
        log.append(f"{sha256_file(path)}  {path.relative_to(root)}")
    log.append("")

    fetch_command = [
        sys.executable,
        str(root / "code" / "fetch_corpus.py"),
        "--ref",
        args.ref,
        "--out",
        str(corpus_dir),
        "--manifest",
        str(manifest),
        "--workers",
        str(args.workers),
        "--clean",
    ]
    if args.sample is not None:
        fetch_command.extend(["--sample", str(args.sample)])

    failure: Exception | None = None
    try:
        run(fetch_command, log, root)

        run(
            [
                sys.executable,
                str(root / "code" / "corpus_report.py"),
                str(corpus_dir),
                "--manifest",
                str(manifest),
                "--profile",
                str(args.profile.resolve()),
                "--schema",
                str(args.schema.resolve()),
                "--out-dir",
                str(report_dir),
            ],
            log,
            root,
        )

        first_record = sorted(corpus_dir.glob("*.yaml"))[0]
        resolved_commit = json.loads(manifest.read_text(encoding="utf-8"))["resolved_commit_sha"]
        run(
            [
                sys.executable,
                str(root / "code" / "schema_negative_controls.py"),
                "--record",
                str(first_record),
                "--profile",
                str(args.profile.resolve()),
                "--schema",
                str(args.schema.resolve()),
                "--release",
                resolved_commit,
            ],
            log,
            root,
        )

        shutil.copy2(manifest, report_dir / "corpus_manifest.json")
        log.append("result: PASS")
    except Exception as exc:
        failure = exc
        log.append(f"result: FAIL ({type(exc).__name__}: {exc})")
    finally:
        (report_dir / "RUN_LOG.txt").write_text("\n".join(log) + "\n", encoding="utf-8")

    if failure:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
