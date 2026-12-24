# Bukti Verifikasi Silang Hitungan Manual `.dat` terhadap PDF / `stat.json` (`T-STA-02`)

- **Periode Uji**: `2026-12-12T00:00:00Z` s.d. `2026-12-12T23:59:59Z`
- **SHA-256 `stat.json`**: `e054cd781b451fe50cdb3099d15435f3623b0bc00a744ca6eb31f693c2a0ecd3`

| Besaran | Hitungan Manual Langsung atas `hasil/dat/*.dat` | Nilai di `stat.json` & `nilai.tex` (PDF) | Selisih | Status |
| :--- | ---: | ---: | ---: | :---: |
| Jumlah baris inferensi bersih (`n`) | `20` (`inferensi_P3.dat`) | `20` | `0` | **COCOK** |
| Median CO (`ppm`) | `23.4000` (`inferensi_P3.dat` kol. 3) | `23.4000` | `0.0000` | **COCOK** |
| Pesan Diterima | `38` (`penerimaan_laju.dat` kol. 2) | `38` | `0` | **COCOK** |
| Pesan Ditolak (Surat Mati) | `5` (`penerimaan_laju.dat` kol. 3) | `5` | `0` | **COCOK** |
| Duplikat QoS 1 Dibuang | `5` (`penerimaan_laju.dat` kol. 4) | `5` | `0` | **COCOK** |
