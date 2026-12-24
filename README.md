# IoT5_5C — Dashboard & Cloud Kelas 5C

## 1. Identitas & Tanggung Jawab
- **Kelas / Kelompok**: Kelompok `6` Kelas `5C`
- **Fokus tugas**: Dashboard pemantauan, penghubung lokal ke cloud, ingestion MQTT, dan penyimpanan Neon PostgreSQL
- **Tenant / Device Terdaftar**: `g06` / `g06-b01`, `g06-b02`, `g06-b03`
- **Nama / NRP**: Moch Ilham Fandy R (`2042241107`)
- **Tanggung jawab**:
  - Dasbor pemantauan D1–D6 (`platform/dasbor/server_dasbor.py`)
  - Penghubung perangkat lokal ke broker cloud MQTT TLS (`tools/jembatan_serial_esp.py`)
  - Layanan ingestion dan validasi JSON Schema (`platform/ingestion/layanan_ingestion.py`)
  - Penyimpanan cloud Neon PostgreSQL serta kueri agregasi
  - Konfigurasi broker, API dasbor, dan tampilan browser lokal

## 2. Alur Koneksi dari Lokal ke Cloud

```mermaid
flowchart LR
    A[ESP32-S3 lokal] -->|USB serial COM| B[jembatan_serial_esp.py]
    B -->|MQTT JSON TLS port 8883| C[CloudAMQP MQTT]
    C -->|Topik iot5/+/+/#| D[layanan_ingestion.py]
    D -->|DATABASE_URL| E[(Neon PostgreSQL)]
    E -->|Kueri SQL| F[server_dasbor.py]
    F -->|HTTP localhost| G[Browser Dashboard]
```

1. ESP32-S3 mengirim keluaran inferensi melalui USB serial ke komputer lokal.
2. `tools/jembatan_serial_esp.py` membaca serial, mengubah keluaran menjadi JSON kontrak v1.0, lalu menerbitkan ke broker CloudAMQP melalui MQTT TLS.
3. `platform/ingestion/layanan_ingestion.py` berlangganan `iot5/+/+/#`, memvalidasi muatan, lalu menyimpan data ke Neon PostgreSQL.
4. `platform/dasbor/server_dasbor.py` membaca data cloud tersebut dan menampilkannya sebagai D1–D6 pada browser lokal.
5. Kredensial broker dan database dibaca dari `.env` lokal. Salin `.env.contoh` menjadi `.env`, lalu isi nilai nyata tanpa meng-commit berkas `.env`.

Konfigurasi penting:

- `IOT5_MQTT_HOST` dan `IOT5_MQTT_PORT` untuk broker cloud.
- `IOT5_MQTT_TLS=true` untuk MQTT TLS.
- `IOT5_MQTT_USER` dan `IOT5_MQTT_PASS` untuk autentikasi broker.
- `DATABASE_URL` untuk koneksi Neon PostgreSQL.
- `IOT5_DASBOR_HOST` dan `IOT5_DASBOR_PORT` untuk akses dasbor lokal.

## 3. Menjalankan Dashboard & Cloud

Siapkan konfigurasi lokal:

```powershell
Copy-Item .env.contoh .env
```

Isi `IOT5_MQTT_*` dan `DATABASE_URL` pada `.env`, lalu jalankan layanan:

```bash
python platform/ingestion/layanan_ingestion.py
python platform/dasbor/server_dasbor.py
```

Untuk mengirim data ESP32-S3 lokal ke broker cloud:

```bash
python tools/jembatan_serial_esp.py --port COM12
```

Buka `http://127.0.0.1:8080` untuk melihat dashboard. Port dapat diubah melalui `IOT5_DASBOR_PORT`.

## 4. Daftar Versi Alat & Pustaka
- **Python & Pustaka**: `Python 3.15.2` (`jsonschema`, `paho-mqtt`, `psycopg[binary]`)
- **Basis Data Cloud**: Neon PostgreSQL (`DATABASE_URL`, koneksi TLS)
- **Broker MQTT Cloud**: CloudAMQP TLS port `8883`
- **Broker Lokal**: Eclipse Mosquitto (`broker/mosquitto.conf` + `broker/acl.conf`)
- **Perangkat Lokal**: ESP32-S3 dengan keluaran inferensi melalui USB serial
- **Dashboard**: Server HTTP Python lokal dengan API data cloud

## 5. Peta Berkas Dashboard & Cloud

| Komponen / Keluaran | Berkas Utama |
| :--- | :--- |
| Tampilan dashboard D1–D6 | `platform/dasbor/server_dasbor.py` |
| Desain dashboard baru | `platform/dasbor/iot5_dasbor_5c.figcraft`, `platform/dasbor/iot5_dasbor_5c.png` |
| API ringkasan dashboard | `platform/dasbor/server_dasbor.py`, `hasil/rekaman_dasbor_api.json` |
| Jembatan ESP32-S3 lokal ke cloud | `tools/jembatan_serial_esp.py` |
| Konfigurasi broker cloud dan database | `.env.contoh`, `.gitignore` | `.env`
| Penerimaan dan validasi MQTT | `platform/ingestion/layanan_ingestion.py`, `platform/skema/muatan_v1.0.json` |
| Skema Neon PostgreSQL | `platform/basisdata/skema.sql`, `platform/basisdata/migrasi/001_awal.sql` |
| Kueri data dashboard/cloud | `platform/dasbor/server_dasbor.py`, `platform/basisdata/skema.sql` |
| Bukti verifikasi alur cloud | `hasil/verifikasi_5c.log`, `hasil/waktu_eksekusi_kueri.log` |
| Rekaman keluaran dashboard | `hasil/rekaman_dasbor_api.json` |
| Pemeriksaan bebas kredensial | `hasil/pemindaian_kredensial_T-SEC-04.log` |

## 6. Pernyataan Bebas Kredensial
Repositori, arsip, tangkapan antarmuka, dan riwayat `git commit` ini tidak memuat kata sandi, token, kunci privat, maupun sertifikat klien (`hasil/pemindaian_kredensial_T-SEC-04.log`: 0 temuan). Seluruh kredensial disuntikkan dari `.env` lokal yang diabaikan oleh `.gitignore` (lihat `.env.contoh`).
