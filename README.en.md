<div align="center">

<img src="docs/assets/logo.svg" alt="ChatGPT Web2API" width="120" />

# ChatGPT Web2API

**Your ChatGPT accounts. One OpenAI-compatible endpoint. Browser sign-in, multi-account rotation, full logs.**

A self-hosted gateway that turns ChatGPT web (chatgpt.com) accounts into an OpenAI-compatible API for Cherry Studio, Open WebUI, Cline, Codex CLI and OpenAI SDKs, with a dashboard, a multi-account pool and automatic failover.

![Python >= 3.9](https://img.shields.io/badge/python-%3E%3D3.9-3776AB?logo=python&logoColor=white)
![Docker ready](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
![OpenAI compatible](https://img.shields.io/badge/API-OpenAI%20compatible-000000)
![Multi-account](https://img.shields.io/badge/multi--account-failover-0A84FF)
[![License: MIT](https://img.shields.io/badge/license-MIT-64748B)](#license)

[Bahasa Indonesia](README.md) · **English** · [Quick Start](#quick-start) · [Connect a Client](#connect-a-client) · [Models](#models) · [Operations](#operations) · [Disclaimer](DISCLAIMER.md)

</div>

> [!IMPORTANT]
> **Unofficial project. Not affiliated with, sponsored by, or endorsed by OpenAI.** Use it with your own accounts and **Do Your Own Research (DYOR)**: you carry the risk yourself, including account limits or suspension. Read [DISCLAIMER.md](DISCLAIMER.md) before use.

---

## Quick Start

Requires Python 3.9+ (or Docker) and one ChatGPT account.

**Python:**

```bash
git clone https://github.com/syafrieyunizar/chatgpt-web2api.git && cd chatgpt-web2api
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python3 chatgpt_web2api.py
```

**Docker Compose:**

```bash
read -r -s -p 'Admin password (>= 12 chars): ' GATEWAY_ADMIN_PASSWORD; echo; export GATEWAY_ADMIN_PASSWORD
```

```bash
docker compose up -d --build
```

**Finish in the browser:** open **http://127.0.0.1:6970/admin/**, then

1. **Accounts → Sign in with ChatGPT**, log in on the OpenAI tab
2. **API keys → Create key**, save the key (`sk-c2a-…`, shown once)
3. **Client setup**, copy the base URL and a config snippet

![Dashboard, dark theme (demo data)](docs/assets/dashboard-dark.png)

<details>
<summary><strong>More screenshots (light theme and mobile)</strong></summary>

| Light theme | Mobile |
|---|---|
| ![Light theme](docs/assets/dashboard-light.png) | ![Mobile](docs/assets/dashboard-mobile.png) |

All screenshots use demo data.

</details>

---

## Features

- **Browser sign-in**: OAuth 2.0 + PKCE on the official OpenAI page. Your ChatGPT password never passes through the gateway.
- **Multi-account pool**: round robin, least used or fill first; per-account priority; per-account concurrency limit.
- **Failover**: 429, anti-bot 403, 5xx and rejected tokens are retried on another account; troubled accounts cool down.
- **Usage left & billing**: each account card shows the remaining quota per window (for example 5-hour and weekly) with reset times, credits and the ChatGPT subscription end date. Updated every 15 minutes (configurable in Settings), when an account hits a limit, or with **Check all usage**.
- **Automatic tokens**: refresh before expiry and on 401; "sign-in required" status when refresh fails.
- **Dashboard** `/admin/`: Overview, Accounts, Request log, System log, Client setup, Playground, API keys, Settings. Indonesian/English, light/dark, responsive.
- **Full logs**: every request records the account, per-account attempts, failovers, TTFB, duration, estimated tokens, key and client IP. Prompt/reply previews are optional (off by default).
- **API**: `/v1/chat/completions`, `/v1/responses`, `/v1/models`, SSE streaming, TXT/PDF/DOCX/XLSX and image attachments.
- **Security**: API keys stored as SHA-256 hashes, scrypt admin password, HttpOnly + SameSite=Strict cookie, CSRF, Origin check, state file mode `0600`.

### Compared with v1

| | v1 | v2 |
|---|---|---|
| Add an account | Copy `accessToken` into `config.json`, restart | Click **Sign in with ChatGPT** |
| Many accounts | 1 instance + 1 port + 1 service each | All accounts on one port |
| Expired token | Fetch again by hand | Automatic refresh |
| Account rate limited | Request fails | Cooldown + failover |
| Remaining quota | Not visible | Usage-left bars + billing end date per account |
| Logs | `journalctl` | Request log + system log in the dashboard |
| API key | Plain text in config | Created in the dashboard, stored hashed |

---

## Connect a Client

| Setting | Value |
|---|---|
| **Base URL** | `http://127.0.0.1:6970/v1` |
| **API key** | A key from the **API keys** page |
| **Model** | `gpt-6.2` (default), full list at `GET /v1/models` |
| **Endpoints** | `GET /v1/models` · `POST /v1/chat/completions` · `POST /v1/responses` |

```bash
curl http://127.0.0.1:6970/v1/chat/completions \
  -H "Authorization: Bearer $CHATGPT_WEB2API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-6.2","messages":[{"role":"user","content":"Hello"}],"stream":true}'
```

<details>
<summary><strong>Examples: Codex CLI, Python, Cherry Studio / Open WebUI / Cline</strong></summary>

**Codex CLI** (`~/.codex/config.toml`):

```toml
model = "gpt-6.2"
model_provider = "chatgpt_web2api"

[model_providers.chatgpt_web2api]
name = "ChatGPT Web2API"
base_url = "http://127.0.0.1:6970/v1"
env_key = "CHATGPT_WEB2API_KEY"
wire_api = "responses"
```

**Python:**

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:6970/v1", api_key="sk-c2a-…")
resp = client.chat.completions.create(
    model="gpt-6.2",
    messages=[{"role": "user", "content": "Hello!"}],
)
print(resp.choices[0].message.content)
```

**Cherry Studio / Open WebUI / Cline:** pick the *OpenAI Compatible* provider and enter the Base URL and API key above.

**Attachments:** send a part such as `{"type":"file","file":{"file_data":"data:…","filename":"x.pdf"}}` or `image_url`. TXT/PDF/DOCX/XLSX are parsed locally into text; images are uploaded.

</details>

---

## Models

Built-in catalog (use `GET /v1/models` for the live list):

| Name | Notes |
|---|---|
| `gpt-6.2` | Default, automatic reasoning |
| `gpt-6.2-instant` / `gpt-6.2-thinking` | No reasoning / deeper reasoning |
| `gpt-6`, `gpt-6-instant`, `gpt-6-thinking`, `gpt-6-mini`, `gpt-6-t-mini` | GPT-6 generation |
| `gpt-6.3-astra-wm`, `gpt-6.2-sol-wm`, … | `-wm` (work mode) variants |
| `research` | Deep Research (treated as plain chat) |

Availability depends on the account. For a new model missing from the catalog, add its slug under **Settings → Extra model slugs**. Old names such as `gpt-6-2` are still accepted as aliases.

---

## How Browser Sign-in Works

The gateway uses the public OAuth client of the official Codex CLI. Its redirect is registered as `http://localhost:1455/auth/callback`.

- **Browser on the same machine as the gateway:** the gateway listens on port 1455 and sign-in finishes on its own.
- **Gateway on a server:** after sign-in the browser opens `localhost:1455` and shows "can't connect". That is expected. Copy the full URL from the address bar and paste it into the **Complete sign-in** dialog.

Tokens are stored in `data/state.json` (mode `0600`). OAuth refresh tokens rotate; the gateway always keeps the latest one.

**Fallback:** **Accounts → Import session** accepts the JSON from `https://chatgpt.com/api/auth/session` (or a bare `accessToken`). Accounts with a `sessionToken` can refresh automatically; those with only an `accessToken` cannot.

---

## Operations

### Options

| Option | Env | Default |
|---|---|---|
| `--host` | `GATEWAY_HOST` | `0.0.0.0` |
| `--port` | `GATEWAY_PORT` | `6970` |
| `--data-dir` | `GATEWAY_DATA_DIR` | `./data` |
| — | `GATEWAY_ADMIN_PASSWORD` | — (min. 12 characters) |
| — | `GATEWAY_CALLBACK_HOST` | — (`0.0.0.0` in Docker) |

### Reaching the dashboard over a network (VPS)

Without a password the dashboard opens **only** from the same machine (localhost). For remote access, set a password first:

```bash
.venv/bin/python3 chatgpt_web2api.py set-password
```

Or set `GATEWAY_ADMIN_PASSWORD`. Alternatively open the dashboard through an SSH tunnel and set the password in **Settings**:

```bash
ssh -L 6970:127.0.0.1:6970 user@vps
```

Behind an HTTPS reverse proxy, send `X-Forwarded-Proto: https` so the cookie gets the `Secure` flag.

### Migrating from v1

```bash
.venv/bin/python3 chatgpt_web2api.py import-config config.json
```

Imports `access_token`/`refresh_token` (as an account), `api_keys` (as API keys) and settings (`default_model`, `proxy`, `impersonate`, and so on). Repeat for `config-6971.json` etc., then stop each old per-port service:

```bash
systemctl --user disable --now chatgpt-web2api-6971
```

### systemd

`~/.config/systemd/user/chatgpt-web2api.service`:

```ini
[Unit]
Description=ChatGPT Web2API
After=network-online.target

[Service]
WorkingDirectory=/home/ubuntu/chatgpt-web2api
ExecStart=/home/ubuntu/chatgpt-web2api/.venv/bin/python3 chatgpt_web2api.py --data-dir /home/ubuntu/chatgpt-web2api/data
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload && systemctl --user enable --now chatgpt-web2api
```

### Docker

Data lives in the `chatgpt-web2api-data` volume. Ports 6970 and 1455 are published to `127.0.0.1` only; use an HTTPS reverse proxy or an SSH tunnel for remote access.

### Other endpoints

| Endpoint | Notes |
|---|---|
| `GET /health` | Process status + account count |
| `GET /ready` | `200` when an account can serve, `503` otherwise |
| `/admin/` | Dashboard |
| `/admin/api/*` | Dashboard API (needs an admin session + CSRF) |

### Error codes

| Code | Meaning |
|---|---|
| `NO_API_KEYS` / `INVALID_API_KEY` | Create a key in the dashboard / wrong key |
| `NO_ACCOUNTS` | No account yet |
| `NO_ELIGIBLE_ACCOUNTS` | All accounts disabled, cooling down or need sign-in |
| `ACCOUNTS_BUSY` / `GATEWAY_BUSY` | Concurrency limit reached |
| `RATE_LIMITED` | Every account tried returned 429 |
| `UPSTREAM_BLOCKED` | Anti-bot 403; change IP/proxy or wait |
| `TOKEN_REJECTED` | Token rejected and refresh failed; sign the account in again |

Details of each failure are in the **Request log** (click a row) and the **System log**.

---

## Project Layout

```
chatgpt_web2api.py     entry point (serve, set-password, import-config)
web2api/
  server.py            HTTP, /v1, /admin/api, failover
  chatgpt.py           chatgpt.com client (PoW, sentinel, upload, SSE)
  oauth.py             browser OAuth + PKCE sign-in, token refresh
  pool.py              account pool, cooldown, automatic refresh
  store.py             state (accounts, keys, settings) in data/state.json
  security.py          admin password, sessions, CSRF
  logs.py              request log + system log (JSONL)
  admin/               dashboard (HTML/CSS/JS, no build step)
tests/                 offline tests (fake upstream)
DESIGN.md              dashboard design system
DISCLAIMER.md          disclaimer and limitation of liability
```

Tests:

```bash
python3 -m unittest discover -s tests
```

---

## Security

- `data/` holds account tokens. Never commit or share it (already in `.gitignore`).
- Keep **Require an API key** on whenever the port is reachable from a network.
- Prompt and reply bodies are not logged unless **Store prompt & reply previews** is turned on.

## Documentation

| Document | Contents |
|---|---|
| [README.md](README.md) | Bahasa Indonesia version (default) |
| [DISCLAIMER.md](DISCLAIMER.md) | Disclaimer, DYOR, not affiliated with OpenAI |
| [DESIGN.md](DESIGN.md) | Dashboard design system (tokens, components, accessibility) |

---

<div align="center">

[MIT License](#license) · [Disclaimer](DISCLAIMER.md) · [Bahasa Indonesia](README.md)

<sub>Unofficial self-hosted software. No OpenAI credentials, tokens or accounts are distributed. "ChatGPT" and "OpenAI" are trademarks of their respective owners.</sub>

</div>

## License

MIT. This project is not affiliated with OpenAI. Use it with your own accounts and follow OpenAI's terms of service.
