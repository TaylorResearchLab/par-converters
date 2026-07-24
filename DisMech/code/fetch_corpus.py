#!/usr/bin/env python3
"""Fetch a complete, pinned DisMech disorder corpus and write a manifest.

The script resolves an exact Git ref, enumerates files through the recursive Git
tree API, and downloads each YAML from that same ref. It deliberately does not
use the GitHub directory Contents API because that endpoint caps directory
listings at 1,000 entries.
"""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


OWNER = "monarch-initiative"
REPO = "dismech"
API_ROOT = f"https://api.github.com/repos/{OWNER}/{REPO}"
RAW_ROOT = f"https://raw.githubusercontent.com/{OWNER}/{REPO}"
USER_AGENT = "TaylorResearchLab-par-converters"


class FetchError(RuntimeError):
    """Raised when the requested corpus cannot be pinned and fetched exactly."""


def request_bytes(url: str, *, token: str | None = None, timeout: int = 120) -> bytes:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise FetchError(f"GitHub request failed ({exc.code}) for {url}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise FetchError(f"GitHub request failed for {url}: {exc.reason}") from exc


def request_json(url: str, *, token: str | None = None) -> dict[str, Any]:
    return json.loads(request_bytes(url, token=token).decode("utf-8"))


def resolve_ref(ref: str, *, token: str | None = None) -> tuple[str, str]:
    encoded_ref = urllib.parse.quote(ref, safe="")
    commit = request_json(f"{API_ROOT}/commits/{encoded_ref}", token=token)
    try:
        return str(commit["sha"]), str(commit["commit"]["tree"]["sha"])
    except (KeyError, TypeError) as exc:
        raise FetchError(f"unexpected commit response while resolving ref {ref!r}") from exc


def list_disorder_blobs(
    tree_sha: str,
    *,
    token: str | None = None,
    include_history: bool = False,
) -> list[dict[str, str]]:
    tree = request_json(f"{API_ROOT}/git/trees/{tree_sha}?recursive=1", token=token)
    if tree.get("truncated"):
        raise FetchError(
            "GitHub returned a truncated recursive tree; refusing to claim a complete corpus"
        )

    prefix = "kb/disorders/"
    blobs: list[dict[str, str]] = []
    for item in tree.get("tree", []):
        path = item.get("path")
        if (
            item.get("type") == "blob"
            and isinstance(path, str)
            and path.startswith(prefix)
            and path.endswith(".yaml")
            and (include_history or not path.endswith(".history.yaml"))
        ):
            blobs.append({"path": path, "blob_sha": str(item["sha"])})

    blobs.sort(key=lambda item: item["path"])
    if not blobs:
        raise FetchError("no YAML files found under kb/disorders in the resolved tree")

    basenames = [Path(item["path"]).name for item in blobs]
    if len(set(basenames)) != len(basenames):
        raise FetchError("duplicate disorder basenames found; output layout would be ambiguous")
    return blobs


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def download_blob(
    item: dict[str, str],
    *,
    ref: str,
    out_dir: Path,
    token: str | None = None,
) -> dict[str, Any]:
    encoded_ref = urllib.parse.quote(ref, safe="")
    encoded_path = urllib.parse.quote(item["path"], safe="/")
    url = f"{RAW_ROOT}/{encoded_ref}/{encoded_path}"
    content = request_bytes(url, token=token)

    destination = out_dir / Path(item["path"]).name
    with tempfile.NamedTemporaryFile(dir=out_dir, delete=False) as handle:
        handle.write(content)
        temp_path = Path(handle.name)
    temp_path.replace(destination)

    return {
        "path": item["path"],
        "file": destination.name,
        "upstream_blob_sha": item["blob_sha"],
        "sha256": sha256_bytes(content),
        "bytes": len(content),
    }


def clean_output(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", required=True, help="tag, branch, or commit to resolve and pin")
    parser.add_argument("--out", type=Path, required=True, help="directory for downloaded YAML files")
    parser.add_argument("--manifest", type=Path, help="manifest path; defaults inside --out")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--sample", type=int, help="deterministic sample size for development only")
    parser.add_argument(
        "--include-history",
        action="store_true",
        help="also fetch *.history.yaml audit sidecars; excluded by default",
    )
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--clean",
        action="store_true",
        help="remove the output directory before fetching; required to avoid mixed refs",
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    manifest_path = args.manifest or (args.out / "corpus_manifest.json")

    commit_sha, tree_sha = resolve_ref(args.ref, token=token)
    all_yaml_blobs = list_disorder_blobs(tree_sha, token=token, include_history=True)
    history_count = sum(
        1 for item in all_yaml_blobs if item["path"].endswith(".history.yaml")
    )
    active_count = len(all_yaml_blobs) - history_count
    blobs = (
        all_yaml_blobs
        if args.include_history
        else [
            item
            for item in all_yaml_blobs
            if not item["path"].endswith(".history.yaml")
        ]
    )
    total_available = len(blobs)

    if args.sample is not None:
        if args.sample <= 0:
            raise SystemExit("--sample must be positive")
        random.Random(args.seed).shuffle(blobs)
        blobs = sorted(blobs[: min(args.sample, len(blobs))], key=lambda item: item["path"])

    if args.out.exists() and any(args.out.iterdir()) and not args.clean:
        raise SystemExit(
            f"{args.out} is not empty. Use --clean so files from different refs cannot mix."
        )
    clean_output(args.out)

    print(
        f"resolved {args.ref} -> commit {commit_sha}; "
        f"{active_count} active disorder YAML files and {history_count} history sidecars "
        f"in complete tree; selected {total_available}",
        file=sys.stderr,
    )
    if args.sample is not None:
        print(f"development sample: {len(blobs)} files (seed {args.seed})", file=sys.stderr)

    records: list[dict[str, Any]] = []
    failures: list[tuple[str, str]] = []

    def fetch_one(item: dict[str, str]) -> dict[str, Any]:
        return download_blob(item, ref=commit_sha, out_dir=args.out, token=token)

    with futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        future_map = {executor.submit(fetch_one, item): item for item in blobs}
        for index, future in enumerate(futures.as_completed(future_map), start=1):
            item = future_map[future]
            try:
                records.append(future.result())
            except Exception as exc:  # collect all download failures before exiting
                failures.append((item["path"], f"{type(exc).__name__}: {exc}"))
            if index % 100 == 0 or index == len(blobs):
                print(f"downloaded {index}/{len(blobs)}", file=sys.stderr)

    if failures:
        for path, message in failures[:20]:
            print(f"FAIL {path}: {message}", file=sys.stderr)
        raise SystemExit(f"{len(failures)} corpus download failure(s)")

    records.sort(key=lambda item: item["path"])
    downloaded_yaml = sorted(args.out.glob("*.yaml"))
    if len(downloaded_yaml) != len(blobs):
        raise SystemExit(
            f"download count mismatch: expected {len(blobs)}, found {len(downloaded_yaml)}"
        )

    manifest = {
        "source_repository": f"https://github.com/{OWNER}/{REPO}",
        "requested_ref": args.ref,
        "resolved_commit_sha": commit_sha,
        "resolved_tree_sha": tree_sha,
        "tree_truncated": False,
        "total_yaml_files_under_kb_disorders_at_ref": len(all_yaml_blobs),
        "active_disorder_files_at_ref": active_count,
        "history_sidecar_files_at_ref": history_count,
        "history_sidecars_included": args.include_history,
        "total_disorder_files_at_ref": active_count,
        "selected_file_count": len(records),
        "sample": args.sample is not None,
        "sample_seed": args.seed if args.sample is not None else None,
        "files": records,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(
        f"wrote {len(records)} files and manifest {manifest_path} "
        f"for commit {commit_sha}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
