-- Kueri 4: Riwayat kampanye OTA (Tabel 12.1 Kelompok 5)
SELECT
    k.campaign_id,
    k.device_id,
    k.fw_version,
    k.status_akhir,
    k.mulai_pada,
    k.selesai_pada,
    k.alasan_gagal
FROM ota_kampanye k
WHERE k.mulai_pada >= %(awal)s AND k.mulai_pada <= %(akhir)s
ORDER BY k.mulai_pada ASC;
