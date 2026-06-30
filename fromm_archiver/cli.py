"""Command-line entry point for the fromm archiver."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from .archive import (
    archive_room_profile_pics,
    download_media_for_room,
    room_dir,
    write_jsonl,
    write_manifest,
    write_room_meta,
)
from .client import FrommApiError, FrommAuthError, FrommClient, Session, _is_uuid

DEFAULT_SESSION_FILE = Path(os.environ.get("FROMM_SESSION_FILE", ".fromm_session.json"))
DEFAULT_DEVICE_FILE = Path(os.environ.get("FROMM_DEVICE_FILE", ".fromm_device_id"))


def _load_session(path: Path) -> Session | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Session.from_dict(data)
    except (json.JSONDecodeError, ValueError):
        return None


def _save_session(path: Path, session: Session) -> None:
    try:
        path.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
    except OSError as exc:
        print(f"warning: could not persist session to {path}: {exc}", file=sys.stderr)


def _resolve_device_id(arg: str, cache_file: Path) -> str:
    """Resolve a device UUID for sign-in.

    Priority:
    1. If --device-id is already a UUID, use it directly (explicit override).
    2. If a cached UUID exists from a previous run, reuse it.
    3. Otherwise generate a fresh random UUID and cache it.

    This ensures each machine gets a unique, stable identity rather than
    every user sharing the same derived UUID.
    """
    import uuid as _uuid

    if _is_uuid(arg):
        return arg

    if cache_file.exists():
        cached = cache_file.read_text(encoding="utf-8").strip()
        if _is_uuid(cached):
            return cached

    # Generate a new random UUID for this machine and cache it
    new_uuid = str(_uuid.uuid4())
    try:
        cache_file.write_text(new_uuid, encoding="utf-8")
    except OSError:
        pass
    return new_uuid


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fromm-archiver",
        description="Archive your fromm (frommyarti.com) chats without adb or the app.",
    )
    parser.add_argument("--email", "-u", help="fromm account email.")
    parser.add_argument("--password", "-p", help="fromm account password.")
    parser.add_argument(
        "--device-id",
        default="fromm-archiver",
        help="Device identifier for sign-in. A stable UUID is derived and cached. "
        "Defaults to 'fromm-archiver'.",
    )
    parser.add_argument("--output", "-o", type=Path, default=Path("./fromm-archive"),
        help="Directory to write the archive into. Defaults to ./fromm-archive.")
    parser.add_argument("--session-file", type=Path, default=DEFAULT_SESSION_FILE,
        help="Where to load/save the session token.")
    parser.add_argument("--limit-per-room", type=int, default=None,
        help="Cap the number of messages archived per room.")
    parser.add_argument("--room", action="append", default=None,
        help="Only archive rooms whose hostChatRoomId or name matches. Repeatable.")
    parser.add_argument("--refresh", action="store_true",
        help="Force a token refresh even if the cached session looks valid.")
    parser.add_argument("--list-only", action="store_true",
        help="List discovered chat rooms and exit without archiving.")
    parser.add_argument("--no-media", action="store_true",
        help="Skip downloading media assets.")
    parser.add_argument("--media-timeout", type=int, default=60,
        help="Per-file timeout for media downloads in seconds. Default 60.")
    parser.add_argument("--page-delay", type=float, default=0.5,
        help="Delay between message page fetches in seconds. Default 0.5.")
    return parser.parse_args(argv)


def _select_rooms(rooms, filters):
    if not filters:
        return rooms
    out = []
    for room in rooms:
        haystacks = (room.chat_room_name, room.host_nick, room.host_chat_room_id)
        for f in filters:
            if any(f in (h or "") for h in haystacks):
                out.append(room)
                break
    return out


def _download_media_with_progress(root, room, bar, *, timeout=60):
    """Download media for a room, ticking the progress bar per file."""
    from .archive import _download, _content_addressed_path, _media_urls_for, _set_nested, room_dir
    import json

    out_dir = room_dir(root, room)
    jsonl = out_dir / "messages.jsonl"
    if not jsonl.exists():
        return 0, 0
    media_root = out_dir / "media"

    rows = []
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    downloaded = 0
    bytes_total = 0
    for row in rows:
        for field_path, url in list(_media_urls_for(row)):
            local = _content_addressed_path(media_root, url, row.get("type"))
            try:
                size = _download(url, local, timeout=timeout)
            except Exception:
                bar.update(1)
                continue
            if size:
                downloaded += 1
                bytes_total += size
            rel = local.relative_to(root)
            _set_nested(row, field_path, str(rel).replace("\\", "/"))
            _set_nested(row, f"{field_path}_original", url)
            bar.update(1)

    tmp = jsonl.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(jsonl)
    return downloaded, bytes_total


def _human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f}{unit}" if unit != "B" else f"{n}{unit}"
        n /= 1024
    return f"{n:.1f}GB"


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    # Resolve device UUID (cached for reuse across runs)
    device_uuid = _resolve_device_id(args.device_id, DEFAULT_DEVICE_FILE)

    # 1. Resolve a live session.
    session = _load_session(args.session_file) if not args.refresh else None
    if session is not None and session.expired():
        try:
            print("Refreshing session...", file=sys.stderr)
            session = FrommClient.refresh_session(session)
        except FrommAuthError as exc:
            print(f"Refresh failed ({exc}); falling back to sign-in.", file=sys.stderr)
            session = None

    if session is None:
        email = args.email or os.environ.get("FROMM_EMAIL") or input("Email: ").strip()
        password = args.password or os.environ.get("FROMM_PASSWORD")
        if not password:
            password = getpass.getpass("Password: ")
        try:
            print("Signing in...", file=sys.stderr)
            session = FrommClient.sign_in_with_password(email, password, device_id=device_uuid)
        except (FrommAuthError, FrommApiError) as exc:
            print(f"Sign-in failed: {exc}", file=sys.stderr)
            return 2
        _save_session(args.session_file, session)

    client = FrommClient(session)

    # 2. Discover chat rooms.
    try:
        rooms = client.list_chat_rooms()
    except FrommApiError as exc:
        print(f"Failed to list chat rooms: {exc}", file=sys.stderr)
        return 3

    rooms = _select_rooms(rooms, args.room)
    print(f"Found {len(rooms)} chat room(s).", file=sys.stderr)

    if args.list_only:
        for room in rooms:
            label = room.chat_room_name or room.host_nick or room.host_chat_room_id
            print(f"  {room.host_chat_room_id}\t{label}")
        return 0

    if not rooms:
        print("No rooms to archive.", file=sys.stderr)
        return 0

    # 3. Archive each room.
    try:
        from tqdm import tqdm
    except ImportError:
        tqdm = None
        print("Install tqdm for a progress bar: pip install tqdm", file=sys.stderr)

    args.output.mkdir(parents=True, exist_ok=True)
    total_messages = 0
    total_media = 0
    total_media_bytes = 0

    for idx, room in enumerate(rooms, 1):
        label = room.chat_room_name or room.host_nick or room.host_chat_room_id
        print(f"\n[{idx}/{len(rooms)}] {label}", file=sys.stderr)

        # Fetch messages with per-message progress
        collected = []
        if tqdm:
            with tqdm(desc="  fetching", unit="msg", file=sys.stderr, leave=True) as bar:
                for msg in client.iter_all_messages(
                    room.host_chat_room_id,
                    max_messages=args.limit_per_room,
                    page_delay=args.page_delay,
                ):
                    collected.append(msg)
                    bar.update(1)
        else:
            collected = list(client.iter_all_messages(
                room.host_chat_room_id,
                max_messages=args.limit_per_room,
                page_delay=args.page_delay,
            ))

        stats = write_jsonl(args.output, room, collected)
        total_messages += len(collected)

        if not args.no_media:
            # Download media with per-file progress
            if tqdm:
                # Pre-scan to count how many media files we need
                from .archive import _media_urls_for
                import json as _json
                jsonl_path = room_dir(args.output, room) / "messages.jsonl"
                media_count = 0
                if jsonl_path.exists():
                    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = _json.loads(line)
                            media_count += len(list(_media_urls_for(row)))
                        except _json.JSONDecodeError:
                            continue
                with tqdm(desc="  media", total=media_count, unit="file", file=sys.stderr, leave=True) as bar:
                    count, bytes_dl = _download_media_with_progress(
                        args.output, room, bar, timeout=args.media_timeout
                    )
                    bar.set_postfix(size=_human_bytes(bytes_dl))
            else:
                count, bytes_dl = download_media_for_room(
                    args.output, room, timeout=args.media_timeout
                )
            profile_bytes = archive_room_profile_pics(
                args.output, room, timeout=args.media_timeout
            )
            total_media += count
            total_media_bytes += bytes_dl + profile_bytes

        write_room_meta(room_dir(args.output, room), room, len(collected), total_media)

    write_manifest(
        args.output,
        account=session.user_name or args.email or "",
        room_count=len(rooms),
        message_count=total_messages,
    )

    print(f"\nDone. {total_messages} message(s) into {args.output}.", file=sys.stderr)
    if total_media:
        print(f"Downloaded {total_media} media file(s), {_human_bytes(total_media_bytes)}.", file=sys.stderr)
    print(f"View: python -m fromm_viewer --archive {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
