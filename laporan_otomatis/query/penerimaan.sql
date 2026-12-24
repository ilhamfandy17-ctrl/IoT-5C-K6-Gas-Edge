-- Kueri 1: Kesehatan penerimaan per jam (Tabel 12.1 Kelompok 1)
SELECT
    substr(ts_catatan, 1, 13) || ':00:00Z' AS jam_utc,
    SUM(CASE WHEN hasil = 'diterima' THEN 1 ELSE 0 END) AS diterima,
    SUM(CASE WHEN hasil = 'ditolak' THEN 1 ELSE 0 END) AS ditolak,
    SUM(CASE WHEN hasil = 'duplikat' THEN 1 ELSE 0 END) AS duplikat
FROM penghitung_penerimaan
WHERE ts_catatan >= %(awal)s AND ts_catatan <= %(akhir)s
GROUP BY substr(ts_catatan, 1, 13) || ':00:00Z'
ORDER BY jam_utc ASC;
