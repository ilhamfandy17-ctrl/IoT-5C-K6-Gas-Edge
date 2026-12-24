#!/usr/bin/env python3
"""Layanan Penerimaan (Ingestion) Platform Kelas 5C.

Berlangganan `iot5/+/+/#` (mendukung CloudAMQP TLS port 8883 maupun broker lokal),
memvalidasi muatan terhadap `platform/skema/muatan_v1.0.json` (aturan V1-V8),
membuang duplikat QoS 1 melalui batasan keunikan basis data PostgreSQL (Neon),
mencatat penolakan utuh ke `surat_mati`, dan memperbarui status perangkat.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import ssl
import sys
from pathlib import Path
from typing import Any

import jsonschema

try:
    import psycopg  # type: ignore
except ImportError:
    psycopg = None

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SKEMA = ROOT_DIR / "platform" / "skema" / "muatan_v1.0.json"
DEFAULT_SQL = ROOT_DIR / "platform" / "basisdata" / "skema.sql"

RE_DEVICE_AMAN = re.compile(r"^[a-z0-9-]+$")
RE_KARAKTER_BERBAHAYA = re.compile(r"[\\{}$&#%^_~`|;<>]")


def _muat_dotenv(path_env: Path = ROOT_DIR / ".env") -> None:
    """Memuat variabel dari berkas .env tanpa menimpa env proses yang sudah aktif."""
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(path_env, override=False)
        return
    except ImportError:
        pass
    if not path_env.exists():
        return
    for baris in path_env.read_text(encoding="utf-8").splitlines():
        s = baris.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        kunci, nilai = s.split("=", 1)
        kunci = kunci.strip()
        nilai = nilai.strip().strip('"').strip("'")
        if kunci and kunci not in os.environ:
            os.environ[kunci] = nilai


def _parse_bool(nilai: str | None, default: bool = False) -> bool:
    if nilai is None or nilai.strip() == "":
        return default
    return nilai.strip().lower() in ("1", "true", "yes", "ya", "on")


def waktu_utc_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bersihkan_teks(teks: str | None, maks: int = 256) -> str:
    """Menetralkan karakter khusus shell/LaTeX dari teks perangkat (Bagian 11.5)."""
    if not teks:
        return ""
    bersih = RE_KARAKTER_BERBAHAYA.sub("", str(teks))
    return " ".join(bersih.split())[:maks]


def muat_skema(path_skema: Path = DEFAULT_SKEMA) -> dict[str, Any]:
    return json.loads(path_skema.read_text(encoding="utf-8"))


def _jalankan_skema(conn: Any, sql_text: str) -> None:
    """Menjalankan skema DDL per pernyataan agar aman di mode pooled maupun direct Neon."""
    baris_bersih = [b for b in sql_text.splitlines() if not b.lstrip().startswith("--")]
    for stmt in "\n".join(baris_bersih).split(";"):
        s = stmt.strip()
        if s:
            conn.execute(s)


def buka_db(
    dsn: str | None = None,
    path_sql: Path = DEFAULT_SQL,
    inisialisasi: bool = True,
) -> Any:
    """Membuka koneksi PostgreSQL (Neon) dan memastikan skema tabel/indeks tersedia."""
    if psycopg is None:
        raise RuntimeError("Pustaka psycopg belum terpasang (`pip install psycopg[binary]`).")
    target_dsn = (dsn or os.getenv("DATABASE_URL") or "").strip()
    if not target_dsn:
        raise RuntimeError("DATABASE_URL belum diatur. Isi DATABASE_URL pada berkas .env.")
    if "USER:PASSWORD@" in target_dsn or "ep-your-project" in target_dsn:
        raise RuntimeError(
            "DATABASE_URL di .env masih placeholder. Ganti dengan Connection String asli dari dashboard Neon Anda."
        )

    conn = psycopg.connect(
        target_dsn,
        connect_timeout=10,
        keepalives=1,
        keepalives_idle=30,
        keepalives_interval=10,
        keepalives_count=5,
    )
    if inisialisasi and path_sql.exists():
        _jalankan_skema(conn, path_sql.read_text(encoding="utf-8"))
        conn.commit()
    return conn


def _catat_surat_mati(
    conn: Any,
    ts_terima: str,
    topik: str,
    alasan: str,
    muatan_teks: str,
    device_id: str = "unknown",
    subtopik: str = "unknown",
) -> None:
    conn.execute(
        """
        INSERT INTO surat_mati (ts_terima, topik_asal, versi_diharapkan, alasan_penolakan, muatan_utuh)
        VALUES (%s, %s, '1.0', %s, %s)
        """,
        (ts_terima, topik, alasan, muatan_teks),
    )
    conn.execute(
        """
        INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil)
        VALUES (%s, %s, %s, 'ditolak')
        """,
        (ts_terima, device_id, subtopik),
    )
    conn.commit()


def _validasi_skema_topik(
    skema_induk: dict[str, Any], subtopik: str, data: dict[str, Any]
) -> str | None:
    """Mengembalikan None jika sah, atau kode alasan penolakan V2/V3/V4."""
    versi = data.get("schema_version")
    if versi is None:
        if subtopik == "ota/ack":
            versi = "1.0"
        else:
            return "medan_hilang:schema_version"
    if not isinstance(versi, str) or versi not in skema_induk["allowed_schema_versions"]:
        return "versi_tidak_dikenal"

    skema_topik = skema_induk["topics"].get(subtopik)
    if skema_topik is None:
        return "topik_tidak_dikenal"

    gabungan = {
        "$schema": skema_induk.get("$schema"),
        "$defs": skema_induk.get("$defs", {}),
        **skema_topik,
    }
    validator = jsonschema.Draft202012Validator(gabungan)
    galat = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
    if not galat:
        return None

    e = galat[0]
    if e.validator == "required":
        m = re.search(r"'([^']+)' is a required property", e.message)
        medan = m.group(1) if m else "tidak_diketahui"
        return f"medan_hilang:{medan}"
    return "tipe_salah"


def _cek_rentang_inferensi(skema: dict[str, Any], data: dict[str, Any]) -> int:
    rng = skema["ranges"]
    lat = data.get("latensi_inferensi_us", 0)
    if not (rng["latensi_inferensi_us"][0] <= lat <= rng["latensi_inferensi_us"][1]):
        return 1
    nilai = data.get("nilai") or {}
    for k in ("co_ppm", "methane_ppm", "ethylene_ppm"):
        if k in nilai and nilai[k] is not None:
            v = float(nilai[k])
            lo, hi = rng[k]
            if not (lo <= v <= hi):
                return 1
    return 0


def _cek_rentang_raw(skema: dict[str, Any], data: dict[str, Any]) -> int:
    rng = skema["ranges"]
    for r in data.get("resistansi_kohm", []):
        v = float(r)
        if not (rng["resistansi_kohm_min_excl"] < v <= rng["resistansi_kohm_max"]):
            return 1
    return 0


def proses_pesan(
    conn: Any,
    skema: dict[str, Any],
    topik: str,
    muatan_mentah: bytes,
    ts_terima: str | None = None,
) -> tuple[str, str]:
    """Memproses 1 pesan MQTT. Mengembalikan (status, detail): 'diterima'|'ditolak'|'duplikat'|'diabaikan'."""
    ts_now = ts_terima or waktu_utc_iso()
    bagian = topik.split("/")
    # Format wajib: iot5/{tenant}/{device_id}/{kategori}/{subtopik}
    if len(bagian) != 5 or bagian[0] != "iot5":
        teks = muatan_mentah.decode("utf-8", errors="replace")
        _catat_surat_mati(conn, ts_now, topik, "topik_tidak_sah", teks)
        return ("ditolak", "topik_tidak_sah")

    _, tenant, topic_device_id, kategori, sub = bagian
    subtopik = f"{kategori}/{sub}"

    # Abaikan topik arah 5C -> 5A agar tidak masuk surat mati jika ikut terlanggan
    if subtopik in ("ota/offer", "ota/chunk"):
        return ("diabaikan", subtopik)

    # V6: Batas ukuran maksimum 4096 byte
    maks_byte = int(skema.get("max_payload_bytes", 4096))
    if len(muatan_mentah) > maks_byte:
        teks = muatan_mentah[:512].decode("utf-8", errors="replace") + "...[TERPOTONG]"
        _catat_surat_mati(conn, ts_now, topik, "terlalu_besar", teks, topic_device_id, subtopik)
        return ("ditolak", "terlalu_besar")

    teks = muatan_mentah.decode("utf-8", errors="replace")

    # V1: JSON sah
    try:
        data = json.loads(teks)
    except json.JSONDecodeError:
        _catat_surat_mati(conn, ts_now, topik, "json_tidak_sah", teks, topic_device_id, subtopik)
        return ("ditolak", "json_tidak_sah")

    if not isinstance(data, dict):
        _catat_surat_mati(conn, ts_now, topik, "json_tidak_sah", teks, topic_device_id, subtopik)
        return ("ditolak", "json_tidak_sah")

    # V2, V3, V4: Validasi skema deklaratif
    alasan_skema = _validasi_skema_topik(skema, subtopik, data)
    if alasan_skema is not None:
        _catat_surat_mati(conn, ts_now, topik, alasan_skema, teks, topic_device_id, subtopik)
        return ("ditolak", alasan_skema)

    # V5: device_id muatan harus sama dengan topik (bila ada di skema, mis. selain ota/ack opsional)
    payload_dev = data.get("device_id")
    if payload_dev is not None and payload_dev != topic_device_id:
        _catat_surat_mati(conn, ts_now, topik, "id_tidak_cocok", teks, topic_device_id, subtopik)
        return ("ditolak", "id_tidak_cocok")

    if not RE_DEVICE_AMAN.match(topic_device_id):
        _catat_surat_mati(conn, ts_now, topik, "tipe_salah", teks, "invalid", subtopik)
        return ("ditolak", "tipe_salah")

    if subtopik == "ota/ack":
        conn.execute(
            "INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil) VALUES (%s, %s, %s, 'diterima')",
            (ts_now, topic_device_id, subtopik),
        )
        conn.commit()
        return ("diterima", "ota/ack")

    ts_sync = 1 if data["ts_sync"] else 0
    ts_efektif = data["ts"] if ts_sync == 1 else ts_now
    synthetic = 1 if data.get("synthetic") else 0
    mode = data.get("mode") or "replay"
    msg_id = data["msg_id"]
    fw_version = bersihkan_teks(data.get("fw_version") or data.get("fw_version_berjalan") or "", 64)

    # Bagian 11.5: Konversi eksplisit seluruh nilai numerik di sisi platform; bila gagal/NaN/Inf -> tolak ke surat mati
    try:
        if subtopik == "telemetry/inference":
            int(data["uptime_ms"])
            int(data["latensi_inferensi_us"])
            nilai_cek = data.get("nilai") or {}
            for k in ("co_ppm", "methane_ppm", "ethylene_ppm"):
                if nilai_cek.get(k) is not None:
                    v = float(nilai_cek[k])
                    if not (v == v and abs(v) != float("inf")):
                        raise ValueError("non-finite")
        elif subtopik == "telemetry/raw":
            int(data["uptime_ms"])
            for v in data["nilai_adc"]:
                int(v)
            for r in data["resistansi_kohm"]:
                vr = float(r)
                if not (vr == vr and abs(vr) != float("inf")):
                    raise ValueError("non-finite")
        elif subtopik == "telemetry/health":
            int(data["heap_bebas_byte"])
            int(data["rssi_dbm"])
            int(data["reconnect_count"])
            int(data["publish_gagal_count"])
        elif subtopik == "event/alarm":
            vp = float(data["nilai_pemicu"])
            va = float(data["ambang"])
            if not (vp == vp and va == va and abs(vp) != float("inf") and abs(va) != float("inf")):
                raise ValueError("non-finite")
    except (ValueError, TypeError):
        _catat_surat_mati(conn, ts_now, topik, "tipe_salah", teks, topic_device_id, subtopik)
        return ("ditolak", "tipe_salah")

    unique_exc = psycopg.errors.UniqueViolation if psycopg is not None else Exception

    try:
        if subtopik == "telemetry/inference":
            di_luar = _cek_rentang_inferensi(skema, data)
            nilai = data.get("nilai") or {}
            conn.execute(
                """
                INSERT INTO telemetri_inferensi (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_perangkat, ts_sync, ts_terima, ts_efektif, uptime_ms,
                    model_id, model_sha256, tugas, label, co_ppm, methane_ppm, ethylene_ppm,
                    latensi_inferensi_us, sumber_cuplikan, di_luar_rentang
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    data["ts"], ts_sync, ts_now, ts_efektif, int(data["uptime_ms"]),
                    bersihkan_teks(data["model_id"], 64), bersihkan_teks(data["model_sha256"], 128),
                    data["tugas"], bersihkan_teks(data.get("label"), 64) if data.get("label") else None,
                    nilai.get("co_ppm"), nilai.get("methane_ppm"), nilai.get("ethylene_ppm"),
                    int(data["latensi_inferensi_us"]),
                    bersihkan_teks(data.get("sumber_cuplikan"), 128) if data.get("sumber_cuplikan") else None,
                    di_luar,
                ),
            )
        elif subtopik == "telemetry/raw":
            di_luar = _cek_rentang_raw(skema, data)
            conn.execute(
                """
                INSERT INTO telemetri_raw (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_efektif, ts_terima, nilai_adc_json, resistansi_kohm_json, di_luar_rentang
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    ts_efektif, ts_now, json.dumps(data["nilai_adc"]), json.dumps(data["resistansi_kohm"]), di_luar,
                ),
            )
        elif subtopik == "telemetry/health":
            conn.execute(
                """
                INSERT INTO telemetri_health (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_efektif, ts_terima, heap_bebas_byte, rssi_dbm, reconnect_count,
                    publish_gagal_count, reset_reason, slot_aktif
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    ts_efektif, ts_now, int(data["heap_bebas_byte"]), int(data["rssi_dbm"]),
                    int(data["reconnect_count"]), int(data["publish_gagal_count"]),
                    bersihkan_teks(data["reset_reason"], 32), bersihkan_teks(data["slot_aktif"], 16),
                ),
            )
        elif subtopik == "event/alarm":
            conn.execute(
                """
                INSERT INTO kejadian_alarm (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_efektif, ts_terima, jenis, tingkat, nilai_pemicu, ambang, pesan_bersih
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    ts_efektif, ts_now, data["jenis"], data["tingkat"],
                    float(data["nilai_pemicu"]), float(data["ambang"]), bersihkan_teks(data["pesan"], 256),
                ),
            )
        elif subtopik == "state/online":
            conn.execute(
                """
                INSERT INTO status_online_riwayat (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    status, alasan, slot_aktif, ts_efektif, ts_terima
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    data["status"], data["alasan"], bersihkan_teks(data["slot_aktif"], 16), ts_efektif, ts_now,
                ),
            )
            conn.execute(
                """
                INSERT INTO perangkat (device_id, tenant, status_online, alasan_online, fw_version_telemetri, slot_aktif, terakhir_dilihat)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(device_id) DO UPDATE SET
                    status_online = EXCLUDED.status_online,
                    alasan_online = EXCLUDED.alasan_online,
                    fw_version_telemetri = EXCLUDED.fw_version_telemetri,
                    slot_aktif = EXCLUDED.slot_aktif,
                    terakhir_dilihat = EXCLUDED.terakhir_dilihat
                """,
                (topic_device_id, tenant, data["status"], data["alasan"], fw_version, bersihkan_teks(data["slot_aktif"], 16), ts_now),
            )
        elif subtopik == "ota/status":
            conn.execute(
                """
                INSERT INTO ota_status_riwayat (
                    tenant, device_id, msg_id, schema_version, synthetic, campaign_id,
                    state, state_sebelumnya, alasan, chunk_diterima, chunk_total,
                    fw_version_berjalan, fw_version_sasaran, slot_aktif, slot_sasaran,
                    ts_efektif, ts_terima
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], synthetic,
                    bersihkan_teks(data["campaign_id"], 64), data["state"],
                    bersihkan_teks(data.get("state_sebelumnya"), 32) if data.get("state_sebelumnya") else None,
                    bersihkan_teks(data.get("alasan"), 64) if data.get("alasan") else None,
                    data.get("chunk_diterima"), data.get("chunk_total"),
                    bersihkan_teks(data["fw_version_berjalan"], 64),
                    bersihkan_teks(data.get("fw_version_sasaran"), 64) if data.get("fw_version_sasaran") else None,
                    bersihkan_teks(data["slot_aktif"], 16),
                    bersihkan_teks(data.get("slot_sasaran"), 16) if data.get("slot_sasaran") else None,
                    ts_efektif, ts_now,
                ),
            )
            if data["state"] in ("CONFIRMED", "FAILED", "ROLLED_BACK"):
                conn.execute(
                    """
                    UPDATE ota_kampanye
                    SET status_akhir = %s, selesai_pada = %s, alasan_gagal = %s
                    WHERE campaign_id = %s
                    """,
                    (data["state"], ts_now, data.get("alasan"), data["campaign_id"]),
                )

        # Perbarui metadata perangkat dari telemetri nyata (D2: bukan dari catatan unggahan)
        if subtopik != "state/online":
            conn.execute(
                """
                INSERT INTO perangkat (device_id, tenant, status_online, alasan_online, fw_version_telemetri, slot_aktif, terakhir_dilihat)
                VALUES (%s, %s, 'online', 'telemetri', %s, %s, %s)
                ON CONFLICT(device_id) DO UPDATE SET
                    fw_version_telemetri = CASE WHEN EXCLUDED.fw_version_telemetri <> '' THEN EXCLUDED.fw_version_telemetri ELSE perangkat.fw_version_telemetri END,
                    slot_aktif = COALESCE(EXCLUDED.slot_aktif, perangkat.slot_aktif),
                    terakhir_dilihat = EXCLUDED.terakhir_dilihat
                """,
                (topic_device_id, tenant, fw_version, bersihkan_teks(data.get("slot_aktif"), 16) or None, ts_now),
            )

        conn.execute(
            "INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil) VALUES (%s, %s, %s, 'diterima')",
            (ts_now, topic_device_id, subtopik),
        )
        conn.commit()
        return ("diterima", subtopik)

    except unique_exc:
        # V7: Duplikat QoS 1 berdasarkan UNIQUE(device_id, msg_id) di tingkat basis data
        conn.rollback()
        conn.execute(
            "INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil) VALUES (%s, %s, %s, 'duplikat')",
            (ts_now, topic_device_id, subtopik),
        )
        conn.commit()
        return ("duplikat", msg_id)


def main() -> int:
    _muat_dotenv()

    parser = argparse.ArgumentParser(description="Layanan Ingestion Platform Kelas 5C (CloudAMQP -> Neon)")
    parser.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    parser.add_argument("--tls", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--dsn", "--db", dest="dsn", default=os.getenv("DATABASE_URL", ""))
    parser.add_argument("--skema", default=str(DEFAULT_SKEMA))
    args = parser.parse_args()

    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    if psycopg is None:
        print("Pustaka psycopg belum terpasang (`pip install psycopg[binary]`).", file=sys.stderr)
        return 1

    skema = muat_skema(Path(args.skema))
    try:
        conn = buka_db(args.dsn)
        print("[INGESTION] Skema basis data cloud Neon terverifikasi.", flush=True)
    except Exception as exc:
        print(f"[INGESTION] Gagal menghubungkan ke Neon PostgreSQL: {exc}", file=sys.stderr)
        return 1

    tls_aktif = args.tls if args.tls is not None else _parse_bool(os.getenv("IOT5_MQTT_TLS"), default=(args.port == 8883))

    def on_connect(client, userdata, flags, reason_code, properties=None):
        gagal = getattr(reason_code, "is_failure", reason_code != 0)
        if gagal:
            print(f"[INGESTION] Gagal autentikasi/koneksi ke {args.host}:{args.port} (reason={reason_code})", file=sys.stderr, flush=True)
            return
        mode_tls = "TLS" if tls_aktif else "non-TLS"
        print(f"[INGESTION] Terhubung ke {args.host}:{args.port} ({mode_tls}), langganan iot5/+/+/#", flush=True)
        client.subscribe("iot5/+/+/#", qos=1)

    def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
        print(f"[INGESTION] Terputus dari broker MQTT (reason={reason_code}), mencoba sambung ulang...", file=sys.stderr, flush=True)

    def on_message(client, userdata, msg):
        nonlocal conn
        for percobaan in range(2):
            try:
                if getattr(conn, "closed", False):
                    conn = buka_db(args.dsn, inisialisasi=False)
                status, detail = proses_pesan(conn, skema, msg.topic, msg.payload)
                if status != "diabaikan":
                    print(f"[INGESTION] {status.upper()} | {msg.topic} | {detail}", flush=True)
                return
            except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
                print(f"[INGESTION] Koneksi DB Neon terputus ({exc}), menyambung ulang...", file=sys.stderr, flush=True)
                try:
                    conn.close()
                except Exception:
                    pass
                if percobaan == 0:
                    try:
                        conn = buka_db(args.dsn, inisialisasi=False)
                    except Exception as err_reconn:
                        print(f"[INGESTION] Gagal sambung ulang Neon: {err_reconn}", file=sys.stderr, flush=True)
                        return
            except Exception as exc:
                print(f"[INGESTION] Gagal memproses pesan {msg.topic}: {exc}", file=sys.stderr, flush=True)
                try:
                    conn.rollback()
                except Exception:
                    pass
                return

    client_id = (os.getenv("IOT5_MQTT_CLIENT_ID") or "").strip() or f"iot5-5c-ingestion-{os.getpid()}"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)

    user = (os.getenv("IOT5_MQTT_USER") or "").strip()
    pw = os.getenv("IOT5_MQTT_PASS") or ""
    if user:
        client.username_pw_set(user, pw or None)

    if tls_aktif:
        ca_certs = (os.getenv("IOT5_MQTT_CA_CERTS") or "").strip() or None
        client.tls_set(
            ca_certs=ca_certs,
            cert_reqs=ssl.CERT_REQUIRED,
            tls_version=ssl.PROTOCOL_TLS_CLIENT,
        )

    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\n[INGESTION] Dihentikan.")
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
