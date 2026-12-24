# Kontrak Manifes dan Protokol OTA v1.0 (`kontrak_ota_v1.0.md`)

> **Status Dokumen**: Draf v1.0 dari Kelompok 6 Kelas 5A (ESP32-S3-N16R8 Jalur B, `firmware/partisi.csv`) berdasarkan **Lampiran B** `Panduan_Penugasan_IoT_5A_5C.pdf` — siap diperiksa silang dan dibekukan bersama pasangan Kelas 5C pada **Milestone M2**.

---

## 1. Prinsip Rancangan Wajib (Bagian 10.1)

1. **O1 — Dua slot A/B**: Firmware baru ditulis hanya ke slot pasif (`ota_0` vs `ota_1`, masing-masing `0x400000` / 4 MiB pada `firmware/partisi.csv`). Slot aktif tidak pernah ditimpa.
2. **O2 — Verifikasi sebelum boot**: Hash SHA-256 seluruh biner dibaca ulang dari partisi pasif dan dicocokkan dengan `fw_sha256` sebelum slot pasif ditandai *bootable*.
3. **O3 — Uji mandiri pasca-boot**: Pada boot pertama slot baru (`PendingVerify`), firmware wajib lulus 3 pemeriksaan sebelum `CONFIRMED`; jika gagal atau melewati `timeout_self_test_s`, firmware kembali (*rollback*) ke slot lama.
4. **O4 — Anti-downgrade**: `fw_version_code` wajib lebih besar dari versi berjalan (`FW_VERSION_CODE_BERJALAN`), kecuali `allow_downgrade: true` atau melalui jalur *rollback*.
5. **O5 — Audit transisi penuh**: Setiap transisi keadaan dilaporkan pada topik `ota/status`.

---

## 2. Manifes OTA (`ota/offer`, Listing B.1 & Tabel B.1)

Diterbitkan oleh server OTA (5C) ke `iot5/{tenant}/{device_id}/ota/offer` (QoS 1):

```json
{
  "schema_version": "1.0",
  "campaign_id": "ota-2026-01",
  "device_id": "g06-b01",
  "ts": "2027-01-15T08:30:00Z",

  "fw_version": "0.2.0",
  "fw_version_code": 2,
  "fw_sha256": "<64-hex-sha256-biner>",
  "fw_size_byte": 1048576,

  "chunk_size_byte": 2048,
  "chunk_count": 512,
  "chunk_encoding": "base64",

  "min_fw_version_code": 1,
  "allow_downgrade": false,

  "timeout_unduh_s": 300,
  "timeout_self_test_s": 60,

  "catatan": "Contoh ilustratif nilai parameter baku M2."
}
```

### Parameter Baku yang Diusulkan untuk M2:
- `chunk_size_byte`: **`2048` byte** biner mentah per potongan ($\approx 2732$ karakter base64, sehingga total muatan JSON `< 4096` byte sesuai batas V6 kontrak MQTT).
- `timeout_unduh_s`: **`300` detik** (5 menit sejak masuk `DOWNLOADING`).
- `timeout_self_test_s`: **`60` detik** (1 menit sejak masuk `SELF_TEST`).
- Ukuran slot maksimum (`ota_0` / `ota_1` di `firmware/partisi.csv`): **`4.194.304` byte (`4 MiB`)**.

### Pemeriksaan Wajib di Perangkat:
- `schema_version == "1.0"`, `device_id` cocok, `chunk_encoding == "base64"`, `fw_size_byte > 0`, `chunk_size_byte > 0`, `chunk_count > 0` $\rightarrow$ gagal: `FAILED` (`manifes_tidak_sah`).
- `fw_version_code > berjalan` (kecuali `allow_downgrade: true`) dan `berjalan >= min_fw_version_code` $\rightarrow$ gagal: `FAILED` (`versi_turun`).
- `fw_size_byte <= ukuran_slot_pasif` diperiksa **sebelum** menghapus slot pasif $\rightarrow$ gagal: `FAILED` (`ukuran_melebihi_slot`).

---

## 3. Muatan Potongan & Penulisan Idempoten (`ota/chunk`, Lampiran B.2)

```json
{
  "schema_version": "1.0",
  "campaign_id": "ota-2026-01",
  "device_id": "g06-b01",
  "seq": 0,
  "total": 512,
  "data": "<potongan-biner-base64>",
  "chunk_sha256": "<64-hex-sha256-potongan-biner-mentah>"
}
```

- **Aturan Idempotensi (`T-OTA-07`)**: Perangkat menulis biner hasil dekode base64 ke offset flash `seq * chunk_size_byte` memakai `esp_ota_write_with_offset`, bukan *append* berurutan, dan melacak `seq` unik yang telah diterima agar potongan duplikat atau datang acak tidak merusak citra biner maupun menggeser hitungan `chunk_diterima`.

---

## 4. Muatan Status & Konfirmasi (`ota/status` & `ota/ack`, Lampiran B.3)

- **Frekuensi `ota/ack`**: Dikirim **1 pesan per potongan** (`kumpulan = 1`) dengan medan `campaign_id`, `seq`, `diterima` (`bool`), dan `chunk_hash_cocok` (`bool`).
- **Daftar 10 Keadaan & Alasan yang Diizinkan (Tabel B.2)**:

| `state` | Kapan Diterbitkan | Nilai `alasan` yang Diizinkan |
| :--- | :--- | :--- |
| `IDLE` | Saat boot normal & setelah kampanye selesai/batal | `null`, `"kampanye_selesai"`, `"kampanye_dibatalkan"` |
| `OFFERED` | Manifes diterima dan sedang diperiksa | `null` |
| `DOWNLOADING` | Pemeriksaan manifes lulus, slot pasif siap | `null` |
| `VERIFYING` | Seluruh `chunk_count` potongan diterima | `null` |
| `READY_TO_BOOT` | SHA-256 biner cocok, slot pasif ditandai bootable | `null` |
| `REBOOTING` | Tepat sebelum `restart()` | `null` |
| `SELF_TEST` | Boot pertama dari slot baru (`PendingVerify`) | `null` |
| `CONFIRMED` | Uji mandiri 3 langkah lulus | `null`, `"rollback_selesai"` |
| `FAILED` | Gagal sebelum boot (slot aktif utuh) | `"manifes_tidak_sah"`, `"versi_turun"`, `"ukuran_melebihi_slot"`, `"unduh_tidak_lengkap"`, `"hash_tidak_cocok"`, `"tulis_flash_gagal"` |
| `ROLLED_BACK` | Gagal setelah boot / watchdog | `"self_test_gagal"`, `"self_test_timeout"`, `"boot_gagal_watchdog"` |

---

## 5. Uji Mandiri Pasca-Boot & Tata Letak Slot (Lampiran B.4–B.5)

Sebelum memanggil `esp_ota_mark_app_valid_cancel_rollback()` dan menerbitkan `CONFIRMED`, firmware baru wajib lulus ketiga cek berikut:
1. **Perangkat keras terbaca**: minimal 1 pembacaan ADC berada dalam rentang wajar.
2. **Inferensi benar**: 1 vektor acuan tertanam menghasilkan selisih $\le$ ambang terhadap keluaran acuan tertanam.
3. **Jaringan terbentuk**: koneksi Wi-Fi + MQTT berhasil dan 1 pesan awal (`state/online`) berhasil diterbitkan.

Tata letak partisi mengacu pada [partisi.csv](file:///Users/moreno/Document/Project%20Coding/IoT%20Baru/2_Workspace_5A/firmware/partisi.csv): `nvs` (`0x6000`), `otadata` (`0x2000`), `phy_init` (`0x1000`), `ota_0` (`4 MiB`), `ota_1` (`4 MiB`), dan `data_uci` (`7 MiB`).

---

## 6. Skenario Uji Wajib (`T-OTA-01` s.d. `T-OTA-07`) & Pengesahan M2

Seluruh 7 skenario pada Tabel 10.1 (`T-OTA-01` normal, `T-OTA-02` hash salah, `T-OTA-03` timeout unduh, `T-OTA-04` gagal self-test, `T-OTA-05` gagal boot dengan tag `-failtest` + watchdog, `T-OTA-06` anti-downgrade, `T-OTA-07` potongan duplikat/tidak berurutan) wajib dibuktikan dengan log `hasil/ota_status_T-OTA-0*.log`.

| Versi | Tanggal | Disetujui Oleh (5A / 5C) | Perubahan |
| :--- | :--- | :--- | :--- |
| `1.0-draft` | `2026-12-10` | `Kelompok 6 (5A)` / `[MENUNGGU 5C]` | Draf awal untuk disepakati pada Milestone M2 |
| `1.0` | `[ISI TANGGAL M2]` | `[NAMA PERWAKILAN 5A]` / `[NAMA PERWAKILAN 5C]` | Versi beku resmi Milestone M2 |
