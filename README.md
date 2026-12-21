<div align="center">

<img src="docs/assets/logo.svg" alt="ChatGPT Web2API" width="120" />

# ChatGPT Web2API

**Akun ChatGPT Anda. Satu endpoint kompatibel OpenAI. Login lewat browser, rotasi multi-akun, log lengkap.**

Gateway self-hosted yang mengubah akun ChatGPT web (chatgpt.com) menjadi API kompatibel OpenAI untuk Cherry Studio, Open WebUI, Cline, Codex CLI, dan SDK OpenAI, lengkap dengan dashboard, pool multi-akun, dan failover otomatis.

![Python >= 3.9](https://img.shields.io/badge/python-%3E%3D3.9-3776AB?logo=python&logoColor=white)
![Docker ready](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
![OpenAI compatible](https://img.shields.io/badge/API-OpenAI%20compatible-000000)
![Multi-account](https://img.shields.io/badge/multi--account-failover-0A84FF)
[![License: MIT](https://img.shields.io/badge/license-MIT-64748B)](#lisensi)

**Bahasa Indonesia** · [English](README.en.md) · [Mulai Cepat](#mulai-cepat) · [Hubungkan Klien](#hubungkan-klien) · [Model](#model) · [Operasional](#operasional) · [Disclaimer](DISCLAIMER.md)

</div>

> [!IMPORTANT]
> **Proyek tidak resmi. Tidak terafiliasi, tidak disponsori, dan tidak didukung oleh OpenAI.** Gunakan dengan akun milik sendiri dan **Do Your Own Research (DYOR)**: Anda menanggung sendiri risiko, termasuk pembatasan atau penangguhan akun. Baca [DISCLAIMER.md](DISCLAIMER.md) sebelum memakai.

---

## Mulai Cepat

Butuh Python 3.9+ (atau Docker) dan satu akun ChatGPT.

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
read -r -s -p 'Admin password (>= 12 karakter): ' GATEWAY_ADMIN_PASSWORD; echo; export GATEWAY_ADMIN_PASSWORD
```

```bash
docker compose up -d --build
```

**Selesaikan di browser:** buka **http://127.0.0.1:6970/admin/**, lalu

1. **Akun → Login dengan ChatGPT**, login di tab OpenAI
2. **API key → Buat key**, simpan key (`sk-c2a-…`, hanya tampil sekali)
3. **Setup klien**, salin base URL dan contoh konfigurasi

![Dashboard tema gelap (data demo)](docs/assets/dashboard-dark.png)

<details>
<summary><strong>Tangkapan layar lain (tema terang dan mobile)</strong></summary>

| Tema terang | Mobile |
|---|---|
| ![Tema terang](docs/assets/dashboard-light.png) | ![Mobile](docs/assets/dashboard-mobile.png) |

Semua tangkapan layar memakai data demo.

</details>

---

## Fitur

- **Login browser**: OAuth 2.0 + PKCE di halaman resmi OpenAI. Password ChatGPT tidak pernah lewat gateway.
- **Pool multi-akun**: round robin, least used, atau fill first; prioritas per akun; batas request bersamaan per akun.
- **Failover**: 429, 403 anti-bot, 5xx, dan token ditolak otomatis dicoba ke akun lain; akun bermasalah masuk cooldown.
- **Sisa usage & billing**: tiap kartu akun menampilkan sisa kuota per jendela (mis. 5 jam dan mingguan) beserta waktu reset, kredit, dan tanggal berakhirnya langganan ChatGPT. Diperbarui otomatis tiap 15 menit (atur di Pengaturan), saat akun kena limit, atau lewat tombol **Cek usage semua**.
- **Token otomatis**: refresh sebelum kedaluwarsa dan saat 401; status "perlu login ulang" bila refresh gagal.
- **Dashboard** `/admin/`: Ringkasan, Akun, Log request, Log sistem, Setup klien, Playground, API key, Pengaturan. Indonesia/English, terang/gelap, responsif.
- **Log lengkap**: tiap request mencatat akun, percobaan per akun, failover, TTFB, durasi, estimasi token, key, dan IP. Isi prompt/balasan opsional (mati secara default).
- **API**: `/v1/chat/completions`, `/v1/responses`, `/v1/models`, streaming SSE, lampiran TXT/PDF/DOCX/XLSX dan gambar.
- **Keamanan**: API key disimpan sebagai hash SHA-256, password admin scrypt, cookie HttpOnly + SameSite=Strict, CSRF, cek Origin, state file mode `0600`.

### Perbandingan dengan v1

| | v1 | v2 |
|---|---|---|
| Tambah akun | Salin `accessToken` ke `config.json`, restart | Klik **Login dengan ChatGPT** |
| Banyak akun | 1 instance + 1 port + 1 service per akun | Semua akun di satu port |
| Token kedaluwarsa | Ambil ulang manual | Refresh otomatis |
| Akun kena limit | Request gagal | Cooldown + failover |
| Sisa kuota | Tidak terlihat | Bar sisa usage + tanggal berakhir billing per akun |
| Log | `journalctl` | Log request + log sistem di dashboard |
| API key | Teks polos di config | Dibuat di dashboard, disimpan sebagai hash |

---

## Hubungkan Klien

| Pengaturan | Nilai |
|---|---|
| **Base URL** | `http://127.0.0.1:6970/v1` |
| **API key** | Key dari halaman **API key** |
| **Model** | `gpt-6.2` (default), daftar lengkap di `GET /v1/models` |
| **Endpoint** | `GET /v1/models` · `POST /v1/chat/completions` · `POST /v1/responses` |

```bash
curl http://127.0.0.1:6970/v1/chat/completions \
  -H "Authorization: Bearer $CHATGPT_WEB2API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-6.2","messages":[{"role":"user","content":"Halo"}],"stream":true}'
```

<details>
<summary><strong>Contoh: Codex CLI, Python, Cherry Studio / Open WebUI / Cline</strong></summary>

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
    messages=[{"role": "user", "content": "Halo!"}],
)
print(resp.choices[0].message.content)
```

**Cherry Studio / Open WebUI / Cline:** pilih provider *OpenAI Compatible*, isi Base URL dan API key di atas.

**Lampiran:** kirim part `{"type":"file","file":{"file_data":"data:…","filename":"x.pdf"}}` atau `image_url`. TXT/PDF/DOCX/XLSX di-parse lokal jadi teks; gambar di-upload.

</details>

---

## Model

Katalog bawaan (`GET /v1/models` untuk daftar langsung):

| Nama | Keterangan |
|---|---|
| `gpt-6.2` | Default, reasoning otomatis |
| `gpt-6.2-instant` / `gpt-6.2-thinking` | Tanpa reasoning / reasoning lebih dalam |
| `gpt-6`, `gpt-6-instant`, `gpt-6-thinking`, `gpt-6-mini`, `gpt-6-t-mini` | Generasi GPT-6 |
| `gpt-6.3-astra-wm`, `gpt-6.2-sol-wm`, … | Varian `-wm` (work mode) |
| `research` | Deep Research (diperlakukan sebagai chat biasa) |

Ketersediaan model bergantung pada akun. Model baru yang belum ada di katalog: tambahkan slug-nya di **Pengaturan → Slug model tambahan**. Nama lama seperti `gpt-6-2` tetap diterima sebagai alias.

---

## Cara Kerja Login Browser

Gateway memakai client OAuth publik milik Codex CLI. Redirect-nya terdaftar tetap ke `http://localhost:1455/auth/callback`.

- **Browser di mesin yang sama dengan gateway:** gateway mendengarkan port 1455 dan login selesai otomatis.
- **Gateway di server:** setelah login, browser membuka `localhost:1455` dan menampilkan "tidak bisa terhubung". Itu normal. Salin URL lengkap dari address bar, tempel di dialog **Selesaikan login**.

Token tersimpan di `data/state.json` (mode `0600`). Refresh token OAuth berotasi; gateway selalu menyimpan yang terbaru.

**Cadangan:** **Akun → Import session** menerima JSON dari `https://chatgpt.com/api/auth/session` (atau `accessToken` mentah). Akun dengan `sessionToken` bisa refresh otomatis; yang hanya `accessToken` tidak.

---

## Operasional

### Opsi

| Opsi | Env | Default |
|---|---|---|
| `--host` | `GATEWAY_HOST` | `0.0.0.0` |
| `--port` | `GATEWAY_PORT` | `6970` |
| `--data-dir` | `GATEWAY_DATA_DIR` | `./data` |
| — | `GATEWAY_ADMIN_PASSWORD` | — (min. 12 karakter) |
| — | `GATEWAY_CALLBACK_HOST` | — (`0.0.0.0` di Docker) |

### Akses dashboard dari jaringan (VPS)

Tanpa password, dashboard **hanya** bisa dibuka dari mesin yang sama (localhost). Untuk akses remote, set password dulu:

```bash
.venv/bin/python3 chatgpt_web2api.py set-password
```

Atau set `GATEWAY_ADMIN_PASSWORD`. Alternatif: buka dashboard lewat tunnel SSH lalu set password di **Pengaturan**:

```bash
ssh -L 6970:127.0.0.1:6970 user@vps
```

Di belakang reverse proxy HTTPS, kirim `X-Forwarded-Proto: https` agar cookie memakai flag `Secure`.

### Migrasi dari v1

```bash
.venv/bin/python3 chatgpt_web2api.py import-config config.json
```

Mengimpor `access_token`/`refresh_token` (sebagai akun), `api_keys` (sebagai API key), dan pengaturan (`default_model`, `proxy`, `impersonate`, dll.). Ulangi untuk `config-6971.json` dst., lalu matikan service lama per port:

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

Data tersimpan di volume `chatgpt-web2api-data`. Port 6970 dan 1455 hanya dipublish ke `127.0.0.1`; gunakan reverse proxy HTTPS atau tunnel SSH untuk akses remote.

### Endpoint lain

| Endpoint | Keterangan |
|---|---|
| `GET /health` | Status proses + jumlah akun |
| `GET /ready` | `200` bila ada akun yang bisa melayani, `503` bila tidak |
| `/admin/` | Dashboard |
| `/admin/api/*` | API dashboard (butuh sesi admin + CSRF) |

### Kode error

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

---

## Struktur Proyek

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
DISCLAIMER.md          disclaimer dan batasan tanggung jawab
```

Test:

```bash
python3 -m unittest discover -s tests
```

---

## Keamanan

- `data/` berisi token akun. Jangan commit dan jangan bagikan (sudah di `.gitignore`).
- Biarkan **Wajib API key** menyala bila port bisa diakses dari jaringan.
- Isi prompt/balasan tidak dicatat kecuali **Simpan isi prompt & balasan** dinyalakan.

## Dokumentasi

| Dokumen | Isi |
|---|---|
| [README.en.md](README.en.md) | English version of this document |
| [DISCLAIMER.md](DISCLAIMER.md) | Disclaimer, DYOR, tidak terafiliasi dengan OpenAI |
| [DESIGN.md](DESIGN.md) | Design system dashboard (token, komponen, aksesibilitas) |

---

<div align="center">

[Lisensi MIT](#lisensi) · [Disclaimer](DISCLAIMER.md) · [English](README.en.md)

<sub>Perangkat lunak self-hosted tidak resmi. Tidak ada kredensial, token, atau akun OpenAI yang didistribusikan. "ChatGPT" dan "OpenAI" adalah merek dagang pemiliknya masing-masing.</sub>

</div>

## Lisensi

MIT. Proyek ini tidak terafiliasi dengan OpenAI. Gunakan dengan akun milik sendiri dan patuhi ketentuan layanan OpenAI.
