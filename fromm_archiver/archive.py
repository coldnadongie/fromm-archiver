"""Archive writers for fromm chat exports.

The archiver produces a directory tree of pure data - no HTML, no UI. The
viewer package reads this tree back. Layout:

    <root>/
      manifest.json                # global archive metadata
      <hostChatRoomId>__<name>/
        meta.json                  # room metadata + archivedAt + counts
        messages.jsonl             # one raw server message per line, deduped
        media/                     # downloaded media, content-addressed
          <sha1>.<ext>

Each message's media URLs (image.content, video.content, sound.content,
emoticon.imageUrl) get downloaded once and rewritten in the JSONL so the local
path is what the viewer uses. The original URL is preserved under each
field's `<field>_original` companion so nothing is lost.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .client import ChatRoom, Message


def _safe_name(name: str, fallback: str) -> str:
    """Filesystem-safe name preserving CJK readability."""
    cleaned = re.sub(
        r"[^A-Za-z0-9._\-\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff\uac00-\ud7af ]+",
        "_",
        name.strip(),
    )
    return (cleaned.strip(" ._") or fallback)[:80]


def room_dir(root: Path, room: ChatRoom) -> Path:
    """Stable per-room directory: <root>/<hostChatRoomId>__<safeName>/."""
    label = _safe_name(room.chat_room_name or room.host_nick or "room", room.host_chat_room_id)
    return root / f"{room.host_chat_room_id}__{label}"


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def write_manifest(root: Path, *, account: str | None, room_count: int, message_count: int) -> None:
    """Write the top-level manifest describing the archive."""
    manifest = {
        "schema": 1,
        "exportedAt": datetime.now(timezone.utc).isoformat(),
        "account": account or "",
        "roomCount": room_count,
        "messageCount": message_count,
        "producer": "fromm-archiver",
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def write_room_meta(path: Path, room: ChatRoom, message_count: int, media_count: int) -> None:
    """Drop a small meta.json alongside the message files."""
    path.mkdir(parents=True, exist_ok=True)
    meta_file = path / "meta.json"
    existing: dict[str, Any] = {}
    if meta_file.exists():
        try:
            loaded = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except json.JSONDecodeError:
            existing = {}

    host_profile_url = room.host_profile_url
    host_profile_url_original = ""
    existing_profile = str(existing.get("hostProfileUrl") or "")
    existing_profile_original = str(existing.get("hostProfileUrl_original") or "")
    if (
        existing_profile
        and not existing_profile.startswith("http")
        and existing_profile_original == room.host_profile_url
    ):
        host_profile_url = existing_profile
        host_profile_url_original = existing_profile_original

    meta = {
        "hostChatRoomId": room.host_chat_room_id,
        "chatRoomName": room.chat_room_name,
        "hostNick": room.host_nick,
        "hostUserId": room.host_user_id,
        "fanNick": room.nick,
        "hostProfileUrl": host_profile_url,
        "roomId": room.id,
        "messageCount": message_count,
        "mediaCount": media_count,
        "archivedAt": datetime.now(timezone.utc).isoformat(),
    }
    if host_profile_url_original:
        meta["hostProfileUrl_original"] = host_profile_url_original
    meta_file.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


@dataclass
class ArchiveStats:
    room: ChatRoom
    messages_written: int
    skipped_duplicates: int
    media_downloaded: int
    media_bytes: int
    output_dir: Path


def write_jsonl(
    root: Path,
    room: ChatRoom,
    messages: list[Message],
    *,
    merge_existing: bool = True,
) -> ArchiveStats:
    """Append-new JSONL writer that dedupes by messageId across runs.

    Writes to messages.jsonl in the room directory. Idempotent across runs:
    previously-seen message IDs are loaded first and skipped, so the file ends
    up as the union of all runs in arrival order (existing rows preserved, new
    rows appended). Media URLs are not rewritten here - call `download_media`
    separately when you want local files.
    """
    out_dir = room_dir(root, room)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "messages.jsonl"

    seen: set[str] = set()
    if merge_existing and out_file.exists():
        for line in out_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if isinstance(row, dict) and row.get("messageId"):
                    seen.add(str(row["messageId"]))
            except json.JSONDecodeError:
                continue

    skipped = 0
    written = 0
    with out_file.open("a", encoding="utf-8") as fh:
        for msg in messages:
            if msg.message_id in seen:
                skipped += 1
                continue
            fh.write(json.dumps(msg.raw, ensure_ascii=False, separators=(",", ":")) + "\n")
            seen.add(msg.message_id)
            written += 1

    return ArchiveStats(
        room=room,
        messages_written=written,
        skipped_duplicates=skipped,
        media_downloaded=0,
        media_bytes=0,
        output_dir=out_dir,
    )


# --- Media downloading ----------------------------------------------------


def _ext_for_url(url: str, msg_type: str | None = None) -> str:
    """Pick a file extension from a content URL, falling back to the message type."""
    path = urllib.parse.urlparse(url).path.lower()
    for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".m4a", ".mp3", ".mov", ".webm"):
        if path.endswith(ext):
            return ext
    # Fallbacks when the URL has no recognizable extension (fromm uses 0x0 for audio).
    if msg_type == "sound":
        return ".m4a"
    if msg_type == "video":
        return ".mp4"
    if msg_type == "image":
        return ".png"
    return ".bin"


def _content_addressed_path(media_root: Path, url: str, msg_type: str | None = None) -> Path:
    """Stable path under media/: sha1(url) + original extension.

    Content-addressing means the same URL from multiple messages is downloaded
    exactly once across the entire archive, and re-runs are free.
    """
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    return media_root / f"{digest}{_ext_for_url(url, msg_type)}"


def _download(url: str, dest: Path, *, timeout: int = 60) -> int:
    """Download URL to dest, returning bytes written. Skips if dest already exists."""
    if dest.exists() and dest.stat().st_size > 0:
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "fromm-archiver"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as fh:
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            fh.write(chunk)
    return dest.stat().st_size


def _media_urls_for(row: dict[str, Any]) -> Iterable[tuple[str, str]]:
    """Yield (field_path, url) pairs for every media URL in a message row.

    field_path is a dotted key path (e.g. "content", "emoticon.imageUrl") that
    the rewriter uses to find the same field later.
    """
    msg_type = row.get("type")
    # Image / video / sound: the primary asset lives in `content`. The
    # `thumbnail` is a poster/preview for video and a smaller copy for image.
    if msg_type in {"image", "video", "sound"}:
        content = row.get("content")
        if isinstance(content, str) and content.startswith("http"):
            yield ("content", content)
        thumb = row.get("thumbnail")
        # Sound messages have thumbnail == content (same file); skip the dup.
        if isinstance(thumb, str) and thumb.startswith("http") and thumb != content:
            yield ("thumbnail", thumb)
    # Emoticons live on text-type messages under a nested object.
    emoticon = row.get("emoticon")
    if isinstance(emoticon, dict):
        for field in ("imageUrl", "thumbnailUrl"):
            url = emoticon.get(field)
            if isinstance(url, str) and url.startswith("http"):
                yield (f"emoticon.{field}", url)
    # Star/host profile picture (in the room meta, not per-message, but we also
    # opportunistically grab any profile pictures attached to messages).
    # Not present on regular messages; handled separately in archive_room_meta.


def download_media_for_room(
    root: Path,
    room: ChatRoom,
    *,
    timeout: int = 60,
    on_progress=None,
) -> tuple[int, int]:
    """Download every media URL referenced in a room's messages.jsonl.

    Rewrites each URL field in place to point at the local copy (relative to
    the archive root), and preserves the original URL under `<field>_original`.
    Returns (count, bytes_downloaded). Idempotent: existing files are kept and
    their URLs are still rewritten on a re-run.

    If on_progress is provided, it is called as on_progress(done, total, bytes)
    after each file attempt, so the caller can print a rolling status.
    """
    out_dir = room_dir(root, room)
    jsonl = out_dir / "messages.jsonl"
    if not jsonl.exists():
        return 0, 0
    media_root = out_dir / "media"

    rows: list[dict[str, Any]] = []
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    # Count total media items for progress reporting
    all_items = []
    for row in rows:
        for field_path, url in list(_media_urls_for(row)):
            all_items.append((row, field_path, url))
    total = len(all_items)

    downloaded = 0
    bytes_total = 0
    for i, (row, field_path, url) in enumerate(all_items, 1):
        local = _content_addressed_path(media_root, url, row.get("type"))
        try:
            size = _download(url, local, timeout=timeout)
        except (urllib.error.URLError, OSError):
            if on_progress:
                on_progress(i, total, bytes_total)
            continue
        if size:
            downloaded += 1
            bytes_total += size
        rel = local.relative_to(root)
        _set_nested(row, field_path, str(rel).replace("\\", "/"))
        _set_nested(row, f"{field_path}_original", url)
        if on_progress:
            on_progress(i, total, bytes_total)

    # Rewrite the file in place with the localized paths. We preserve arrival
    # order and write atomically.
    tmp = jsonl.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(jsonl)
    return downloaded, bytes_total


def _set_nested(row: dict[str, Any], field_path: str, value: Any) -> None:
    """Set a dotted field path like 'emoticon.imageUrl' in a nested dict."""
    parts = field_path.split(".")
    target = row
    for p in parts[:-1]:
        nxt = target.get(p)
        if not isinstance(nxt, dict):
            nxt = {}
            target[p] = nxt
        target = nxt
    target[parts[-1]] = value


def archive_room_profile_pics(root: Path, room: ChatRoom, *, timeout: int = 60) -> int:
    """Download the host's profile picture referenced in the room meta.

    Returns bytes downloaded. The meta.json is rewritten to point at the local
    copy under <room>/media/.
    """
    out_dir = room_dir(root, room)
    meta_file = out_dir / "meta.json"
    if not meta_file.exists():
        return 0
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    media_root = out_dir / "media"
    downloaded = 0
    for field in ("hostProfileUrl",):
        url = meta.get(field)
        if not isinstance(url, str) or not url.startswith("http"):
            continue
        local = _content_addressed_path(media_root, url, "image")
        try:
            size = _download(url, local, timeout=timeout)
        except (urllib.error.URLError, OSError):
            continue
        if size:
            downloaded += size
        meta[field] = str(local.relative_to(root)).replace("\\", "/")
        meta[f"{field}_original"] = url
    meta_file.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return downloaded
