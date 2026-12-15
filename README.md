# ChatGPT Web2API

Scrape ChatGPT web (chatgpt.com) dan jadikan **[OI]-compatible API server** di localhost.

Konsep: **1 akun ChatGPT = 1 local port**. Mau pakai banyak akun? Jalankan banyak instance, masing-masing dengan config dan port sendiri.

## Fitur

- Endpoint [OI]-compatible: `POST /v1/chat/completions`, `GET /v1/models`, `GET /health`
- Streaming (SSE) & non-streaming
- Bypass anti-bot: browser impersonation (`curl_cffi`), proof-of-work solver, sentinel token
- File attachment: TXT/PDF/DOCX/XLSX di-parse lokal jadi teks, gambar di-upload
- Multi-instance: 1 akun 1 port, jalan berdampingan
- Token fleksibel: `access_token` statis, file token (`token_file`), atau baca otomatis dari SQLite router (`token_source`)
- Auto-refresh token via `sessionToken` (cookie `__Secure-next-auth.session-token`), plus fallback kalau token file ditolak
- Katalog model mengikuti model ChatGPT terbaru (default `gpt-6.2`)

## Requirements

- Python 3.9+
- Akun ChatGPT (free/plus)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Cara Ambil Token

1. Login ke https://chatgpt.com di browser
2. Buka https://chatgpt.com/api/auth/session
3. Halaman menampilkan JSON (abaikan banner warning di atasnya)
4. Ambil:
   - `accessToken` → jadi `access_token` di config
   - `sessionToken` → jadi `refresh_token` di config (opsional, untuk auto-refresh)

Token berlaku terbatas (access token ~10 hari). Kalau expired, ambil ulang dan update config, lalu restart service.

> `sessionToken` adalah JWE NextAuth (`alg: "dir"`), bukan OAuth `refresh_token` Auth0. Bridge mendeteksinya dan menukarnya lewat `GET /api/auth/session` memakai cookie `__Secure-next-auth.session-token`.

### Sumber token selain config

Ada dua cara tambahan supaya token tidak perlu diedit manual di `config.json`:

**`token_file`** — path file teks (mode 600) berisi JSON `/api/auth/session` mentah atau `accessToken` mentah. Baris diawali `#` diabaikan. File dibaca ulang otomatis begitu isinya berubah (mtime), tanpa restart.

```json
"token_file": "/home/ubuntu/.secrets/chatgpt-web2api-session.txt"
```

Kalau token dari file ditolak server (`401 token_revoked`), bridge menandai token itu mati dan memakai sumber lain sampai file diubah.

**`token_source`** — baca `accessToken` langsung dari SQLite router yang menyimpan akun Codex, di-cache per `ttl` detik:

```json
"token_source": {
  "sqlite": "/home/ubuntu/.9router/db/data.sqlite",
  "provider": "codex",
  "ttl": 60
}
```

Urutan prioritas: `token_file` → `token_source` → `refresh_token` (config) → `access_token` (config).

## Setup Instance Pertama (port 6970)

### 1. Buat config

```bash
cp config.example.json config.json
nano config.json
```

Isi minimal:

```json
{
  "port": 6970,
  "host": "0.0.0.0",
  "api_keys": ["sk-chatgpt"],
  "access_token": "eyJhbG...dari accessToken",
  "refresh_token": "eyJhbG...dari sessionToken",
  "default_model": "gpt-6.2",
  "impersonate": "safari15_3",
  "proxy": null
}
```

> `api_keys` bebas — ini key yang dipakai client untuk mengakses server Anda.

### 2. Test jalan manual

```bash
.venv/bin/python3 chatgpt_web2api.py --config config.json --port 6970
```

Buka terminal lain:

```bash
curl http://localhost:6970/health
```

Kalau muncul `{"status":"ok",...}` berarti jalan. Stop dengan `Ctrl+C`.

### 3. Pasang systemd (auto-start)

```bash
mkdir -p ~/.config/systemd/user
nano ~/.config/systemd/user/chatgpt-web2api.service
```

Isi:

```ini
[Unit]
Description=ChatGPT Web2API (port 6970)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/ubuntu/chatgpt-web2api
ExecStart=/home/ubuntu/chatgpt-web2api/.venv/bin/python3 /home/ubuntu/chatgpt-web2api/chatgpt_web2api.py --config /home/ubuntu/chatgpt-web2api/config.json --port 6970
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
```

> Sesuaikan path `/home/ubuntu/chatgpt-web2api` dengan lokasi clone Anda.

Aktifkan:

```bash
systemctl --user daemon-reload
systemctl --user enable --now chatgpt-web2api
systemctl --user status chatgpt-web2api
```

## Tambah Akun Kedua (port 6971, 6972, ...)

Alur sama persis — yang beda cuma **file config**, **port**, dan **nama service**.

### 1. Buat config baru

```bash
cp config.example.json config-6971.json
nano config-6971.json
```

Ganti:

- `"port": 6971`
- `access_token` / `refresh_token` → token akun kedua (login akun itu dulu di browser, ulangi cara ambil token)
- `api_keys` → boleh sama atau beda dengan instance pertama

### 2. Buat service baru

```bash
nano ~/.config/systemd/user/chatgpt-web2api-6971.service
```

```ini
[Unit]
Description=ChatGPT Web2API (port 6971)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/ubuntu/chatgpt-web2api
ExecStart=/home/ubuntu/chatgpt-web2api/.venv/bin/python3 /home/ubuntu/chatgpt-web2api/chatgpt_web2api.py --config /home/ubuntu/chatgpt-web2api/config-6971.json --port 6971
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
```

### 3. Aktifkan

```bash
systemctl --user daemon-reload
systemctl --user enable --now chatgpt-web2api-6971
```

### 4. Verifikasi

```bash
ss -ltnp | grep 697
curl http://localhost:6971/health
```

Untuk akun ketiga: ulangi dengan `config-6972.json`, port 6972, service `chatgpt-web2api-6972.service`, dst.

## Pakai dari Client (Cherry Studio, ChatBox, dll)

| Field | Instance 1 | Instance 2 |
|---|---|---|
| Base URL | `http://localhost:6970/v1` | `http://localhost:6971/v1` |
| API Key | `api_keys` di `config.json` | `api_keys` di `config-6971.json` |

## Test API

```bash
curl http://localhost:6970/v1/chat/completions \
  -H "Authorization: Bearer sk-chatgpt" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-6.2",
    "messages": [{"role": "user", "content": "Halo"}],
    "stream": false
  }'
```

Streaming: set `"stream": true` — response berupa SSE.

File attachment (parse lokal): kirim content bertipe `file` dengan `file_data` (data URL) atau `file_url`:

```json
{
  "model": "gpt-6.2",
  "messages": [{
    "role": "user",
    "content": [
      {"type": "text", "text": "Ringkas file ini"},
      {"type": "file", "file": {"file_url": "https://example.com/laporan.pdf", "filename": "laporan.pdf"}}
    ]
  }]
}
```

TXT/PDF/DOCX/XLSX di-extract jadi teks dan disisipkan ke prompt. Gambar (JPG/PNG/GIF/WebP) di-upload sebagai multimodal.

## Config Reference

| Field | Default | Keterangan |
|---|---|---|
| `port` | 6970 | Port server |
| `host` | 0.0.0.0 | Bind address |
| `api_keys` | [] | Daftar API key untuk autentikasi client (kosong = tanpa auth) |
| `access_token` | — | `accessToken` dari /api/auth/session |
| `refresh_token` | — | `sessionToken` dari /api/auth/session (opsional) |
| `token_file` | — | Path file token (JSON sesi atau accessToken mentah); dibaca ulang saat berubah |
| `token_source` | — | `{sqlite, provider, ttl}` untuk baca token dari DB router (opsional) |
| `default_model` | gpt-6.2 | Model default kalau request tidak menyebut model |
| `impersonate` | safari15_3 | Browser fingerprint untuk curl_cffi |
| `proxy` | null | Proxy untuk request ke ChatGPT, mis. `socks5://127.0.0.1:40000` |
| `history_disabled` | true | Tidak simpan chat ke history akun |
| `file_mode` | parse | `parse` = extract teks lokal; `upload` = upload file ke ChatGPT |
| `log_requests` | true | Log request ke stderr/journal |
| `retry_attempts` | 3 | Retry kalau error transient (429/5xx) |
| `request_timeout_sec` | 120 | Timeout request ke ChatGPT |

## Models

Katalog diambil dari `GET https://chatgpt.com/backend-api/models` (mengikuti akun yang dipakai). Default: **`gpt-6.2`**.

| Nama | Slug | Keterangan |
|---|---|---|
| `gpt-6.2` / `gpt-6-2` | `gpt-6-2` | GPT-6.2, default, reasoning auto |
| `gpt-6.2-instant` | `gpt-6-2-instant` | GPT-6.2 Instant, tanpa reasoning |
| `gpt-6.2-thinking` | `gpt-6-2-thinking` | GPT-6.2 Thinking (effort standard/extended) |
| `gpt-6`, `gpt-6-instant`, `gpt-6-thinking`, `gpt-6-mini`, `gpt-6-t-mini` | slug sama | Generasi GPT-6 |
| `gpt-5.6` (`gpt-5-6`), `gpt-5.6-instant`, `gpt-5.6-thinking`, `gpt-5.6-mini`, `gpt-5.6-t-mini` | `gpt-5-6*` | Generasi 5.6 (legacy, deprecated 23 Des 2026) |
| `gpt-6.3-astra-wm`, `gpt-6.2-astra-wm`, `gpt-6.2-sol-wm`, `gpt-6.1-terra-wm`, `gpt-6.1-sol-wm`, `gpt-6-astra-wm`, `gpt-6-luna-wm`, `gpt-6-sol-wm`, `gpt-5.6-sol-wm`, `gpt-5.6-terra-wm`, `gpt-5.6-luna-wm` | slug sama | Varian `-wm` (work mode), reasoning, 262k token |
| `research` | `research` | Deep Research (di sini jadi chat biasa) |
| `gpt-5.6-luna`, `gpt-5.6-luna-mini` | `gpt-5-6`, `gpt-5-6-mini` | Alias lama dipertahankan |

Arti suffix:

- `-instant` → `reasoning_type: none`, jawab langsung, paling cepat
- `-thinking` → `reasoning_type: reasoning`, budget token lebih besar
- `-mini` / `-t-mini` → varian kecil; `t-mini` = thinking mini
- `-wm` → *work mode model* (artefak/dokumen)

Cek daftar live: `curl http://localhost:6970/v1/models`

## Troubleshooting

| Masalah | Solusi |
|---|---|
| `address already in use` | `fuser -k 6970/tcp` atau ganti port di config + service |
| 401 token expired | Ambil token baru dari /api/auth/session, update config, `systemctl --user restart <service>` |
| 401 `token_revoked` | Sesi sudah diinvalidasi server; ambil ulang JSON dari browser setelah reload. Kalau `token_file`, bridge otomatis fallback ke sumber lain |
| 403 unusual activity | Request terdeteksi sebagai bot; biasanya sementara. Tunggu 1–2 jam, pastikan tidak pakai proxy yang di-flag, atau ganti IP |
| 403 conversation tanpa PoW | Pipeline wajib menyelesaikan proof-of-work (`openai-sentinel-proof-token`); jangan kirim chat token tanpa proof |
| Log service | `journalctl --user -u chatgpt-web2api -f` |
| Dependencies | `.venv/bin/pip install -r requirements.txt` |

## ⚠️ Security

- **Jangan commit `config*.json`** — sudah ada di `.gitignore`
- Config berisi token sensitif, jangan share
- `api_keys` = akses ke server Anda. Kalau host `0.0.0.0`, pastikan pakai API key dan/atau firewall
- Rotate token secara berkala

## License

MIT
