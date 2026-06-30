# fromm-archiver

A standalone archiver for fromm (frommyarti.com) chats. Logs in with your email and password, downloads all chat rooms and message history, and serves a browser viewer. No adb, no Android device, no fromm app required.

## Setup

```bash
pip install -r requirements.txt
```

## Archive your chats

```bash
python -m fromm_archiver --email you@example.com --output ./archive
```

Prompts for your password on first run. Caches the session in `.fromm_session.json` so re-runs don't ask again.

Options:

```bash
--password <pw>          Skip the prompt
--output <dir>           Output directory (default: ./fromm-archive)
--room <name>            Only archive rooms matching this name or ID (repeatable)
--limit-per-room <n>     Cap messages per room
--page-delay <seconds>   Delay between page fetches (default: 0.5)
--no-media               Skip downloading images, videos, voice memos
--list-only              List rooms without archiving
```

## View chats in browser

```bash
python -m fromm_viewer --archive ./archive
```

Opens at `http://127.0.0.1:7215`. Use `--host 0.0.0.0` to access from your phone on the same network.

## Output

```
<archive>/
  manifest.json
  <roomId>__<artist>/
    meta.json
    messages.jsonl
    media/
```

Messages are stored as JSONL (one raw server message per line, deduped by message ID). Media files are content-addressed and rewritten to local paths in the JSONL.
