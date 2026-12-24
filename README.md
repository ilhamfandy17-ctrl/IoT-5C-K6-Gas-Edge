# IoT5_5C — Platform Dashboard & Cloud Kelas 5C

## 1. Identitas & Tanggung Jawab
- **Kelas**: 5C (Platform Cloud, Server OTA, Statistik, dan Pembangkit Laporan PDF Otomatis)
- **Nomor Kelompok / Pasangan Lintas Kelas**: Pasangan Kelompok `6` Kelas 5A (Tugas **P3 / D3** — *Gas Sensor Array Under Dynamic Gas Mixtures*, DOI: `10.24432/C5WP4C`)
- **Tenant / Device Terdaftar**: `g06` / `g06-b01`, `g06-b02`, `g06-b03`
- **Nama / NRP**: Moch Ilham Fandy R (`2042241107`)
- **Tanggung jawab**:
  - Dasbor pemantauan D1–D6 (`platform/dasbor/server_dasbor.py`)
  - Penghubung perangkat lokal ke broker cloud MQTT TLS
  - Layanan ingestion dan validasi JSON Schema (`platform/ingestion/layanan_ingestion.py`)
  - Penyimpanan cloud Neon PostgreSQL serta kueri agregasi
  - Server OTA, konfigurasi broker, statistik, dan laporan otomatis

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

## 3. Perintah Tunggal (Rantai Laporan Otomatis & Kompilasi Laporan Utama)
### A. Perintah Tunggal Rantai Pembangkit Laporan Otomatis (Bagian 12.1 & Listing D.8)
```bash
./laporan_otomatis/jalankan.sh 2026-12-12T00:00:00Z 2026-12-12T23:59:59Z
```
*(Untuk verifikasi penuh seluruh 24 butir matriks pengujian Lampiran C.2 dari nol: `/Users/moreno/miniconda3/envs/datamining/bin/python tools/uji_5c_lengkap.py`)*

### B. Perintah Tunggal Kompilasi Laporan Teknis Utama Kelas 5C (`dok/laporan.pdf`)
```bash
cd dok && pdflatex -interaction=nonstopmode -no-shell-escape tangkapan_dasbor/bukti_antarmuka_dasbor.tex && mv bukti_antarmuka_dasbor.pdf tangkapan_dasbor/ && rm -f bukti_antarmuka_dasbor.aux bukti_antarmuka_dasbor.log && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex && bibtex laporan && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex
```

## 4. Daftar Versi Alat & Pustaka
- **Python & Pustaka**: `Python 3.15.2` (`jsonschema`, `numpy`, `scipy`, `paho-mqtt`, `psycopg[binary]`)
- **Basis Data Cloud**: Neon PostgreSQL (`DATABASE_URL`, koneksi TLS)
- **Broker MQTT**: `Eclipse Mosquitto` (`broker/mosquitto.conf` + `broker/acl.conf`) & broker uji lintas jaringan `broker.hivemq.com:1883`
- **Crate Rust / ESP-IDF Pasangan 5A**: `rustc 1.96.0`, `ESP-IDF v5.3.3` (Jalur B `std` pada `ESP32-S3-N16R8`)
- **gnuplot**: `gnuplot 6.0 patchlevel 4`
- **Distribusi TeX**: `TeX Live 2026` (`pdflatex -no-shell-escape` / `bibtex`)

## 5. Peta Berkas Keluaran ke Angka & Gambar di Laporan
| Tabel / Gambar / Statistik di Laporan | Berkas Sumber (`.json`, `.csv`, `.dat`, `.gp`, `.log`) |
| :--- | :--- |
| Penolakan validasi 5 kelas (`T-ING-01` s.d. `T-ING-05`) | `hasil/surat_mati_contoh.csv`, `hasil/penghitung_penerimaan.csv` |
| Deduplikasi QoS 1 & batasan DB (`T-MQTT-04`, `T-DB-01`) | `hasil/bukti_dedup.log`, `platform/basisdata/skema.sql` |
| Penyaringan `synthetic` & kinerja indeks (`T-DB-02`, `T-DB-03`) | `laporan_otomatis/query/*.sql`, `hasil/waktu_eksekusi_kueri.log` |
| Dasbor 6 komponen D1–D6 & deteksi mandek (`T-DSH-01..03`) | `hasil/rekaman_dasbor_api.json`, `dok/tangkapan_dasbor/bukti_antarmuka_dasbor.pdf` |
| Registri, pemotong biner, & riwayat gagal OTA (`T-OTS-01..03`) | `hasil/registri_firmware.csv`, `hasil/keluaran_pemotong_ota.log`, `broker/acl.conf` |
| Keenam kelompok statistik & uji Mann–Whitney (`T-STA-01..03`) | `hasil/stat.json`, `hasil/stat.json.sha256`, `hasil/perbandingan_manual_T-STA-02.md` |
| Reproduktibilitas 2$\times$ jalan & PDF otomatis (`T-REP-01..03`) | `hasil/reproduktibilitas_T-REP-02.log`, `hasil/laporan_*.pdf`, `hasil/laporan_*.pdf.sha256` |
| Keamanan anti-injeksi & bebas kredensial (`T-SEC-01..04`) | `hasil/log_pembangkitan_T-SEC.log`, `hasil/pemindaian_kredensial_T-SEC-04.log` |
| Gambar 1–4 laporan utama & Gambar 1–5 laporan otomatis | `hasil/dat/*.dat` (`dok/dat/*.dat`), `laporan_otomatis/gnuplot/*.gp` (`dok/gnuplot/*.gp`) |
| Uji Integrasi `I1` lintas kelas 5A–5C | `kontrak/berita_acara_integrasi_I1_I6.md`, `../4_Test_5C/laporan_I1.md` |

## 6. Daftar Butir yang Belum Selesai (Status Terbuka)
- Pelaksanaan sesi integrasi lapangan `I2` s.d. `I6` bersama papan fisik `ESP32-S3` Kelompok 6 Kelas 5A pada jadwal integrasi laboratorium (tahap `I1` telah **LULUS** penuh).

## 7. Daftar Pernyataan `[PERLU VERIFIKASI]`
- *Data sesi lapangan fisik `I2`–`I6` pada basis data platform* (`[PERLU VERIFIKASI]`: data uji di `hasil/stat.json` saat ini dibangkitkan oleh rangkaian pembuktian otomatis `tools/uji_5c_lengkap.py` menunggu jadwal sesi sinkronisasi perangkat keras bersama mitra 5A).
- *Sertifikat TLS broker laboratorium* (`[PERLU VERIFIKASI]`: konfigurasi broker & ACL sudah siap, sedangkan uji `I1` menggunakan `broker.hivemq.com:1883` non-TLS menunggu penyediaan sertifikat broker laboratorium).

## 8. Pernyataan Bebas Kredensial
Repositori, arsip, tangkapan antarmuka, dan riwayat `git commit` ini tidak memuat kata sandi, token, kunci privat, maupun sertifikat klien (`hasil/pemindaian_kredensial_T-SEC-04.log`: 0 temuan). Seluruh kredensial disuntikkan dari `.env` lokal yang diabaikan oleh `.gitignore` (lihat `.env.contoh`).
