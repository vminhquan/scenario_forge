"""Prepare the public Chat2Scenic Scenic files for provenance-aware local RAG.

This is an offline data preparation step. It never imports or runs Scenic/CARLA.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import re
import zipfile
from pathlib import Path

DATASET_URL = "https://huggingface.co/datasets/chat2scenic/Chat2Scenic"
MAX_CHARS = 1400


def _chunks(text: str, kind: str) -> list[dict]:
    """Split on line boundaries, with bounded fallback for long lines."""
    result: list[dict] = []
    body = ""
    for line in text.splitlines():
        line = line.rstrip()
        if len(body) + len(line) + 1 > MAX_CHARS and body:
            result.append({"kind": kind, "index": len(result), "text": body.strip()})
            body = ""
        while len(line) > MAX_CHARS:
            result.append({"kind": kind, "index": len(result), "text": line[:MAX_CHARS]})
            line = line[MAX_CHARS:]
        body += line + "\n"
    if body.strip():
        result.append({"kind": kind, "index": len(result), "text": body.strip()})
    return result


def prepare(archive: Path, output: Path) -> dict[str, int]:
    output.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    seen_hashes: set[str] = set()
    counts = {"files": 0, "rag": 0, "holdout": 0, "duplicate": 0, "chunks": 0}
    with zipfile.ZipFile(archive) as bundle:
        names = sorted(name for name in bundle.namelist() if name.endswith(".scenic"))
        for name in names:
            # Reject unexpected archive paths instead of extracting them.
            if not re.fullmatch(r"data/[A-Za-z0-9_\-]+\.scenic", name):
                raise ValueError(f"Unexpected dataset path: {name}")
            raw = bundle.read(name)
            source_hash = hashlib.sha256(raw).hexdigest()
            if source_hash in seen_hashes:
                counts["duplicate"] += 1
                continue
            seen_hashes.add(source_hash)
            text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            source_id = Path(name).stem
            description_match = re.search(r'^description\s*=\s*["\'](.+?)["\']\s*$', text, re.M)
            description = description_match.group(1).strip() if description_match else ""
            map_match = re.search(r'^param carla_map\s*=\s*["\']([^"\']+)', text, re.M)
            carla_map = map_match.group(1) if map_match else None
            actor_kinds = sorted(set(re.findall(r'\bnew\s+(Car|Pedestrian|Bicycle|Truck)\b', text)))
            behavior_names = sorted(set(re.findall(r'^behavior\s+(\w+)', text, re.M)))
            semantic = (
                f"{description or source_id}. "
                f"Map: {carla_map or 'unspecified'}. "
                f"Actors: {', '.join(actor_kinds) or 'unspecified'}. "
                f"Behaviors: {', '.join(behavior_names) or 'unspecified'}."
            )
            # Description is safe conceptual context for the ScenarioIR generator.
            # Source code is indexed separately for auditing and future converters.
            chunks = [{"kind": "semantic", "index": 0, "text": semantic}]
            chunks.extend(_chunks(text, "scenic_source"))
            split = "holdout" if int(hashlib.sha256(source_id.encode()).hexdigest(), 16) % 5 == 0 else "rag"
            record = {
                "source_id": source_id,
                "source_url": f"{DATASET_URL}/blob/main/{name}",
                "sha256": source_hash,
                "split": split,
                "description": description,
                "carla_map": carla_map,
                "actor_kinds": actor_kinds,
                "behavior_names": behavior_names,
                "chunks": chunks,
            }
            records.append(record)
            counts[split] += 1
            counts["chunks"] += len(chunks)
    counts["files"] = len(records)
    with output.open("w", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    summary = {
        **counts,
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "dataset_url": DATASET_URL,
        "maps": dict(Counter(record["carla_map"] or "unspecified" for record in records)),
        "actor_mentions": dict(Counter(kind for record in records for kind in record["actor_kinds"])),
        "descriptions_present": sum(bool(record["description"]) for record in records),
    }
    output.with_suffix(".summary.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="Downloaded Chat2Scenic data.zip")
    parser.add_argument("--output", type=Path, default=Path("data/chat2scenic/manifest.jsonl"))
    args = parser.parse_args()
    print(json.dumps(prepare(args.archive, args.output)))


if __name__ == "__main__":
    main()
