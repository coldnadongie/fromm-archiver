# fromm-archiver

A standalone archiver for [fromm](https://frommyarti.com) (the K-pop fan
messaging app by knowmerce). Logs in with your fromm email and password, lists
every chat room on the account, and downloads each room's full message history
to disk as JSONL and/or a self-contained HTML transcript.

No `adb`, no Android device, no fromm app required.

## Quick start

```bash
pip install cryptography   # only needed for the very first sign-in
python3 -m fromm_archiver --email you@example.com --output ./archive \
    --device-id <your-registered-device-uuid>
# prompts for password on first run, then caches the session in .fromm_session.json
```

If you don't know your device UUID, the archiver will derive a stable one from
`fromm-archiver` and fromm will treat it as a new device (which usually works
but may trigger a re-verification email on some account configurations).

Options worth knowing:

| Flag | What it does |
| --- | --- |
| `--email` / `--password` | Account credentials. Reads `FROMM_EMAIL` / `FROMM_PASSWORD` env vars if omitted. |
| `--device-id` | Stable device label sent at sign-in. Defaults to `fromm-archiver`. |
| `--output` | Archive directory. Defaults to `./fromm-archive`. |
| `--format` | `jsonl`, `html`, or `both` (default). |
| `--room` | Only archive rooms whose hostChatRoomId or name contains the given substring. Repeatable. |
| `--limit-per-room` | Cap messages per room. |
| `--list-only` | Just print discovered rooms and exit. |
| `--refresh` | Force a token refresh. |

## Output layout

```
./fromm-archive/
  <hostChatRoomId>__<artistName>/
    meta.json           # room metadata + archivedAt timestamp
    messages.jsonl      # one raw server message object per line, idempotent across runs
    transcript.html     # human-readable, self-contained transcript
  ...
```

`messages.jsonl` is append-only and dedupes by `messageId`, so re-running the
archiver only writes newly-fetched messages. `transcript.html` is overwritten
each run to reflect the latest snapshot.

## How it works

The archiver speaks the official fromm backend API directly. Endpoints were
identified from the decompiled fromm fan APK (`com.knowmerce.fromm.fan`
v1.48.2) and confirmed against the live backend:

1. `POST https://account-api.frommyarti.com/auth/signin` with
   `{username, password, deviceId, from:"app", allowUpdateDeviceId}` plus a
   `uuid` header, returns `{accessToken, refreshToken, expiresIn}`. The
   `password` field is **not** plaintext - it is AES-CBC encrypted client-side
   first (see below).
2. `GET https://api.frommyarti.com/v2/chat/fanFriendAndChatRooms` with
   `Authorization: Bearer <accessToken>` returns all chat rooms across friend
   tiers.
3. `GET https://api.frommyarti.com/v2/chat/message/{hostChatRoomId}/messages?findStartAt=<ISO>&findEndAt=<ISO>&limit=100`
   pages backwards through message history.

The `User-Agent` is set to `Fromm(<version>;android;<os>;<model>)` so the
backend treats the client like a stock app install.

### Password encryption

Reversed from `C8.a.b()` in the APK. The cleartext password is encrypted with
AES-256-CBC + PKCS7 padding using:

- **key** = first 32 chars of the device UUID (UTF-8 bytes)
- **IV**  = first 16 chars of the device UUID (UTF-8 bytes)
- output is **uppercase hex** (NOT Base64 - the app's `z6.e.G` is a hand-rolled
  hex encoder, not `Base64.encodeToString`)

This means `--device-id` must be a UUID, and it should be a UUID already
registered with fromm (otherwise the server treats you as a brand-new device
and may require re-verification). The simplest way to get one is to pull it
from a device where the app is already installed:
`adb shell su -c 'cat /data/data/com.knowmerce.fromm.fan/files/datastore/fan_pref.preferences_pb'`
and look for the `device_uuid` line. If you omit `--device-id`, the archiver
will derive a stable UUID from the default string `fromm-archiver` via SHA-1 -
this works, but the fromm backend will see it as a new device on first use.

## As a library

```python
from fromm_archiver.client import FrommClient
from fromm_archiver.archive import write_jsonl, write_html

session = FrommClient.sign_in_with_password("you@example.com", "secret", device_id="laptop")
client = FrommClient(session)

for room in client.list_chat_rooms():
    messages = list(client.iter_all_messages(room.host_chat_room_id))
    write_jsonl(Path("./archive"), room, messages)
    write_html(Path("./archive"), room, messages)
```

## Notes

- The fromm backend also exposes `/v2/user/chatToken` which returns a Firestore
  custom token for the `fromm-fan-361704` Firebase project (chat realtime is
  powered by Firestore, not Sendbird). The REST endpoints above are sufficient
  for archiving; the Firestore path is documented in the code as a fallback.
- `pip install cryptography` is required for the very first sign-in (password
  encryption). After that, the cached session file only needs stdlib.
- The cached session file (default `.fromm_session.json`) contains live
  access/refresh tokens. Treat it as sensitive.
