-- Kueri 3: Sebaran hasil inferensi P3/D3 (Tabel 12.1 Kelompok 3 & 6)
-- Wajib menyaring synthetic = 0 AND di_luar_rentang = 0 (Bagian 11.3 & V8).
SELECT
    device_id,
    ts_perangkat,
    ts_sync,
    ts_efektif,
    ts_terima,
    co_ppm,
    methane_ppm,
    ethylene_ppm,
    latensi_inferensi_us
FROM telemetri_inferensi
WHERE synthetic = 0
  AND di_luar_rentang = 0
  AND ts_efektif >= %(awal)s AND ts_efektif <= %(akhir)s
ORDER BY device_id ASC, ts_efektif ASC;
