# Kontrak Topik dan Muatan MQTT v1.0 (`kontrak_mqtt_v1.0.md`)

> **Status Dokumen**: Draf v1.0 dari Kelompok 6 Kelas 5A (Tugas **P3 / D3**) berdasarkan **Lampiran A** `Panduan_Penugasan_IoT_5A_5C.pdf` — siap diperiksa silang dan dibekukan bersama pasangan Kelas 5C pada **Milestone M2**.  
> **Aturan Perubahan**: Setelah dibekukan pada M2, perubahan pada nama topik, nama medan, satuan, atau tipe data wajib melalui usulan perubahan tertulis yang disetujui perwakilan Kelas 5A dan Kelas 5C serta dicatat pada Bagian 6.

---

## 1. Identitas Sistem & Pola Topik (Tabel A.1)

```text
iot5/{tenant}/{device_id}/{kategori}/{subtopik}
```

| Komponen | Nilai / Aturan | Keterangan |
| :--- | :--- | :--- |
| `iot5` | Tetap | Awalan tetap seluruh mata kuliah |
| `{tenant}` | `g06` *(usulan Kelompok 6; konfirmasi M2)* | Huruf kecil, angka, tanda hubung |
| `{device_id}` | `g06-b01` *(unik per papan, tidak dipakai ulang)* | Panjang tetap, diulang di setiap muatan JSON |
| `{kategori}` | `telemetry`, `event`, `ota`, `state` | Tidak boleh ada kategori lain |
| `{subtopik}` | Lihat Tabel Bagian 2 | Tetap per kategori |

---

## 2. Daftar Topik Lengkap, QoS, Retained, dan Laju Maksimum (Tabel A.2)

| Subtopik | Penerbit | QoS | Retained | Laju Maksimum Disepakati | Catatan Operasional |
| :--- | :---: | :---: | :---: | :--- | :--- |
| `telemetry/inference` | 5A | 1 | Tidak | `1 pesan/detik` | Wajib deduplikasi di 5C via `(device_id, msg_id)` |
| `telemetry/raw` | 5A | 0 | Tidak | `10 pesan/detik` | Laju dibatasi di firmware; tidak dipakai untuk statistik resmi |
| `telemetry/health` | 5A | 1 | Tidak | `1 pesan/menit` | Memantau heap, RSSI, penghitung reconnect/gagal, slot aktif |
| `event/alarm` | 5A | 1 | Tidak | Dipicu kejadian, jeda min `10 detik` per `jenis` | Wajib deduplikasi di 5C via `(device_id, msg_id)` |
| `ota/status` | 5A | 1 | Tidak | Dipicu transisi keadaan OTA | Memakai 10 nama `state` baku Lampiran B |
| `ota/ack` | 5A | 1 | Tidak | Satu per potongan (`kumpulan = 1`) | Konfirmasi penerimaan & hash tiap potongan |
| `ota/offer` | 5C | 1 | Tidak | Dipicu kampanye OTA | Perangkat **tidak** memiliki hak terbit ke topik ini |
| `ota/chunk` | 5C | 1 | Tidak | `20 pesan/detik` | Perangkat **tidak** memiliki hak terbit ke topik ini |
| `state/online` | 5A | 1 | **Ya** | Saat sambung (`boot`), putus (`shutdown`), & LWT (`will`) | Membedakan 3 keadaan perangkat |

---

## 3. Medan Muatan Bersama (JSON UTF-8, Tabel A.3)

Setiap muatan pada topik di atas **wajib** berupa JSON UTF-8 dengan 9 medan bersama berikut:

| Medan | Tipe | Keterangan |
| :--- | :--- | :--- |
| `schema_version` | `string` | Tetap `"1.0"` |
| `device_id` | `string` | Wajib sama persis dengan `{device_id}` di topik |
| `msg_id` | `string` | Unik per perangkat (format: `{device_id}-{seq:09d}` atau `{device_id}-{tag}-{seq:09d}`) |
| `ts` | `string` | Waktu UTC ISO 8601 zona eksplisit, mis. `"2027-01-15T08:30:00Z"` |
| `ts_sync` | `boolean` | `false` bila SNTP belum sinkron (`ts` diisi `"1970-01-01T00:00:00Z"`, platform pakai waktu terima + `uptime_ms`) |
| `uptime_ms` | `integer` | Lama perangkat menyala dalam milidetik |
| `fw_version` | `string` | Versi *firmware* yang sedang berjalan (SemVer, mis. `"0.1.0"`) |
| `mode` | `string` | `"replay"` atau `"live"` |
| `synthetic` | `boolean` | `true` **hanya** untuk skrip penerbit tiruan (`tools/penerbit_tiruan.py`) dan uji beban; `false` untuk papan/replay nyata |

> **Aturan Keamanan Muatan**: Dilarang keras menyertakan kata sandi, token, kunci privat, maupun kredensial pada muatan maupun topik MQTT.

---

## 4. Skema Muatan Per Topik (Khusus Tugas P3 / D3 — Regresi)

### 4.1 `telemetry/inference` (Regresi P3/D3, Listing A.1)
Untuk tugas regresi P3/D3, `label`, `label_idx`, dan `skor` bernilai `null`, sedangkan `nilai` memuat objek konsentrasi (satuan `ppm`):

```json
{
  "schema_version": "1.0",
  "device_id": "g06-b01",
  "msg_id": "g06-b01-000000001",
  "ts": "2027-01-15T08:30:00Z",
  "ts_sync": true,
  "uptime_ms": 12500,
  "fw_version": "0.1.0",
  "mode": "replay",
  "synthetic": true,
  "model_id": "P3-D3-v1",
  "model_sha256": "<sha256-berkas-bobot>",
  "tugas": "regresi",
  "label": null,
  "label_idx": null,
  "skor": null,
  "nilai": {
    "co_ppm": 0.0,
    "methane_ppm": 0.0,
    "ethylene_ppm": 0.0
  },
  "nilai_satuan": "ppm",
  "latensi_inferensi_us": 0,
  "sumber_cuplikan": "D3:ethylene_CO:baris00000"
}
```
*(Catatan: angka contoh di atas bersifat **sintetis/ilustratif** untuk memperagakan format kontrak; pada mode `live`, `sumber_cuplikan` bernilai `null`.)*

### 4.2 `telemetry/raw` (Listing A.2)
```json
{
  "schema_version": "1.0",
  "device_id": "g06-b01",
  "msg_id": "g06-b01-000000002",
  "ts": "2027-01-15T08:30:00Z",
  "ts_sync": true,
  "uptime_ms": 12600,
  "fw_version": "0.1.0",
  "mode": "live",
  "synthetic": true,
  "kanal": ["s00", "s01", "s02", "s03"],
  "nilai_adc": [1024, 1024, 1024, 1024],
  "nilai_satuan": "LSB",
  "resistansi_kohm": [39.0625, 39.0625, 39.0625, 39.0625],
  "suhu_c": null,
  "kelembapan_rh": null,
  "catatan": "Daftar kanal wajib tetap selama satu sesi."
}
```

### 4.3 `telemetry/health` (Lampiran A.3.3)
Medan tambahan wajib:
- `heap_bebas_byte` (`integer`)
- `rssi_dbm` (`integer`)
- `reconnect_count` (`integer`)
- `publish_gagal_count` (`integer`)
- `reset_reason` (`string`: `"power_on"`, `"software_reset"`, `"panic"`, `"interrupt_wdt"`, `"task_wdt"`, `"rtc_wdt"`, `"brownout"`, `"other"`)
- `slot_aktif` (`string`, mis. `"ota_0"` atau `"ota_1"`)

### 4.4 `event/alarm` (Lampiran A.3.4)
Medan tambahan wajib:
- `jenis` (`string`, nilai yang diizinkan: `"konsentrasi_tinggi"`, `"sensor_di_luar_rentang"`, `"kesehatan_perangkat"`, `"ota_gagal"`)
- `tingkat` (`string`, salah satu dari: `"info"`, `"peringatan"`, `"kritis"`)
- `nilai_pemicu` (`number`)
- `ambang` (`number`)
- `pesan` (`string`, teks pendek; wajib dibersihkan platform dari karakter khusus $\LaTeX$/shell sebelum ditampilkan/dicetak)

### 4.5 `state/online` (Listing A.3, Retained + Will)
- Saat sambung berhasil: `"status": "online"`, `"alasan": "boot"`, `"slot_aktif": "<slot>"` (`retain: true`).
- Saat berhenti terkendali: `"status": "offline"`, `"alasan": "shutdown"`, `"slot_aktif": "<slot>"` (`retain: true`).
- Pesan Wasiat (LWT) terdaftar di broker: `"status": "offline"`, `"alasan": "will"`, `"slot_aktif": "<slot>"` (`retain: true`).

---

## 5. Aturan Validasi di Sisi Platform & Batas Rentang (Lampiran A.4)

1. **V1–V5**: Penolakan ke tabel surat mati (`json_tidak_sah`, `versi_tidak_dikenal`, `medan_hilang`, `tipe_salah`, `id_tidak_cocok`).
2. **V6 — Ukuran Muatan Maksimum**: **`4096` byte** (`terlalu_besar`). *(Konsisten dengan `chunk_size_byte = 2048` pada kontrak OTA sehingga JSON `ota/chunk` tetap $\le 3200$ byte.)*
3. **V7 — Deduplikasi QoS 1**: `msg_id` yang sudah ada untuk `device_id` yang sama dibuang sebagai duplikat (penghitung duplikat), bukan penolakan.
4. **V8 — Rentang Numerik wajar (`di_luar_rentang`)**:
   - `co_ppm`: `[0.0, 1000.0]`
   - `methane_ppm`: `[0.0, 1000.0]`
   - `ethylene_ppm`: `[0.0, 100.0]`
   - `resistansi_kohm`: `(0.0, 100000.0]`
   - `latensi_inferensi_us`: `[0, 10000000]`

---

## 6. Riwayat Versi & Pengesahan M2 (Lampiran A.5)

| Versi | Tanggal | Disetujui Oleh (5A / 5C) | Perubahan |
| :--- | :--- | :--- | :--- |
| `1.0-draft` | `2026-12-10` | `Kelompok 6 (5A)` / `[MENUNGGU 5C]` | Draf awal untuk tugas P3/D3 siap pemeriksaan silang M2 |
| `1.0` | `[ISI TANGGAL M2]` | `[NAMA PERWAKILAN 5A]` / `[NAMA PERWAKILAN 5C]` | Versi beku resmi Milestone M2 |
