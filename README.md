# IoT5_5C — Dashboard & Cloud Kelas 5C

Repositori ini memuat platform pemantauan gas yang dikerjakan oleh Kelompok 6 Kelas 5C. Platform menerima hasil prediksi konsentrasi karbon monoksida (CO), metana (CH4), dan etilena (C2H4) dari perangkat ESP32-S3, mengirimkannya melalui broker MQTT di cloud, menyimpannya ke Neon PostgreSQL, lalu menampilkannya pada dashboard web.

Proyek ini merupakan kerja sama dua kelas. Kelas 5A mengerjakan perangkat ESP32-S3 beserta model prediksinya, sedangkan Kelas 5C mengerjakan jalur data ke cloud, penyimpanan, dan dashboard. Broker dan basis data berada di cloud, sementara layanan ingestion dan dashboard dijalankan di komputer lokal.

## 1. Identitas & Tanggung Jawab

- **Kelas / Kelompok**: Kelompok `6` Kelas `5C`
- **Nama / NRP**: Moch Ilham Fandy R (`2042241107`)
- **Fokus tugas**: Dashboard pemantauan, penghubung lokal ke cloud, ingestion MQTT, dan penyimpanan Neon PostgreSQL
- **Tenant / Device Terdaftar**: `g06` / `g06-b01`, `g06-b02`, `g06-b03`

Tenant `g06` adalah identitas kelompok pada topik MQTT, sedangkan `device_id` membedakan setiap papan. Kedua identitas ini dipakai agar data dari satu perangkat tidak tercampur dengan perangkat lain.

Rincian tanggung jawab:

| Bagian | Berkas | Penjelasan |
| :--- | :--- | :--- |
| Dashboard pemantauan D1–D6 | `platform/dasbor/server_dasbor.py` | Menampilkan status perangkat, grafik gas, status OTA, jumlah pesan, dan alarm dalam satu halaman. |
| Penghubung perangkat ke cloud | `tools/jembatan_serial_esp.py` | Membaca keluaran ESP32-S3 dari USB serial, lalu menerbitkannya ke broker melalui MQTT TLS. |
| Ingestion dan validasi | `platform/ingestion/layanan_ingestion.py` | Menerima pesan dari broker, memeriksa isinya dengan JSON Schema, lalu menyimpan pesan yang sah. |
| Penyimpanan cloud | `platform/basisdata/skema.sql` | Menentukan struktur tabel Neon PostgreSQL yang digunakan untuk penyimpanan dan kueri agregasi. |
| Konfigurasi dan API | `.env.contoh`, `platform/dasbor/server_dasbor.py` | Mengatur alamat broker, koneksi basis data, API dashboard, dan tampilan pada browser lokal. |

### Panel dashboard

| Panel | Isi | Kegunaan |
| :--- | :--- | :--- |
| D1–D2 | Perangkat terdaftar, status daring, versi firmware, slot, dan waktu terakhir dilihat | Mengetahui apakah perangkat masih aktif dan firmware yang sedang dipakai |
| D3 | Grafik CO, CH4, dan C2H4 beserta latensi inferensi | Memantau perubahan hasil prediksi gas |
| D4 | Kampanye OTA, progres, durasi, dan status | Memantau proses pembaruan firmware |
| D5 | Pesan diterima, ditolak, duplikat, dan laju penolakan | Menilai kualitas penerimaan data |
| D6 | Riwayat alarm, nilai, dan ambang | Mencatat prediksi konsentrasi yang melewati batas peringatan |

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

1. **Perangkat menghasilkan data.** ESP32-S3 menjalankan model prediksi dan mengirim hasilnya ke komputer lokal melalui USB serial.
2. **Jembatan mengirim data ke cloud.** `tools/jembatan_serial_esp.py` membaca data serial, mengubahnya menjadi JSON sesuai kontrak v1.0, lalu menerbitkannya ke broker CloudAMQP melalui MQTT TLS.
3. **Ingestion memeriksa dan menyimpan data.** `platform/ingestion/layanan_ingestion.py` berlangganan topik `iot5/+/+/#`. Pesan yang sah disimpan ke Neon PostgreSQL, pesan yang tidak sesuai skema dicatat sebagai surat mati, dan pesan yang sama tidak disimpan dua kali.
4. **Dashboard menampilkan data.** `platform/dasbor/server_dasbor.py` mengambil data dari Neon dan menampilkannya sebagai panel D1–D6 pada browser lokal.
5. **Kredensial dibaca dari `.env`.** Alamat, nama pengguna, dan kata sandi layanan tidak ditulis di dalam kode program.

Pesan duplikat dapat muncul karena MQTT QoS 1 menjamin pesan sampai minimal satu kali. Duplikat dikenali dari pasangan `device_id` dan `msg_id` yang dibuat unik pada basis data.

ESP32-S3 pada rancangan ini terhubung ke cloud melalui komputer lokal. Jika kabel USB dilepas atau program jembatan dihentikan, pengiriman data baru ikut berhenti. Data yang sudah tersimpan di Neon tetap tersedia.

### Konfigurasi penting

| Variabel | Fungsi |
| :--- | :--- |
| `IOT5_MQTT_HOST` | Alamat broker MQTT cloud |
| `IOT5_MQTT_PORT` | Port broker, yaitu `8883` untuk MQTT TLS |
| `IOT5_MQTT_TLS` | Diisi `true` agar koneksi ke broker memakai TLS |
| `IOT5_MQTT_USER` | Nama pengguna broker |
| `IOT5_MQTT_PASS` | Kata sandi broker |
| `DATABASE_URL` | Alamat koneksi Neon PostgreSQL |
| `IOT5_DASBOR_HOST` | Alamat tempat dashboard dijalankan |
| `IOT5_DASBOR_PORT` | Port dashboard lokal |

## 3. Menjalankan Dashboard & Cloud

### Langkah 1: Siapkan konfigurasi

Salin contoh konfigurasi, lalu isi `IOT5_MQTT_*` dan `DATABASE_URL` dengan nilai yang sebenarnya.

```powershell
Copy-Item .env.contoh .env
```

Berkas `.env` hanya disimpan di komputer masing-masing dan tidak boleh di-commit.

### Langkah 2: Jalankan layanan ingestion

Buka terminal pertama. Ingestion dijalankan lebih dahulu agar sudah siap ketika data mulai dikirim.

```bash
python platform/ingestion/layanan_ingestion.py
```

### Langkah 3: Jalankan dashboard

Buka terminal kedua.

```bash
python platform/dasbor/server_dasbor.py
```

### Langkah 4: Hubungkan ESP32-S3 ke cloud

Sambungkan ESP32-S3 melalui USB, lalu buka terminal ketiga.

```bash
python tools/jembatan_serial_esp.py --port COM12
```

`COM12` adalah port pada komputer yang digunakan saat pengujian. Sesuaikan dengan nomor port yang terlihat di Device Manager.

### Langkah 5: Buka dashboard

Buka `http://127.0.0.1:8080` pada browser. Port dapat diubah melalui `IOT5_DASBOR_PORT`. Ketiga terminal harus tetap terbuka selama sistem digunakan.

### Tanda sistem berjalan

- Panel kiri bawah menampilkan **MQTT siap** dan **Neon PostgreSQL**.
- Perangkat `g06-b01` berstatus **Daring**.
- Waktu data terakhir terus maju dan jumlah **Pesan diterima** bertambah.
- Halaman Connections pada broker menampilkan dua klien, yaitu ingestion dan jembatan serial.

### Jika terjadi kendala

| Kendala | Yang perlu diperiksa |
| :--- | :--- |
| Dashboard tidak terbuka | Pastikan `server_dasbor.py` masih berjalan dan port pada browser sama dengan `IOT5_DASBOR_PORT`. |
| Dashboard terbuka, tetapi data tidak bertambah | Pastikan ingestion dan jembatan serial masih berjalan. |
| Jembatan gagal membuka port | Periksa kabel USB dan nomor COM, lalu tutup Serial Monitor atau program lain yang memakai port tersebut. |
| Gagal terhubung ke broker | Periksa `IOT5_MQTT_HOST`, port `8883`, TLS, nama pengguna, dan kata sandi pada `.env`. |
| Data tidak dapat dibaca dari Neon | Periksa `DATABASE_URL` dan koneksi internet. |

## 4. Daftar Versi Alat & Pustaka

| Alat / Pustaka | Versi atau Konfigurasi | Kegunaan |
| :--- | :--- | :--- |
| Python | `3.15.2` | Menjalankan ingestion, jembatan serial, dan dashboard |
| `jsonschema` | Pustaka Python | Memeriksa struktur pesan JSON |
| `paho-mqtt` | Pustaka Python | Menghubungkan program ke broker MQTT |
| `psycopg[binary]` | Pustaka Python | Menghubungkan program ke PostgreSQL |
| Neon PostgreSQL | `DATABASE_URL`, koneksi TLS | Menyimpan data secara permanen di cloud |
| CloudAMQP | MQTT TLS, port `8883` | Meneruskan pesan dari perangkat ke ingestion |
| Eclipse Mosquitto | `broker/mosquitto.conf`, `broker/acl.conf` | Broker lokal |
| ESP32-S3 | Keluaran inferensi melalui USB serial | Menjalankan model prediksi konsentrasi gas |
| Dashboard | Server HTTP Python lokal | Menyediakan API dan tampilan data cloud |

## 5. Peta Berkas Dashboard & Cloud

| Komponen / Keluaran | Berkas Utama | Keterangan |
| :--- | :--- | :--- |
| Tampilan dashboard D1–D6 | `platform/dasbor/server_dasbor.py` | Program utama dashboard |
| Desain dashboard baru | `platform/dasbor/iot5_dasbor_5c.figcraft`, `platform/dasbor/iot5_dasbor_5c.png` | Berkas rancangan dan gambar tampilan |
| API ringkasan dashboard | `platform/dasbor/server_dasbor.py`, `hasil/rekaman_dasbor_api.json` | Sumber angka pada dashboard dan contoh keluarannya |
| Jembatan ESP32-S3 ke cloud | `tools/jembatan_serial_esp.py` | Penghubung USB serial ke broker MQTT |
| Konfigurasi broker dan database | `.env.contoh`, `.gitignore` | Contoh konfigurasi dan daftar berkas yang tidak di-commit |
| Penerimaan dan validasi MQTT | `platform/ingestion/layanan_ingestion.py`, `platform/skema/muatan_v1.0.json` | Program penerima dan aturan struktur pesan |
| Skema Neon PostgreSQL | `platform/basisdata/skema.sql`, `platform/basisdata/migrasi/001_awal.sql` | Struktur tabel dan migrasi awal |
| Kueri data dashboard/cloud | `platform/dasbor/server_dasbor.py`, `platform/basisdata/skema.sql` | Pengambilan data untuk panel dashboard |
| Bukti verifikasi alur cloud | `hasil/verifikasi_5c.log`, `hasil/waktu_eksekusi_kueri.log` | Catatan pemeriksaan alur dan waktu kueri |
| Rekaman keluaran dashboard | `hasil/rekaman_dasbor_api.json` | Salinan data yang dihasilkan API |
| Pemeriksaan bebas kredensial | `hasil/pemindaian_kredensial_T-SEC-04.log` | Hasil pemindaian kata sandi, token, dan kunci |

## 6. Hasil Pengujian & Pengembangan Selanjutnya

Sistem diuji pada 24 Desember 2026 pukul 19.57 WIB dengan perangkat `g06-b01`. Seluruh alur dijalankan bersamaan, mulai dari ESP32-S3, broker CloudAMQP, Neon PostgreSQL, sampai dashboard.

### Hasil pengujian

| Bagian yang diuji | Hasil |
| :--- | :--- |
| Koneksi broker cloud | 2 klien aktif pada port `8883`, yaitu ingestion dan jembatan serial |
| Penerimaan pesan | 334 pesan diterima dan 0 pesan ditolak |
| Penanganan duplikat | 13 pesan duplikat dikenali dan dibuang |
| Kelengkapan telemetri | 49 dari 49 data hadir dalam rentang 4 menit, dengan selang 5 detik |
| Latensi inferensi | Rata-rata sekitar 506 µs pada 49 data tersebut |
| Alarm | 4 kejadian tercatat dengan nilai di atas ambang 300 ppm |

Hasil ini menunjukkan bahwa data dari perangkat dapat melewati broker cloud dan tampil pada dashboard secara berkala. Pengujian memakai mode `replay`, yaitu data rekaman yang diputar ulang di ESP32-S3, sehingga nilai gas yang tampil bukan pembacaan sensor secara langsung.

### Pengembangan selanjutnya

- **Koneksi Wi-Fi langsung**: ESP32-S3 mengirim data ke broker tanpa jembatan USB.
- **Sensor gas langsung**: masukan model berasal dari pembacaan sensor di lapangan.
- **Uji OTA menyeluruh**: firmware dikirim dari dashboard sampai perangkat berpindah slot, termasuk uji *rollback*.
- **Banyak perangkat**: `g06-b02` dan `g06-b03` ikut mengirim data secara bersamaan.
- **Notifikasi alarm**: peringatan dikirim ke pengguna saat konsentrasi gas melewati ambang.
