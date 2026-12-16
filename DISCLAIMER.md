# Disclaimer / Penafian

**Bahasa Indonesia** · [English](#english)

---

## Bahasa Indonesia

### Intinya

**ChatGPT Web2API adalah proyek independen dan tidak resmi. Proyek ini tidak terafiliasi, tidak disponsori, tidak didukung, dan tidak disetujui oleh OpenAI** maupun entitas terkaitnya. Anda memakainya dengan prinsip **DYOR (Do Your Own Research)**: pelajari sendiri cara kerjanya dan risikonya, lalu putuskan sendiri.

### 1. Tidak terafiliasi

- "OpenAI", "ChatGPT", "GPT", dan nama atau logo terkait adalah merek dagang pemiliknya masing-masing. Nama tersebut dipakai hanya untuk menjelaskan kompatibilitas.
- Proyek ini tidak menjual, menyediakan, atau membagikan akun, kredensial, token, kuota, maupun akses ke layanan OpenAI.

### 2. DYOR, risiko ada di Anda

- Proyek ini berinteraksi dengan antarmuka web chatgpt.com yang **bukan API publik yang didokumentasikan**. Antarmuka itu bisa berubah atau diblokir kapan saja tanpa pemberitahuan, sehingga fitur dapat berhenti bekerja sewaktu-waktu.
- Memakai perangkat lunak semacam ini **dapat melanggar ketentuan layanan (Terms of Use) OpenAI**. Akibatnya bisa berupa pembatasan, penangguhan, atau penutupan akun ChatGPT Anda. Baca dan pahami ketentuan OpenAI sebelum memakai.
- Anda sendiri yang bertanggung jawab atas akun yang Anda hubungkan, atas biaya dan langganan terkait, dan atas kepatuhan terhadap hukum yang berlaku di tempat Anda.
- Gunakan hanya **akun milik Anda sendiri** atau akun yang Anda berwenang memakainya.

### 3. Penggunaan yang tidak didukung

Proyek ini tidak dibuat dan tidak boleh dipakai untuk:

- menjual kembali, menyewakan, atau membagikan akses akun ChatGPT kepada pihak lain;
- menghindari batas penggunaan, pembayaran, atau kontrol keamanan OpenAI secara massal;
- aktivitas ilegal, penyalahgunaan, spam, atau pelanggaran hak pihak lain.

### 4. Kredensial dan data

- Token akun disimpan **hanya di mesin Anda** (`data/state.json`, mode `0600`). Pengelolaan, pengamanan, dan pencadangan folder `data/` sepenuhnya tanggung jawab Anda.
- Siapa pun yang memegang token atau API key dapat memakai akun Anda. Jangan bagikan, jangan commit ke repositori, dan lindungi port gateway dengan API key dan password admin.
- Isi prompt dan balasan tidak dicatat secara default. Bila Anda menyalakannya, Anda bertanggung jawab atas data yang tersimpan.

### 5. Tanpa jaminan

Perangkat lunak ini disediakan **"APA ADANYA" (AS IS)**, tanpa jaminan apa pun, tersurat maupun tersirat, termasuk jaminan kelayakan untuk diperjualbelikan, kesesuaian untuk tujuan tertentu, dan tidak melanggar hak pihak lain. Tidak ada jaminan ketersediaan, keakuratan, atau keamanan.

### 6. Batasan tanggung jawab

Dalam batas maksimum yang diizinkan hukum, penulis dan kontributor **tidak bertanggung jawab** atas kerugian apa pun yang timbul dari penggunaan atau ketidakmampuan menggunakan proyek ini, termasuk kehilangan akun, kehilangan data, gangguan layanan, biaya, atau kerugian tidak langsung lainnya.

### 7. Lisensi

Kode dirilis di bawah lisensi MIT. Lisensi itu berlaku untuk kode proyek ini saja dan **tidak memberi hak apa pun atas layanan, merek, atau konten OpenAI**.

---

## English

### In short

**ChatGPT Web2API is an independent, unofficial project. It is not affiliated with, sponsored by, endorsed by, or approved by OpenAI** or any of its related entities. You use it on a **DYOR (Do Your Own Research)** basis: learn how it works and what the risks are, then decide for yourself.

### 1. No affiliation

- "OpenAI", "ChatGPT", "GPT" and related names or logos are trademarks of their respective owners. They are used only to describe compatibility.
- This project does not sell, provide or distribute accounts, credentials, tokens, quota or access to OpenAI services.

### 2. DYOR, the risk is yours

- This project talks to the chatgpt.com web interface, which is **not a documented public API**. It can change or be blocked at any time without notice, so features may stop working at any moment.
- Using software like this **may violate OpenAI's Terms of Use**. The result can be limits on, suspension of, or termination of your ChatGPT account. Read and understand OpenAI's terms before use.
- You are solely responsible for the accounts you connect, for related fees and subscriptions, and for complying with the laws that apply where you are.
- Use only **your own accounts**, or accounts you are authorized to use.

### 3. Unsupported use

This project is not built for, and must not be used for:

- reselling, renting out or sharing access to ChatGPT accounts with others;
- bulk circumvention of OpenAI usage limits, billing or security controls;
- illegal activity, abuse, spam, or infringing the rights of others.

### 4. Credentials and data

- Account tokens are stored **only on your machine** (`data/state.json`, mode `0600`). Managing, securing and backing up the `data/` folder is entirely your responsibility.
- Anyone holding a token or an API key can use your account. Never share them, never commit them, and protect the gateway port with API keys and an admin password.
- Prompt and reply bodies are not logged by default. If you turn that on, you are responsible for the data stored.

### 5. No warranty

This software is provided **"AS IS"**, without warranty of any kind, express or implied, including warranties of merchantability, fitness for a particular purpose and non-infringement. There is no guarantee of availability, accuracy or security.

### 6. Limitation of liability

To the maximum extent permitted by law, the authors and contributors are **not liable** for any loss arising from use of, or inability to use, this project, including loss of accounts, loss of data, service interruption, costs or any other indirect damages.

### 7. License

The code is released under the MIT license. That license covers this project's code only and **grants no rights to OpenAI's services, trademarks or content**.
