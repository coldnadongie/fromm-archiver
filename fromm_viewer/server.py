"""HTTP server for browsing a fromm archive.

Uses only the Python standard library so `python -m fromm_viewer` works without
installing anything. Three URL shapes:

    GET /                         -> room list + selected room timeline (SPA)
    GET /api/rooms                -> JSON list of rooms
    GET /api/rooms/<slug>/messages -> JSON page of messages for a room
    GET /media/<path...>          -> static media file (image/video/audio)

The HTML shell is a self-contained page that fetches the JSON endpoints and
renders the chat inline. No build step, no npm, no framework.
"""
from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .store import ArchiveStore, Message, RoomMeta
from .web import INDEX_HTML as _INDEX_HTML


class ArchiveHandler(BaseHTTPRequestHandler):
    """Per-request handler. The store is stashed on the class by make_server."""

    store: ArchiveStore  # set by run()
    include_fan: bool = True  # set by run()

    # --- routing ---

    def do_GET(self) -> None:  # noqa: N802 (BaseHTTPRequestHandler API)
        path = urllib.parse.urlparse(self.path).path
        if path == "/" or path == "":
            self._serve_index()
        elif path == "/api/rooms":
            self._serve_rooms_json()
        elif path.startswith("/api/rooms/") and path.endswith("/messages"):
            slug = urllib.parse.unquote(path[len("/api/rooms/") : -len("/messages")])
            self._serve_room_messages(slug)
        elif path.startswith("/api/rooms/") and path.endswith("/media"):
            slug = urllib.parse.unquote(path[len("/api/rooms/") : -len("/media")])
            self._serve_room_media(slug)
        elif path.startswith("/api/rooms/") and path.endswith("/search"):
            slug = urllib.parse.unquote(path[len("/api/rooms/") : -len("/search")])
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            self._serve_room_search(slug, query)
        elif path.startswith("/api/rooms/") and path.endswith("/jump-date"):
            slug = urllib.parse.unquote(path[len("/api/rooms/") : -len("/jump-date")])
            date = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("date", [""])[0]
            self._serve_jump_date(slug, date)
        elif path.startswith("/media/"):
            self._serve_media(path[len("/media/") :])
        else:
            self._send_json(404, {"error": "not found"})

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - silence default logging
        pass

    # --- handlers ---

    def _serve_index(self) -> None:
        html = _INDEX_HTML
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html.encode("utf-8"))))
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def _serve_rooms_json(self) -> None:
        rooms = [
            {
                "slug": r.slug,
                "hostChatRoomId": r.host_chat_room_id,
                "label": r.label,
                "chatRoomName": r.chat_room_name,
                "hostNick": r.host_nick,
                "hostUserId": r.host_user_id,
                "fanNick": r.fan_nick,
                "hostProfileUrl": self.store.media_url_for(r.host_profile_url),
                "messageCount": r.message_count,
                "mediaCount": r.media_count,
                "hasMedia": r.media_count > 0 or r.message_count > 0,
                "archivedAt": r.archived_at,
            }
            for r in self.store.rooms
        ]
        self._send_json(200, {"rooms": rooms})

    def _serve_room_messages(self, slug: str) -> None:
        """Return one page of messages for a room (newest first, cursor-paged).

        Query params: limit (default 100, max 500), before (ISO timestamp cursor).
        """
        import urllib.parse as up

        room = self.store.room_by_slug(slug)
        if room is None:
            self._send_json(404, {"error": "unknown room"})
            return

        query = up.parse_qs(up.urlparse(self.path).query)
        raw_limit = query.get("limit", ["100"])[0]
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            self._send_json(400, {"error": "limit must be an integer"})
            return
        if limit < 1:
            self._send_json(400, {"error": "limit must be at least 1"})
            return
        limit = min(limit, 500)
        before = query.get("before", [None])[0]
        after = query.get("after", [None])[0]

        all_messages = list(self.store.messages(room))
        if not self.include_fan:
            all_messages = [m for m in all_messages if m.user_type != "fan"]

        # 'before' cursor: paginate backwards (older messages)
        if before:
            all_messages = [m for m in all_messages if m.created_at < before]
            page = all_messages[-limit:] if limit < len(all_messages) else all_messages
            has_older = len(all_messages) > len(page)
            has_newer = True
        # 'after' cursor: paginate forwards (newer messages after a date jump)
        elif after:
            all_messages = [m for m in all_messages if m.created_at > after]
            page = all_messages[:limit]
            has_older = True
            has_newer = len(all_messages) > len(page)
        # Default: newest page
        else:
            page = all_messages[-limit:] if limit < len(all_messages) else all_messages
            has_older = len(all_messages) > len(page)
            has_newer = False

        serialized = [self._serialize_message(m) for m in page]
        oldest = serialized[0]["createdAt"] if serialized else None
        newest = serialized[-1]["createdAt"] if serialized else None

        self._send_json(200, {
            "room": room.label,
            "messages": serialized,
            "hasMore": has_older,
            "hasOlder": has_older,
            "hasNewer": has_newer,
            "oldestTimestamp": oldest,
            "newestTimestamp": newest,
            "totalCount": room.message_count,
        })

    def _serve_room_media(self, slug: str) -> None:
        """Return all media items for a room, grouped by type, newest first."""
        room = self.store.room_by_slug(slug)
        if room is None:
            self._send_json(404, {"error": "unknown room"})
            return
        media_items = []
        for msg in self.store.messages(room):
            item = self._extract_media_item(msg)
            if item:
                media_items.append(item)
        # newest first
        media_items.sort(key=lambda m: m.get("createdAt", ""), reverse=True)
        self._send_json(200, {"room": room.label, "media": media_items})

    def _serve_jump_date(self, slug: str, date: str) -> None:
        """Find the closest message date at or after the picked date."""
        room = self.store.room_by_slug(slug)
        if room is None:
            self._send_json(404, {"error": "unknown room"})
            return
        target = date[:10]
        found = None
        for msg in self.store.messages(room):
            d = msg.created_at[:10]
            if d and d >= target:
                found = d
                break
        self._send_json(200, {"date": found, "requested": target})

    def _serve_room_search(self, slug: str, query: str) -> None:
        """Search all messages in a room for a text query.

        Returns matching messages (newest first) with the same shape as
        _serve_room_messages, capped at 500 results.
        """
        room = self.store.room_by_slug(slug)
        if room is None:
            self._send_json(404, {"error": "unknown room"})
            return
        q = (query or "").lower().strip()
        matches = []
        for msg in self.store.messages(room):
            if not self.include_fan and msg.user_type == "fan":
                continue
            if q and q in (msg.content or "").lower() and not msg.raw.get("deletedAt"):
                matches.append(msg)
        matches.reverse()  # newest first
        capped = matches[:500]
        serialized = [self._serialize_message(m) for m in capped]
        self._send_json(200, {
            "room": room.label,
            "messages": serialized,
            "totalMatches": len(matches),
            "truncated": len(matches) > 500,
        })

    def _extract_media_item(self, msg: Message) -> dict | None:
        """Build a single media-item dict if the message has media, else None."""
        row = msg.raw
        mtype = msg.type
        if mtype in {"image", "video", "sound"}:
            return {
                "messageId": msg.message_id,
                "type": mtype,
                "url": self.store.media_url_for(msg.content),
                "thumbnailUrl": self.store.media_url_for(str(row.get("thumbnail") or "")),
                "createdAt": msg.created_at,
                "userType": msg.user_type,
                "runningTime": row.get("runningTime"),
                "caption": "" if mtype != "text" else (msg.content or ""),
            }
        emoticon = row.get("emoticon")
        if isinstance(emoticon, dict) and emoticon.get("imageUrl"):
            return {
                "messageId": msg.message_id,
                "type": "emoticon",
                "url": self.store.media_url_for(str(emoticon.get("imageUrl") or "")),
                "thumbnailUrl": "",
                "createdAt": msg.created_at,
                "userType": msg.user_type,
                "runningTime": None,
                "caption": "",
            }
        return None

    def _serialize_message(self, msg: Message) -> dict:
        """Build the JSON shape the frontend expects.

        Translates the raw fromm message into a render-ready dict: media fields
        become browser URLs (local /media/ if downloaded, remote URL otherwise),
        and the message type is normalized for the renderer.
        """
        row = msg.raw
        out = {
            "messageId": msg.message_id,
            "userId": msg.user_id,
            "userType": msg.user_type,
            "type": msg.type,
            "content": msg.content,
            "createdAt": msg.created_at,
            "deletedAt": str(row.get("deletedAt") or ""),
            "fanNick": str(row.get("fanNick") or ""),
            "hasNick": bool(row.get("hasNick")),
            "runningTime": row.get("runningTime"),
        }
        # Reply quote: fromm stores the quoted message under mentionedMessage.
        mentioned = row.get("mentionedMessage")
        if isinstance(mentioned, dict):
            out["mentionedMessage"] = {
                "content": str(mentioned.get("content") or ""),
                "deletedAt": str(mentioned.get("deletedAt") or ""),
                "userId": str(mentioned.get("userId") or ""),
            }
        else:
            out["mentionedMessage"] = None

        # hasNick flag: the artist used the [Nickname] mention feature; the
        # viewer prepends the fan's nickname at render time.
        out["hasNick"] = bool(row.get("hasNick"))

        # Resolve media URLs for the frontend.
        if msg.type in {"image", "video", "sound"}:
            out["contentUrl"] = self.store.media_url_for(msg.content)
            out["contentOriginal"] = str(row.get("content_original") or "")
            thumb = str(row.get("thumbnail") or "")
            if thumb:
                out["thumbnailUrl"] = self.store.media_url_for(thumb)
        emoticon = row.get("emoticon")
        if isinstance(emoticon, dict):
            out["emoticon"] = {
                "imageUrl": self.store.media_url_for(str(emoticon.get("imageUrl") or "")),
                "isAnimated": bool(emoticon.get("isAnimated")),
            }
        else:
            out["emoticon"] = None
        return out

    def _serve_media(self, relative: str) -> None:
        # Defend against path traversal: resolve under the archive root.
        rel = urllib.parse.unquote(relative).lstrip("/")
        target = (self.store.root / rel).resolve()
        try:
            target.relative_to(self.store.root)
        except ValueError:
            self._send_json(403, {"error": "forbidden"})
            return
        if not target.is_file():
            self._send_json(404, {"error": "not found"})
            return
        ctype, _ = mimetypes.guess_type(target.name)
        size = target.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        try:
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (ConnectionResetError, BrokenPipeError):
            # Client closed the connection (scrolling away, tab closed, etc.)
            pass

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def run(archive_dir: str | Path, *, host: str = "0.0.0.0", port: int = 7215,
         ip_printer=None, include_fan: bool = True) -> None:
    """Serve an archive directory. Blocks until interrupted."""
    store = ArchiveStore(Path(archive_dir))
    ArchiveHandler.store = store  # type: ignore[attr-defined]
    ArchiveHandler.include_fan = include_fan  # type: ignore[attr-defined]

    # Extend mimetypes for the audio types Python's stdlib sometimes misses.
    mimetypes.add_type("audio/mp4", ".m4a")
    mimetypes.add_type("audio/x-m4a", ".m4a")
    mimetypes.add_type("video/mp4", ".mp4")

    server = ThreadingHTTPServer((host, port), ArchiveHandler)
    print(f"fromm viewer serving {store.root}", flush=True)
    print(f"  {len(store.rooms)} room(s), {store.manifest.message_count} message(s) archived", flush=True)

    # Print all reachable URLs
    print(flush=True)
    print("Open in your browser:", flush=True)
    print(f"  http://127.0.0.1:{port}", flush=True)
    if host == "0.0.0.0" and ip_printer:
        for ip in ip_printer():
            print(f"  http://{ip}:{port}", flush=True)
    elif host not in ("127.0.0.1", "0.0.0.0"):
        print(f"  http://{host}:{port}", flush=True)
    print(flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down", flush=True)
        server.shutdown()
