# ChatGPT Web2API

Gateway **kompatibel OpenAI** untuk akun ChatGPT web (chatgpt.com), dengan **dashboard**, **login lewat browser**, **pool multi-akun + failover**, dan **log lengkap**.

v2 mengganti total model lama (cookie/token manual, 1 akun = 1 port). Sekarang **satu proses, satu port, banyak akun**.

| | v1 | v2 |
|---|---|---|
| Tambah akun | Salin `accessToken` ke `config.json`, restart | Klik **Login dengan ChatGPT** di dashboard |
| Banyak akun | 1 instance + 1 port + 1 service per akun | Semua akun di satu port, dirotasi otomatis |
| Token kedaluwarsa | Ambil ulang manual | Refresh otomatis (OAuth refresh token) |
| Akun kena limit | Request gagal | Cooldown + failover ke akun lain |
| Log | `journalctl` | Log request + log sistem di dashboard |
| API key | Teks polos di config | Dibuat di dashboard, disimpan sebagai hash SHA-256 |

## Fitur

- Endpoint: `GET /v1/models`, `POST /v1/chat/completions`, `POST /v1/responses`, streaming SSE
- **Login browser**: OAuth 2.0 + PKCE di halaman resmi OpenAI. Password ChatGPT tidak pernah lewat gateway
- **Pool akun**: round robin / least used / fill first, prioritas per akun, batas request bersamaan per akun
- **Failover**: 429, 403 anti-bot, 5xx, dan token ditolak dicoba ke akun lain; akun bermasalah diberi cooldown
- **Token**: refresh otomatis sebelum kedaluwarsa, refresh ulang saat 401, status "perlu login ulang" bila refresh gagal
- **Dashboard** (`/admin/`): Ringkasan, Akun, Log request, Log sistem, Setup klien, Playground, API key, Pengaturan. Bahasa Indonesia/English, tema terang/gelap, responsif
- **Log lengkap**: tiap request mencatat akun, setiap percobaan per akun, failover, TTFB, durasi, estimasi token, key, IP klien. Isi prompt/balasan opsional (mati secara default)
- Lampiran TXT/PDF/DOCX/XLSX di-parse lokal, gambar di-upload (sama seperti v1)
- Bypass anti-bot: `curl_cffi` impersonation, proof-of-work, sentinel token
- Keamanan: password admin scrypt, cookie HttpOnly + SameSite=Strict, CSRF, cek Origin, state file mode `0600`

## Instalasi

Butuh Python 3.9+.

```bash
git clone https://github.com/syafrieyunizar/chatgpt-web2api.git
```

```bash
cd chatgpt-web2api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python3 chatgpt_web2api.py
```

Buka **http://127.0.0.1:6970/admin/**, lalu:

1. **Akun → Login dengan ChatGPT** → login di tab OpenAI
2. **API key → Buat key** → simpan key (`sk-c2a-…`, hanya tampil sekali)
3. **Setup klien** → salin base URL dan contoh konfigurasi

Opsi CLI:

| Opsi | Env | Default |
|---|---|---|
| `--host` | `GATEWAY_HOST` | `0.0.0.0` |
| `--port` | `GATEWAY_PORT` | `6970` |
| `--data-dir` | `GATEWAY_DATA_DIR` | `./data` |
| — | `GATEWAY_ADMIN_PASSWORD` | — (password admin, min. 12 karakter) |
| — | `GATEWAY_CALLBACK_HOST` | — (`0.0.0.0` di Docker) |

## Akses dashboard dari jaringan (VPS)

Tanpa password, dashboard **hanya** bisa dibuka dari mesin yang sama (localhost). Untuk akses remote, set password dulu:

```bash
.venv/bin/python3 chatgpt_web2api.py set-password
```

Atau set env `GATEWAY_ADMIN_PASSWORD`. Bisa juga dari **Pengaturan → Password admin** saat membuka dashboard di localhost (mis. lewat `ssh -L 6970:127.0.0.1:6970 user@vps`).

Di belakang reverse proxy HTTPS, kirim `X-Forwarded-Proto: https` agar cookie memakai flag `Secure`.

## Cara kerja login browser

Gateway memakai client OAuth publik milik Codex CLI resmi. Redirect-nya terdaftar tetap ke `http://localhost:1455/auth/callback`.

- **Browser di mesin yang sama dengan gateway**: gateway mendengarkan port 1455 dan login selesai otomatis.
- **Gateway di server**: setelah login, browser membuka `localhost:1455` dan menampilkan "tidak bisa terhubung". Itu normal. Salin URL lengkap dari address bar, tempel di dialog **Selesaikan login**.

Token (access, refresh, id) tersimpan di `data/state.json` (mode `0600`). Refresh token OAuth berotasi; gateway selalu menyimpan yang terbaru.

**Cadangan:** **Akun → Import session** menerima JSON dari `https://chatgpt.com/api/auth/session` (atau `accessToken` mentah). Akun dengan `sessionToken` bisa auto-refresh lewat cookie; yang hanya `accessToken` tidak.

## Migrasi dari v1

```bash
.venv/bin/python3 chatgpt_web2api.py import-config config.json
```

Mengimpor `access_token`/`refresh_token` (sebagai akun), `api_keys` (sebagai API key), dan pengaturan (`default_model`, `proxy`, `impersonate`, dll.). Ulangi untuk `config-6971.json` dst., lalu matikan service lama per port:

```bash
systemctl --user disable --now chatgpt-web2api-6971
```

Klien lama tetap jalan dengan API key yang sama. Arahkan semua klien ke port 6970.

## systemd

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

## Docker

```bash
read -r -s -p 'Admin password (>= 12 chars): ' GATEWAY_ADMIN_PASSWORD; echo; export GATEWAY_ADMIN_PASSWORD
```

```bash
docker compose up -d --build
```

Data tersimpan di volume `chatgpt-web2api-data`. Port 6970 dan 1455 hanya dipublish ke `127.0.0.1`.

## Pakai dari klien

| Field | Nilai |
|---|---|
| Base URL | `http://127.0.0.1:6970/v1` |
| API key | key dari halaman **API key** |
| Model | `gpt-6.2` (default) atau lihat `GET /v1/models` |

```bash
curl http://127.0.0.1:6970/v1/chat/completions \
  -H "Authorization: Bearer $CHATGPT_WEB2API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-6.2","messages":[{"role":"user","content":"Halo"}],"stream":true}'
```

Codex CLI (`~/.codex/config.toml`):

```toml
model = "gpt-6.2"
model_provider = "chatgpt_web2api"

[model_providers.chatgpt_web2api]
name = "ChatGPT Web2API"
base_url = "http://127.0.0.1:6970/v1"
env_key = "CHATGPT_WEB2API_KEY"
wire_api = "responses"
```

Lampiran: kirim part `{"type":"file","file":{"file_data":"data:…","filename":"x.pdf"}}` atau `image_url`.

Model baru yang belum ada di katalog: tambahkan slug-nya di **Pengaturan → Slug model tambahan**.

## Endpoint lain

| Endpoint | Keterangan |
|---|---|
| `GET /health` | Status proses + jumlah akun |
| `GET /ready` | `200` bila ada akun yang bisa melayani, `503` bila tidak |
| `/admin/` | Dashboard |
| `/admin/api/*` | API dashboard (butuh sesi admin + CSRF) |

## Kode error

| Code | Arti |
|---|---|
| `NO_API_KEYS` / `INVALID_API_KEY` | Buat key di dashboard / key salah |
| `NO_ACCOUNTS` | Belum ada akun |
| `NO_ELIGIBLE_ACCOUNTS` | Semua akun nonaktif, cooldown, atau perlu login ulang |
| `ACCOUNTS_BUSY` / `GATEWAY_BUSY` | Batas request bersamaan tercapai |
| `RATE_LIMITED` | Semua akun yang dicoba kena 429 |
| `UPSTREAM_BLOCKED` | 403 anti-bot; ganti IP/proxy atau tunggu |
| `TOKEN_REJECTED` | Token ditolak dan refresh gagal; login ulang akun |

Detail tiap kegagalan ada di **Log request** (klik baris) dan **Log sistem**.

## Struktur

```
chatgpt_web2api.py     entry point (serve, set-password, import-config)
web2api/
  server.py            HTTP, /v1, /admin/api, failover
  chatgpt.py           klien chatgpt.com (PoW, sentinel, upload, SSE)
  oauth.py             login browser OAuth + PKCE, refresh token
  pool.py              pool akun, cooldown, refresh otomatis
  store.py             state (akun, key, pengaturan) di data/state.json
  security.py          password admin, sesi, CSRF
  logs.py              log request + log sistem (JSONL)
  admin/               dashboard (HTML/CSS/JS tanpa build)
tests/                 test offline (upstream palsu)
DESIGN.md              design system dashboard
```

Test:

```bash
python3 -m unittest discover -s tests
```

## Keamanan

- `data/` berisi token akun. Jangan commit, jangan bagikan (sudah di `.gitignore`).
- Biarkan **Wajib API key** menyala bila port bisa diakses dari jaringan.
- Isi prompt/balasan tidak dicatat kecuali **Simpan isi prompt & balasan** dinyalakan.

## Lisensi

MIT. Proyek tidak resmi; tidak berafiliasi dengan OpenAI. Gunakan dengan akun milik sendiri dan patuhi ketentuan layanan OpenAI.
