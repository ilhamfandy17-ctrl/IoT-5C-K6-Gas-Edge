-- Kueri 2: Ketersediaan perangkat (Tabel 12.1 Kelompok 2)
-- Menyaring data sintetis agar statistik resmi bersih (Bagian 11.3 & T-DB-02).
SELECT
    device_id,
    status,
    alasan,
    ts_efektif
FROM status_online_riwayat
WHERE synthetic = 0
  AND ts_efektif >= %(awal)s AND ts_efektif <= %(akhir)s
ORDER BY device_id ASC, ts_efektif ASC;
