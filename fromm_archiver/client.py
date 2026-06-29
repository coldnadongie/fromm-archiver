"""HTTP client for the fromm (frommyarti.com) backend.

Reverse-engineered from com.knowmerce.fromm.fan v1.48.2. All endpoints here
were confirmed from the decompiled Retrofit service interfaces and OkHttp
interceptors in the APK. No Firebase or Firestore SDK is needed; the REST
endpoints under api.frommyarti.com expose everything required to enumerate
chat rooms and download message history.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
import uuid as _uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

# Endpoint hosts. The app builds these as BuildConfig fields; the production
# values are what ships in the fan release.
ACCOUNT_API = "https://account-api.frommyarti.com"
APP_API = "https://api.frommyarti.com"

# fromm expects a User-Agent of the form `Fromm(<version>;android;<os>;<model>)`.
# We mimic a recent stable release so the backend doesn't reject us.
USER_AGENT = "Fromm(fan-1.48.2;android;14;fromm-archiver)"

# Token lifetime buffer (seconds). The app treats a token as expired once
# setupTime+expireIn has passed; we refresh a little early to avoid races.
TOKEN_REFRESH_BUFFER = 60


def _encrypt_password_aes(device_uuid: str, password: str) -> str:
    """Encrypt the password the way fromm's app does.

    Reverses C8.a.b() from com.knowmerce.fromm.fan: AES-CBC with PKCS7 padding,
    key = first 32 chars of the device UUID, IV = first 16 chars of the device
    UUID, output as uppercase hex (NOT base64 - the app's z6.e.G is a hand-rolled
    hex encoder, not Base64).
    """
    # Lazy import so users who never call sign_in don't need this installed.
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.padding import PKCS7
    except ImportError as exc:  # pragma: no cover - environmental
        raise FrommAuthError(
            "sign-in requires the `cryptography` package; install with "
            "`pip install cryptography`"
        ) from exc

    key = device_uuid[:32].encode("utf-8")
    iv = device_uuid[:16].encode("utf-8")
    padder = PKCS7(128).padder()
    padded = padder.update(password.encode("utf-8")) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    encryptor = cipher.encryptor()
    ct = encryptor.update(padded) + encryptor.finalize()
    return ct.hex().upper()


def _is_uuid(s: str) -> bool:
    """True if s already looks like a canonical UUID (8-4-4-4-12 hex)."""
    try:
        _uuid.UUID(s)
        return len(s) == 36
    except (ValueError, AttributeError, TypeError):
        return False


class FrommAuthError(RuntimeError):
    """Raised when sign-in or token refresh fails."""


class FrommApiError(RuntimeError):
    """Raised when the fromm backend returns a non-success response."""

    def __init__(self, status: int, body: dict[str, Any] | str):
        super().__init__(f"fromm API error {status}: {body}")
        self.status = status
        self.body = body


@dataclass
class Session:
    """Holds the tokens returned by /auth/signin.

    `access_token` is sent as `Authorization: Bearer ...` on every call to
    api.frommyarti.com. `refresh_token` is exchanged at /auth/refresh to get a
    new access token without re-prompting for the password.
    """

    access_token: str
    refresh_token: str
    expires_at: float = 0.0
    user_name: str = ""

    def expired(self) -> bool:
        return not self.access_token or time.time() >= self.expires_at - TOKEN_REFRESH_BUFFER

    def to_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "user_name": self.user_name,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Session":
        return cls(
            access_token=str(data.get("access_token", "")),
            refresh_token=str(data.get("refresh_token", "")),
            expires_at=float(data.get("expires_at", 0.0)),
            user_name=str(data.get("user_name", "")),
        )


@dataclass
class ChatRoom:
    """A single chat room from /v2/chat/fanFriendAndChatRooms.

    Only the fields needed for archiving are retained. `host_chat_room_id` is
    the key used by the message-history endpoint.
    """

    host_chat_room_id: str
    id: str = ""
    chat_room_name: str = ""
    nick: str = ""
    host_user_id: str = ""
    host_nick: str = ""
    host_profile_url: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "ChatRoom":
        host = data.get("host") or {}
        return cls(
            host_chat_room_id=str(data.get("hostChatRoomId", "")),
            id=str(data.get("id", "")),
            chat_room_name=str(data.get("chatRoomName", "")),
            nick=str(data.get("nick", "")),
            host_user_id=str(host.get("userId", "")),
            host_nick=str(host.get("nick", "")),
            host_profile_url=str(host.get("profileUrlThumbnail", host.get("profileUrl", ""))),
            raw=data,
        )


@dataclass
class Message:
    """A single chat message.

    Field names mirror MessageDataModel in the APK so the JSON the server
    returns maps cleanly without any transformation.
    """

    message_id: str
    host_chat_room_id: str
    user_id: str
    user_type: str
    type: str
    content: str
    created_at: str = ""
    updated_at: str = ""
    deleted_at: str = ""
    fan_nick: str = ""
    has_nick: bool = False
    is_best_friend: bool = False
    thumbnail: str = ""
    running_time: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Message":
        return cls(
            message_id=str(data.get("messageId", "")),
            host_chat_room_id=str(data.get("hostChatRoomId", "")),
            user_id=str(data.get("userId", "")),
            user_type=str(data.get("userType", "")),
            type=str(data.get("type", "")),
            content=str(data.get("content", "")),
            created_at=str(data.get("createdAt", "")),
            updated_at=str(data.get("updatedAt", "")),
            deleted_at=str(data.get("deletedAt", "")),
            fan_nick=str(data.get("fanNick", "")),
            has_nick=bool(data.get("hasNick", False)),
            is_best_friend=bool(data.get("isBestFriend", False)),
            thumbnail=str(data.get("thumbnail", "")),
            running_time=data.get("runningTime"),
            raw=data,
        )


def _request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    timeout: int = 30,
) -> tuple[int, dict[str, Any] | str]:
    """Minimal urllib wrapper that speaks JSON and returns parsed JSON.

    Returns the decoded JSON body. Raises FrommApiError on non-2xx if the body
    is JSON; otherwise returns the raw text so callers can decide.
    """
    final_url = url
    if query:
        clean = {k: v for k, v in query.items() if v is not None}
        if clean:
            final_url = f"{url}?{urllib.parse.urlencode(clean)}"

    data = None
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"

    req = urllib.request.Request(final_url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        raise FrommApiError(0, str(exc.reason)) from exc

    try:
        parsed = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        parsed = raw

    if status >= 400:
        raise FrommApiError(status, parsed if parsed is not None else raw)
    # fromm returns HTTP 200 with {success: false, errorType: ...} for logical
    # failures (auth, validation, etc.). Surface those as the same exception so
    # callers don't have to special-case both shapes.
    if isinstance(parsed, dict) and parsed.get("success") is False:
        raise FrommApiError(status, parsed)
    return status, parsed


class FrommClient:
    """Authenticated client for the fromm backend.

    Typical usage:
        sess = FrommClient.sign_in_with_password(email, password, device_id)
        client = FrommClient(sess)
        rooms = client.list_chat_rooms()
        for room in rooms:
            msgs = client.list_messages(room.host_chat_room_id)
    """

    def __init__(self, session: Session):
        self.session = session

    # ----- auth -----

    @staticmethod
    def sign_in_with_password(
        username: str,
        password: str,
        *,
        device_id: str,
        allow_update_device_id: bool = True,
        from_value: str = "app",
    ) -> Session:
        """POST /auth/signin at account-api.frommyarti.com.

        Mirrors SignInRequest {username, password, deviceId, from,
        allowUpdateDeviceId} and returns RefreshTokenBody {accessToken,
        refreshToken, expiresIn, ...}.

        The password is AES-CBC encrypted client-side before being sent. The
        key derivation is reverse-engineered from C8.a.b() in the fromm APK:
        key = first 32 chars of the device UUID, IV = first 16 chars of the
        device UUID, output as uppercase hex.
        """
        # deviceId must be a real UUID - the server rejects anything else and
        # the AES key derivation needs at least 32 chars. If the caller passed
        # something that isn't already a UUID, hash it into UUID shape so the
        # same device label maps to a stable server-side install record.
        device_uuid = device_id if _is_uuid(device_id) else _format_uuid(device_id)
        encrypted_password = _encrypt_password_aes(device_uuid, password)
        body = {
            "username": username,
            "password": encrypted_password,
            "deviceId": device_uuid,
            "from": from_value,
            "allowUpdateDeviceId": allow_update_device_id,
        }
        # `uuid` is sent as an HTTP header (Retrofit @Header). The server uses
        # it for log correlation; must be a UUID.
        status, parsed = _request(
            "POST",
            f"{ACCOUNT_API}/auth/signin",
            headers={"uuid": device_uuid},
            body=body,
        )
        if not isinstance(parsed, dict) or not parsed.get("success", True):
            raise FrommAuthError(f"sign-in failed: {parsed}")
        data = parsed.get("data") or parsed
        return FrommClient._session_from_refresh_body(data)

    @staticmethod
    def refresh_session(session: Session) -> Session:
        """POST /auth/refresh to rotate the access token using the refresh token.

        The endpoint takes `Authorization: Bearer <refreshToken>` (the refresh
        token, not the access token) and returns the same RefreshTokenBody
        shape as /auth/signin.
        """
        status, parsed = _request(
            "POST",
            f"{ACCOUNT_API}/auth/refresh",
            headers={"Authorization": f"Bearer {session.refresh_token}"},
        )
        if not isinstance(parsed, dict) or not parsed.get("success", True):
            raise FrommAuthError(f"refresh failed: {parsed}")
        data = parsed.get("data") or parsed
        return FrommClient._session_from_refresh_body(data, fallback=session)

    @staticmethod
    def _session_from_refresh_body(
        data: dict[str, Any],
        *,
        fallback: Session | None = None,
    ) -> Session:
        access = str(data.get("accessToken", ""))
        if not access:
            raise FrommAuthError(f"no access token in response: {data}")
        expires_in = float(data.get("expiresIn", 0) or 0)
        refresh = str(data.get("refreshToken", "")) or (fallback.refresh_token if fallback else "")
        user_name = str(data.get("level", ""))  # RefreshTokenBody.level holds the user label
        if fallback and fallback.user_name and not user_name:
            user_name = fallback.user_name
        return Session(
            access_token=access,
            refresh_token=refresh,
            expires_at=time.time() + expires_in,
            user_name=user_name,
        )

    def _ensure_token(self) -> None:
        if not self.session.expired():
            return
        if not self.session.refresh_token:
            raise FrommAuthError("access token expired and no refresh token available")
        self.session = self.refresh_session(self.session)

    def _auth_headers(self) -> dict[str, str]:
        self._ensure_token()
        return {"Authorization": f"Bearer {self.session.access_token}"}

    # ----- chat room discovery -----

    def list_chat_rooms(self) -> list[ChatRoom]:
        """GET /v2/chat/fanFriendAndChatRooms.

        Returns the full chat room list across all friend tiers (normal, best,
        favorite). The server returns them grouped in the body but we flatten
        since archiving cares about all rooms equally.
        """
        status, parsed = _request(
            "GET",
            f"{APP_API}/v2/chat/fanFriendAndChatRooms",
            headers=self._auth_headers(),
        )
        data = _unwrap(parsed)
        rooms: list[ChatRoom] = []
        for key in ("bestFriends", "normalFriends", "favoriteStars", "reservedBestFriends"):
            for item in data.get(key) or []:
                room = item.get("chatRoom") if isinstance(item, dict) and "chatRoom" in item else item
                if isinstance(room, dict) and room.get("hostChatRoomId"):
                    rooms.append(ChatRoom.from_api(room))
        # The body also has a top-level chatRooms list for the legacy layout.
        for room in data.get("chatRooms") or []:
            if isinstance(room, dict) and room.get("hostChatRoomId"):
                rooms.append(ChatRoom.from_api(room))
        # De-dup by hostChatRoomId; tiers can overlap.
        seen: set[str] = set()
        unique: list[ChatRoom] = []
        for r in rooms:
            if r.host_chat_room_id in seen:
                continue
            seen.add(r.host_chat_room_id)
            unique.append(r)
        return unique

    def get_chat_room_detail(self, fan_chat_room_id: str) -> dict[str, Any]:
        """GET /v2/chat/fanChatRooms/{fanChatRoomId}.

        Returns the raw ChatRoomDetailBody. Useful for one-off lookups; the
        archiver itself uses list_chat_rooms.
        """
        _, parsed = _request(
            "GET",
            f"{APP_API}/v2/chat/fanChatRooms/{fan_chat_room_id}",
            headers=self._auth_headers(),
        )
        return _unwrap(parsed)

    # ----- message history -----

    def list_messages(
        self,
        host_chat_room_id: str,
        *,
        find_start_at: str | None = None,
        find_end_at: str | None = None,
        limit: int = 100,
    ) -> list[Message]:
        """GET /v2/chat/message/{hostChatRoomId}/messages.

        One page of message history. `find_start_at` / `find_end_at` are ISO
        timestamps. The server rejects requests that omit both, so when neither
        is supplied we use a wide default window (2000-01-01 .. now+1d) and rely
        on `limit` to cap the page size.
        """
        start = find_start_at or "2000-01-01T00:00:00.000Z"
        end = find_end_at or _iso_now_plus_day()
        _, parsed = _request(
            "GET",
            f"{APP_API}/v2/chat/message/{host_chat_room_id}/messages",
            headers=self._auth_headers(),
            query={
                "findStartAt": start,
                "findEndAt": end,
                "limit": limit,
            },
        )
        data = _unwrap(parsed)
        items = data.get("messages") or []
        return [Message.from_api(m) for m in items if isinstance(m, dict)]

    def iter_all_messages(
        self,
        host_chat_room_id: str,
        *,
        page_size: int = 100,
        max_messages: int | None = None,
        page_delay: float = 0.5,
    ) -> Iterable[Message]:
        """Walk backwards through message history until we run out.

        fromm returns messages newest-first; we keep fetching older pages by
        passing the current oldest timestamp as find_end_at until a page comes
        back empty or shorter than page_size.

        A small delay is added between page fetches to mimic the real client
        scrolling up to load older messages, which keeps the request pattern
        natural and avoids hammering the server. Set page_delay=0 to disable.
        """
        import time

        yielded = 0
        find_end: str | None = None
        while True:
            page = self.list_messages(
                host_chat_room_id,
                find_end_at=find_end,
                limit=page_size,
            )
            if not page:
                break
            for msg in page:
                yield msg
                yielded += 1
                if max_messages is not None and yielded >= max_messages:
                    return
            oldest = min(page, key=lambda m: m.created_at or "").created_at
            if not oldest or len(page) < page_size:
                break
            find_end = oldest
            if page_delay:
                time.sleep(page_delay)

    def get_chat_token(self) -> str:
        """GET /v2/user/chatToken.

        Returns the Firestore custom access token. Not needed for REST
        archiving, but exposed for completeness and for the optional Firestore
        fallback path documented in the README.
        """
        _, parsed = _request(
            "GET",
            f"{APP_API}/v2/user/chatToken",
            headers=self._auth_headers(),
        )
        # The endpoint returns Response<FirestoreTokenDataModel>, which means
        # the body is the model directly (not wrapped in ApiResponse).
        if isinstance(parsed, dict):
            if "accessToken" in parsed:
                return str(parsed["accessToken"])
            data = parsed.get("data") or {}
            if isinstance(data, dict) and "accessToken" in data:
                return str(data["accessToken"])
        raise FrommApiError(200, f"unexpected chatToken response: {parsed}")


def _iso_now_plus_day() -> str:
    """ISO 8601 timestamp one day in the future, used as a default findEndAt."""
    import datetime as _dt
    return (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _unwrap(parsed: Any) -> dict[str, Any]:
    """Pull the data payload out of an ApiResponse envelope.

    ApiResponse is `{success, data, errorType?, ...}`. Some endpoints (notably
    chatToken) return the model directly without the envelope, so we handle
    both shapes.
    """
    if isinstance(parsed, dict):
        if "data" in parsed and "success" in parsed:
            data = parsed.get("data")
            return data if isinstance(data, dict) else {}
        return parsed
    return {}


def _format_uuid(device_id: str) -> str:
    """Derive a stable UUID string from device_id for the `uuid` query param.

    The server requires the value to parse as a UUID (any version). We hash the
    device id with sha1 and lay the digest into the canonical 8-4-4-4-12 form
    so the same device id yields the same uuid across runs.
    """
    import hashlib

    digest = hashlib.sha1(device_id.encode("utf-8")).hexdigest()
    return f"{digest[:8]}-{digest[8:12]}-{digest[12:16]}-{digest[16:20]}-{digest[20:32]}"
