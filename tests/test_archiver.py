"""Offline tests for the fromm archiver.

These cover the pieces that don't need real fromm credentials: the JSON
envelope unwrap, the device-id-to-UUID derivation, message/room dataclass
parsing, the room filter, the JSONL writer's dedupe behavior, and the media
URL extraction. Live end-to-end coverage of the auth + fetch flow is done by
running the CLI against a real account.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from fromm_archiver.archive import (
    _media_urls_for,
    download_media_for_room,
    room_dir,
    write_jsonl,
    write_manifest,
    write_room_meta,
)
from fromm_archiver.client import (
    ChatRoom,
    FrommApiError,
    Message,
    Session,
    _format_uuid,
    _is_uuid,
    _request,
    _unwrap,
)
from fromm_archiver.cli import _select_rooms


def test_format_uuid_is_stable_and_well_formed():
    a = _format_uuid("fromm-archiver")
    b = _format_uuid("fromm-archiver")
    c = _format_uuid("other-device")
    assert a == b
    assert a != c
    # The derived value must be UUID-shaped (8-4-4-4-12 hex) so the AES key
    # derivation has 32 chars to work with.
    import re

    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", a)


def test_is_uuid_detects_canonical_form():
    assert _is_uuid("00000000-0000-4000-8000-000000000000") is True
    assert _is_uuid("fromm-archiver") is False
    assert _is_uuid("") is False


def test_unwrap_envelope_extracts_data():
    assert _unwrap({"success": True, "data": {"x": 1}}) == {"x": 1}


def test_unwrap_returns_empty_for_null_data():
    assert _unwrap({"success": True, "data": None}) == {}


def test_unwrap_passthrough_when_not_envelope():
    assert _unwrap({"accessToken": "abc"}) == {"accessToken": "abc"}
    assert _unwrap(None) == {}


def test_session_expired_logic():
    assert Session(access_token="x", refresh_token="y", expires_at=0).expired() is True
    far_future = 9_999_999_999.0
    assert Session(access_token="x", refresh_token="y", expires_at=far_future).expired() is False
    assert Session(access_token="", refresh_token="y", expires_at=far_future).expired() is True


def test_chatroom_from_api_flattens_host():
    room = ChatRoom.from_api(
        {
            "hostChatRoomId": "host-123",
            "id": "room-456",
            "chatRoomName": "Wendy",
            "nick": "fan-nick",
            "host": {"userId": "wendy", "nick": "Wendy", "profileUrlThumbnail": "p.jpg"},
        }
    )
    assert room.host_chat_room_id == "host-123"
    assert room.host_user_id == "wendy"
    assert room.host_nick == "Wendy"
    assert room.host_profile_url == "p.jpg"


def test_message_from_api_preserves_raw():
    payload = {
        "messageId": "m-1",
        "hostChatRoomId": "host-123",
        "userId": "u-1",
        "userType": "star",
        "type": "text",
        "content": "hi",
        "createdAt": "2025-01-02T03:04:05.000Z",
        "runningTime": 4200,
    }
    msg = Message.from_api(payload)
    assert msg.message_id == "m-1"
    assert msg.user_type == "star"
    assert msg.running_time == 4200
    assert msg.raw == payload


def test_select_rooms_filters_by_id_and_name():
    rooms = [
        ChatRoom(host_chat_room_id="abc", chat_room_name="Wendy"),
        ChatRoom(host_chat_room_id="def", chat_room_name="Irene"),
    ]
    by_id = _select_rooms(rooms, ["abc"])
    assert [r.host_chat_room_id for r in by_id] == ["abc"]
    by_name = _select_rooms(rooms, ["Irene"])
    assert [r.host_chat_room_id for r in by_name] == ["def"]


def test_write_jsonl_is_idempotent_and_dedupes(tmp_path: Path):
    room = ChatRoom(host_chat_room_id="host-1", chat_room_name="Wendy")
    msgs = [
        Message.from_api({"messageId": "m1", "hostChatRoomId": "host-1", "type": "text", "content": "first"}),
        Message.from_api({"messageId": "m2", "hostChatRoomId": "host-1", "type": "text", "content": "second"}),
    ]
    first = write_jsonl(tmp_path, room, msgs)
    assert first.messages_written == 2
    assert first.skipped_duplicates == 0

    second = write_jsonl(tmp_path, room, msgs)
    assert second.messages_written == 0
    assert second.skipped_duplicates == 2

    msgs_b = [
        Message.from_api({"messageId": "m2", "hostChatRoomId": "host-1", "type": "text", "content": "second"}),
        Message.from_api({"messageId": "m3", "hostChatRoomId": "host-1", "type": "text", "content": "third"}),
    ]
    third = write_jsonl(tmp_path, room, msgs_b)
    assert third.messages_written == 1
    assert third.skipped_duplicates == 1

    out_file = room_dir(tmp_path, room) / "messages.jsonl"
    rows = [json.loads(l) for l in out_file.read_text(encoding="utf-8").splitlines()]
    assert [r["messageId"] for r in rows] == ["m1", "m2", "m3"]


def test_write_room_meta_records_counts(tmp_path: Path):
    room = ChatRoom(host_chat_room_id="host-1", chat_room_name="Wendy", host_nick="Wendy")
    write_room_meta(tmp_path, room, message_count=42, media_count=7)
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["hostChatRoomId"] == "host-1"
    assert meta["hostNick"] == "Wendy"
    assert meta["messageCount"] == 42
    assert meta["mediaCount"] == 7


def test_write_manifest_writes_top_level_summary(tmp_path: Path):
    write_manifest(tmp_path, account="fan@example.com", room_count=3, message_count=1500)
    m = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert m["schema"] == 1
    assert m["roomCount"] == 3
    assert m["messageCount"] == 1500
    assert m["account"] == "fan@example.com"


def test_media_urls_for_image_message_yields_content_and_thumbnail():
    row = {
        "type": "image",
        "content": "https://example.com/full.png",
        "thumbnail": "https://example.com/thumb.png",
    }
    pairs = list(_media_urls_for(row))
    assert ("content", "https://example.com/full.png") in pairs
    assert ("thumbnail", "https://example.com/thumb.png") in pairs


def test_media_urls_for_sound_skips_thumbnail_duplicate():
    """Sound messages have thumbnail == content; we must not download twice."""
    row = {
        "type": "sound",
        "content": "https://example.com/voice.m4a",
        "thumbnail": "https://example.com/voice.m4a",
    }
    pairs = list(_media_urls_for(row))
    assert pairs == [("content", "https://example.com/voice.m4a")]


def test_media_urls_for_emoticon_on_text_message():
    row = {
        "type": "text",
        "content": "hi",
        "emoticon": {
            "imageUrl": "https://example.com/emoji.png",
            "thumbnailUrl": "https://example.com/emoji_thumb.png",
        },
    }
    pairs = list(_media_urls_for(row))
    assert ("emoticon.imageUrl", "https://example.com/emoji.png") in pairs
    assert ("emoticon.thumbnailUrl", "https://example.com/emoji_thumb.png") in pairs


def test_live_unprotected_endpoint_returns_envelope():
    """Hits the live fromm backend with a read-only, public endpoint."""
    try:
        status, parsed = _request("GET", "https://api.frommyarti.com/v2/app/config")
    except FrommApiError:
        pytest.skip("fromm backend unreachable")
    assert status == 200
    assert parsed["success"] is True
    assert "data" in parsed


def test_live_protected_endpoint_surfaces_unauthorized():
    """Confirms logical HTTP-200 failures (success:false) raise FrommApiError."""
    try:
        _request("GET", "https://api.frommyarti.com/v2/chat/fanFriendAndChatRooms")
    except FrommApiError as exc:
        assert exc.body.get("errorType") in {"UNAUTHORIZED", "FORBIDDEN"}
    else:
        pytest.fail("expected FrommApiError for protected endpoint without auth")
