-- Skema Basis Data Platform Kelas 5C (PostgreSQL / Neon)
-- Rujukan: Panduan Bagian 11.3, 17.4, dan Matriks Pengujian T-DB-01 s.d. T-DB-03.

CREATE TABLE IF NOT EXISTS perangkat (
    device_id            TEXT PRIMARY KEY,
    tenant               TEXT NOT NULL,
    status_online        TEXT NOT NULL DEFAULT 'offline',
    alasan_online        TEXT NOT NULL DEFAULT 'unknown',
    fw_version_telemetri TEXT,
    slot_aktif           TEXT,
    terakhir_dilihat     TEXT NOT NULL
);

-- Tabel telemetri bervolume tinggi dipisahkan dari tabel kejadian (Bagian 11.3).
CREATE TABLE IF NOT EXISTS telemetri_inferensi (
    id                   BIGSERIAL PRIMARY KEY,
    tenant               TEXT NOT NULL,
    device_id            TEXT NOT NULL,
    msg_id               TEXT NOT NULL,
    schema_version       TEXT NOT NULL,
    mode                 TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic            INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    fw_version           TEXT NOT NULL,
    ts_perangkat         TEXT NOT NULL,
    ts_sync              INTEGER NOT NULL CHECK (ts_sync IN (0, 1)),
    ts_terima            TEXT NOT NULL,
    ts_efektif           TEXT NOT NULL,
    uptime_ms            BIGINT NOT NULL,
    model_id             TEXT NOT NULL,
    model_sha256         TEXT NOT NULL,
    tugas                TEXT NOT NULL,
    label                TEXT,
    co_ppm               DOUBLE PRECISION,
    methane_ppm          DOUBLE PRECISION,
    ethylene_ppm         DOUBLE PRECISION,
    latensi_inferensi_us BIGINT NOT NULL,
    sumber_cuplikan      TEXT,
    di_luar_rentang      INTEGER NOT NULL DEFAULT 0 CHECK (di_luar_rentang IN (0, 1)),
    UNIQUE (device_id, msg_id) -- T-DB-01: Batasan keunikan di tingkat basis data
);

CREATE TABLE IF NOT EXISTS telemetri_raw (
    id                   BIGSERIAL PRIMARY KEY,
    tenant               TEXT NOT NULL,
    device_id            TEXT NOT NULL,
    msg_id               TEXT NOT NULL,
    schema_version       TEXT NOT NULL,
    mode                 TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic            INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    fw_version           TEXT NOT NULL,
    ts_efektif           TEXT NOT NULL,
    ts_terima            TEXT NOT NULL,
    nilai_adc_json       TEXT NOT NULL,
    resistansi_kohm_json TEXT NOT NULL,
    di_luar_rentang      INTEGER NOT NULL DEFAULT 0 CHECK (di_luar_rentang IN (0, 1)),
    UNIQUE (device_id, msg_id)
);

CREATE TABLE IF NOT EXISTS telemetri_health (
    id                  BIGSERIAL PRIMARY KEY,
    tenant              TEXT NOT NULL,
    device_id           TEXT NOT NULL,
    msg_id              TEXT NOT NULL,
    schema_version      TEXT NOT NULL,
    mode                TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic           INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    fw_version          TEXT NOT NULL,
    ts_efektif          TEXT NOT NULL,
    ts_terima           TEXT NOT NULL,
    heap_bebas_byte     BIGINT NOT NULL,
    rssi_dbm            INTEGER NOT NULL,
    reconnect_count     INTEGER NOT NULL,
    publish_gagal_count INTEGER NOT NULL,
    reset_reason        TEXT NOT NULL,
    slot_aktif          TEXT NOT NULL,
    UNIQUE (device_id, msg_id)
);

-- Tabel kejadian (alarm, status daring, status OTA) terpisah dari telemetri bervolume tinggi.
CREATE TABLE IF NOT EXISTS kejadian_alarm (
    id             BIGSERIAL PRIMARY KEY,
    tenant         TEXT NOT NULL,
    device_id      TEXT NOT NULL,
    msg_id         TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    mode           TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic      INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    fw_version     TEXT NOT NULL,
    ts_efektif     TEXT NOT NULL,
    ts_terima      TEXT NOT NULL,
    jenis          TEXT NOT NULL,
    tingkat        TEXT NOT NULL,
    nilai_pemicu   DOUBLE PRECISION NOT NULL,
    ambang         DOUBLE PRECISION NOT NULL,
    pesan_bersih   TEXT NOT NULL,
    UNIQUE (device_id, msg_id)
);

CREATE TABLE IF NOT EXISTS status_online_riwayat (
    id             BIGSERIAL PRIMARY KEY,
    tenant         TEXT NOT NULL,
    device_id      TEXT NOT NULL,
    msg_id         TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    mode           TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic      INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    fw_version     TEXT NOT NULL,
    status         TEXT NOT NULL,
    alasan         TEXT NOT NULL,
    slot_aktif     TEXT NOT NULL,
    ts_efektif     TEXT NOT NULL,
    ts_terima      TEXT NOT NULL,
    UNIQUE (device_id, msg_id)
);

-- Registri & kampanye OTA (Bagian 10.3 & T-OTS-01..03)
CREATE TABLE IF NOT EXISTS ota_registri (
    id              BIGSERIAL PRIMARY KEY,
    fw_version      TEXT NOT NULL,
    fw_version_code INTEGER NOT NULL UNIQUE,
    fw_sha256       TEXT NOT NULL,
    fw_size_byte    BIGINT NOT NULL,
    chunk_size_byte INTEGER NOT NULL,
    chunk_count     INTEGER NOT NULL,
    path_biner      TEXT NOT NULL,
    catatan         TEXT,
    dibuat_pada     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ota_kampanye (
    campaign_id     TEXT PRIMARY KEY,
    device_id       TEXT NOT NULL,
    fw_version      TEXT NOT NULL,
    fw_version_code INTEGER NOT NULL,
    status_akhir    TEXT NOT NULL DEFAULT 'OFFERED',
    mulai_pada      TEXT NOT NULL,
    selesai_pada    TEXT,
    alasan_gagal    TEXT
);

CREATE TABLE IF NOT EXISTS ota_status_riwayat (
    id                  BIGSERIAL PRIMARY KEY,
    tenant              TEXT NOT NULL,
    device_id           TEXT NOT NULL,
    msg_id              TEXT NOT NULL,
    schema_version      TEXT NOT NULL,
    synthetic           INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    campaign_id         TEXT NOT NULL,
    state               TEXT NOT NULL,
    state_sebelumnya    TEXT,
    alasan              TEXT,
    chunk_diterima      INTEGER,
    chunk_total         INTEGER,
    fw_version_berjalan TEXT NOT NULL,
    fw_version_sasaran  TEXT,
    slot_aktif          TEXT NOT NULL,
    slot_sasaran        TEXT,
    ts_efektif          TEXT NOT NULL,
    ts_terima           TEXT NOT NULL,
    UNIQUE (device_id, msg_id)
);

-- Tabel surat mati (Dead-letter): menyimpan muatan utuh + alasan penolakan (V1..V6)
CREATE TABLE IF NOT EXISTS surat_mati (
    id               BIGSERIAL PRIMARY KEY,
    ts_terima        TEXT NOT NULL,
    topik_asal       TEXT NOT NULL,
    versi_diharapkan TEXT NOT NULL DEFAULT '1.0',
    alasan_penolakan TEXT NOT NULL,
    muatan_utuh      TEXT NOT NULL
);

-- Penghitung kesehatan penerimaan per pesan/sesi
CREATE TABLE IF NOT EXISTS penghitung_penerimaan (
    id         BIGSERIAL PRIMARY KEY,
    ts_catatan TEXT NOT NULL,
    device_id  TEXT NOT NULL,
    subtopik   TEXT NOT NULL,
    hasil      TEXT NOT NULL CHECK (hasil IN ('diterima', 'ditolak', 'duplikat'))
);

-- Indeks wajib (Bagian 11.3 & T-DB-03):
-- 1. Mempercepat kueri deret waktu per perangkat pada dasbor dan agregasi laporan
CREATE INDEX IF NOT EXISTS idx_inf_device_ts
    ON telemetri_inferensi (device_id, ts_efektif);

-- 2. Mempercepat penyaringan data sintetis dan nilai di luar rentang pada laporan akhir
CREATE INDEX IF NOT EXISTS idx_inf_filter_laporan
    ON telemetri_inferensi (synthetic, di_luar_rentang, ts_efektif);

CREATE INDEX IF NOT EXISTS idx_alarm_device_ts
    ON kejadian_alarm (device_id, ts_efektif);

CREATE INDEX IF NOT EXISTS idx_online_device_ts
    ON status_online_riwayat (device_id, ts_efektif);

CREATE INDEX IF NOT EXISTS idx_ota_status_campaign
    ON ota_status_riwayat (campaign_id, device_id, ts_terima);

CREATE INDEX IF NOT EXISTS idx_penghitung_ts
    ON penghitung_penerimaan (ts_catatan, hasil);
