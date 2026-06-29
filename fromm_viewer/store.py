"""Read-only loader for a fromm archive directory.

Understands the layout produced by `fromm_archiver.archive`:

    <root>/
      manifest.json
      <hostChatRoomId>__<name>/
        meta.json
        messages.jsonl
        media/<sha1>.<ext>

Exposes typed models (RoomMeta, Message) plus helpers for the viewer to render
messages with their localized media paths. Media paths in the JSONL are
relative to the archive root; this module resolves them to absolute filesystem
paths for the local server and to /media/<...> URLs for the browser.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


@dataclass
class Manifest:
    schema: int = 1
    exported_at: str = ""
    account: str = ""
    room_count: int = 0
    message_count: int = 0

    @classmethod
    def from_file(cls, path: Path) -> "Manifest":
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            schema=int(data.get("schema", 1)),
            exported_at=str(data.get("exportedAt", "")),
            account=str(data.get("account", "")),
            room_count=int(data.get("roomCount", 0)),
            message_count=int(data.get("messageCount", 0)),
        )


@dataclass
class RoomMeta:
    """One chat room's metadata, loaded from <room>/meta.json."""

    dir_path: Path
    host_chat_room_id: str
    chat_room_name: str
    host_nick: str
    host_user_id: str
    fan_nick: str
    host_profile_url: str = ""
    host_profile_url_original: str = ""
    room_id: str = ""
    message_count: int = 0
    media_count: int = 0
    archived_at: str = ""

    @property
    def label(self) -> str:
        """Display name: prefer the custom room name, then the host nick, then the id."""
        return self.chat_room_name or self.host_nick or self.host_chat_room_id

    @property
    def slug(self) -> str:
        """Stable URL-safe identifier for routing (the dir name)."""
        return self.dir_path.name

    @classmethod
    def from_dir(cls, path: Path) -> "RoomMeta":
        meta_file = path / "meta.json"
        data = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
        return cls(
            dir_path=path,
            host_chat_room_id=str(data.get("hostChatRoomId", path.name)),
            chat_room_name=str(data.get("chatRoomName", "")),
            host_nick=str(data.get("hostNick", "")),
            host_user_id=str(data.get("hostUserId", "")),
            fan_nick=str(data.get("fanNick", "")),
            host_profile_url=str(data.get("hostProfileUrl", "")),
            host_profile_url_original=str(data.get("hostProfileUrl_original", "")),
            room_id=str(data.get("roomId", "")),
            message_count=int(data.get("messageCount", 0)),
            media_count=int(data.get("mediaCount", 0)),
            archived_at=str(data.get("archivedAt", "")),
        )


@dataclass
class Message:
    """A single chat message loaded from JSONL.

    The raw dict is kept so the viewer can render anything we don't explicitly
    parse. Media fields arrive pre-localized by the archiver: `content` /
    `thumbnail` / `emoticon.imageUrl` point at paths relative to the archive
    root, with the original URL preserved under `<field>_original`.
    """

    message_id: str
    user_id: str
    user_type: str
    type: str
    content: str
    created_at: str
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Message":
        return cls(
            message_id=str(row.get("messageId", "")),
            user_id=str(row.get("userId", "")),
            user_type=str(row.get("userType", "")),
            type=str(row.get("type", "")),
            content=str(row.get("content", "")),
            created_at=str(row.get("createdAt", "")),
            raw=row,
        )


class ArchiveStore:
    """Read-only view over an archive directory.

    Loaded once at viewer startup; rooms are kept in a stable order (most
    messages first) so the sidebar feels consistent across renders.
    """

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.manifest = Manifest.from_file(self.root / "manifest.json")
        self.rooms: list[RoomMeta] = self._load_rooms()

    def _load_rooms(self) -> list[RoomMeta]:
        rooms: list[RoomMeta] = []
        for entry in sorted(self.root.iterdir()):
            if not entry.is_dir():
                continue
            if not (entry / "messages.jsonl").exists():
                continue
            rooms.append(RoomMeta.from_dir(entry))
        # Sort by message count descending so the most active rooms surface first.
        rooms.sort(key=lambda r: r.message_count, reverse=True)
        return rooms

    def room_by_slug(self, slug: str) -> RoomMeta | None:
        for r in self.rooms:
            if r.slug == slug:
                return r
        return None

    def messages(self, room: RoomMeta) -> Iterator[Message]:
        """Yield all messages for a room, oldest first."""
        jsonl = room.dir_path / "messages.jsonl"
        if not jsonl.exists():
            return
        rows: list[dict[str, Any]] = []
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        rows.sort(key=lambda r: r.get("createdAt") or "")
        for row in rows:
            yield Message.from_row(row)

    def resolve_media_path(self, relative_path: str) -> Path:
        """Resolve a media path (relative to archive root) to an absolute fs path."""
        return (self.root / relative_path).resolve()

    def media_url_for(self, value: str) -> str:
        """Return a browser URL for a media field value.

        If the value is a localized path (no scheme), serve it from /media/.
        If it's a remote URL that we never downloaded, pass it through so the
        browser fetches it directly from fromm's CDN.
        """
        if not value:
            return ""
        if "://" in value:
            return value  # remote URL we didn't localize
        return f"/media/{value.lstrip('/')}"
