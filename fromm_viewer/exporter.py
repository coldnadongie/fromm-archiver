"""Zip exporter for fromm archives.

Produces a self-contained zip of the archive that can be shared or viewed
offline. When include_fan=False, fan-sent messages are stripped from the
JSONL files so the archive is share-friendly.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path


def export_zip(archive_dir: str | Path, output_file: str | Path, *, include_fan: bool = True) -> None:
    """Export an archive directory as a zip file.

    Args:
        archive_dir: Path to the archive produced by fromm_archiver.
        output_file: Destination .zip path.
        include_fan: If False, fan messages are removed from the JSONL and
            the meta.json message counts are adjusted.
    """
    archive = Path(archive_dir).resolve()
    out = Path(output_file).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    def archive_files():
        for path in sorted(archive.rglob("*")):
            if path.is_file() and path.resolve() != out:
                yield path

    if include_fan:
        # Simple case: zip everything as-is
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in archive_files():
                arcname = path.relative_to(archive)
                zf.write(path, arcname)
        print(f"Exported {out} ({out.stat().st_size // 1024 // 1024}MB)", flush=True)
        return

    # Fan-stripped mode: rewrite JSONL files to exclude fan messages
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in archive_files():
            arcname = str(path.relative_to(archive))

            if path.name == "messages.jsonl":
                # Filter out fan messages
                kept = []
                for line in path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if row.get("userType") == "fan":
                        continue
                    kept.append(line)
                zf.writestr(arcname, "\n".join(kept) + "\n" if kept else "")
            elif path.name == "meta.json":
                # Adjust message count
                try:
                    meta = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    zf.write(path, arcname)
                    continue
                jsonl = path.parent / "messages.jsonl"
                if jsonl.exists():
                    total = 0
                    for line in jsonl.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = json.loads(line)
                            if row.get("userType") != "fan":
                                total += 1
                        except json.JSONDecodeError:
                            continue
                    meta["messageCount"] = total
                zf.writestr(arcname, json.dumps(meta, indent=2, ensure_ascii=False))
            else:
                zf.write(path, arcname)

    print(f"Exported {out} ({out.stat().st_size // 1024 // 1024}MB)", flush=True)
    if not include_fan:
        print("Fan messages excluded.", flush=True)
