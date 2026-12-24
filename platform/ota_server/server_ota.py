#!/usr/bin/env python3
"""Server OTA & Registri Firmware Platform Kelas 5C (Bagian 10.3 & Lampiran B).

Menyediakan:
1. Pendaftaran biner firmware ke `ota_registri` (Neon PostgreSQL) & ekspor `hasil/registri_firmware.csv`.
2. Pembangkitan manifes `ota/offer` & pemotongan biner `ota/chunk` (base64, laju terkendali, TLS CloudAMQP).
3. Deteksi perangkat mandek pada `DOWNLOADING` / `SELF_TEST`.
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import hashlib
import json
import math
import os
import ssl
import sys
import threading
import time
from pathlib import Path
from typing import Any

try:
    import psycopg  # type: ignore
except ImportError:
    psycopg = None

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SQL = ROOT_DIR / "platform" / "basisdata" / "skema.sql"
DEFAULT_REGISTRI_CSV = ROOT_DIR / "hasil" / "registri_firmware.csv"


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


def _jalankan_skema(conn: Any, sql_text: str) -> None:
    baris_bersih = [b for b in sql_text.splitlines() if not b.lstrip().startswith("--")]
    for stmt in "\n".join(baris_bersih).split(";"):
        s = stmt.strip()
        if s:
            conn.execute(s)


def buka_db(dsn: str | None = None) -> Any:
    if psycopg is None:
        raise RuntimeError("Pustaka psycopg belum terpasang (`pip install psycopg[binary]`).")
    target_dsn = (dsn or os.getenv("DATABASE_URL") or "").strip()
    if not target_dsn:
        raise RuntimeError("DATABASE_URL belum diatur. Isi DATABASE_URL pada berkas .env.")
    if "USER:PASSWORD@" in target_dsn or "ep-your-project" in target_dsn:
        raise RuntimeError(
            "DATABASE_URL di .env masih placeholder. Ganti dengan Connection String asli dari dashboard Neon Anda."
        )
    conn = psycopg.connect(target_dsn, connect_timeout=10)
    if DEFAULT_SQL.exists():
        _jalankan_skema(conn, DEFAULT_SQL.read_text(encoding="utf-8"))
        conn.commit()
    return conn


def hitung_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def daftar_firmware(
    conn: Any,
    path_biner: Path,
    fw_version: str,
    fw_version_code: int,
    chunk_size_byte: int = 2048,
    catatan: str = "",
    path_csv: Path = DEFAULT_REGISTRI_CSV,
) -> dict[str, Any]:
    data = path_biner.read_bytes()
    fw_sha256 = hitung_sha256_bytes(data)
    fw_size = len(data)
    chunk_count = math.ceil(fw_size / chunk_size_byte)
    ts = waktu_utc_iso()

    conn.execute(
        """
        INSERT INTO ota_registri (
            fw_version, fw_version_code, fw_sha256, fw_size_byte,
            chunk_size_byte, chunk_count, path_biner, catatan, dibuat_pada
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT(fw_version_code) DO UPDATE SET
            fw_version = EXCLUDED.fw_version,
            fw_sha256 = EXCLUDED.fw_sha256,
            fw_size_byte = EXCLUDED.fw_size_byte,
            chunk_size_byte = EXCLUDED.chunk_size_byte,
            chunk_count = EXCLUDED.chunk_count,
            path_biner = EXCLUDED.path_biner,
            catatan = EXCLUDED.catatan,
            dibuat_pada = EXCLUDED.dibuat_pada
        """,
        (fw_version, fw_version_code, fw_sha256, fw_size, chunk_size_byte, chunk_count, str(path_biner), catatan, ts),
    )
    conn.commit()
    ekspor_registri_csv(conn, path_csv)
    return {
        "fw_version": fw_version,
        "fw_version_code": fw_version_code,
        "fw_sha256": fw_sha256,
        "fw_size_byte": fw_size,
        "chunk_size_byte": chunk_size_byte,
        "chunk_count": chunk_count,
    }


def ekspor_registri_csv(conn: Any, path_csv: Path = DEFAULT_REGISTRI_CSV) -> None:
    path_csv.parent.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(
        """
        SELECT r.fw_version, r.fw_version_code, r.fw_sha256, r.fw_size_byte,
               r.chunk_size_byte, r.chunk_count, r.dibuat_pada,
               COALESCE(k.campaign_id, '-') AS campaign_id,
               COALESCE(k.device_id, '-') AS device_id,
               COALESCE(k.status_akhir, 'TERDAFTAR') AS status_akhir,
               COALESCE(k.alasan_gagal, '') AS alasan_gagal
        FROM ota_registri r
        LEFT JOIN ota_kampanye k ON k.fw_version_code = r.fw_version_code
        ORDER BY r.fw_version_code ASC, k.mulai_pada ASC
        """
    ).fetchall()
    with path_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "fw_version", "fw_version_code", "fw_sha256", "fw_size_byte",
            "chunk_size_byte", "chunk_count", "dibuat_pada",
            "campaign_id", "device_id", "status_akhir", "alasan_gagal",
        ])
        w.writerows(rows)


def bangun_manifes_dan_potongan(
    campaign_id: str,
    device_id: str,
    fw_version: str,
    fw_version_code: int,
    biner: bytes,
    chunk_size_byte: int = 2048,
    min_fw_version_code: int = 1,
    allow_downgrade: bool = False,
    timeout_unduh_s: int = 600,
    timeout_self_test_s: int = 60,
    ts: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Membangkitkan manifes `ota/offer` dan daftar `ota/chunk` sesuai Lampiran B."""
    ts_now = ts or waktu_utc_iso()
    fw_sha256 = hitung_sha256_bytes(biner)
    fw_size = len(biner)
    chunk_count = math.ceil(fw_size / chunk_size_byte)

    manifes = {
        "schema_version": "1.0",
        "campaign_id": campaign_id,
        "device_id": device_id,
        "ts": ts_now,
        "fw_version": fw_version,
        "fw_version_code": fw_version_code,
        "fw_sha256": fw_sha256,
        "fw_size_byte": fw_size,
        "chunk_size_byte": chunk_size_byte,
        "chunk_count": chunk_count,
        "chunk_encoding": "base64",
        "min_fw_version_code": min_fw_version_code,
        "allow_downgrade": allow_downgrade,
        "timeout_unduh_s": timeout_unduh_s,
        "timeout_self_test_s": timeout_self_test_s,
        "catatan": "Dibangkitkan oleh server_ota.py Kelas 5C",
    }

    potongan: list[dict[str, Any]] = []
    for seq in range(chunk_count):
        mulai = seq * chunk_size_byte
        irisan = biner[mulai : mulai + chunk_size_byte]
        potongan.append({
            "schema_version": "1.0",
            "campaign_id": campaign_id,
            "device_id": device_id,
            "seq": seq,
            "total": chunk_count,
            "data": base64.b64encode(irisan).decode("ascii"),
            "chunk_sha256": hitung_sha256_bytes(irisan),
        })
    return manifes, potongan


def jalankan_kampanye_mqtt(
    conn: Any,
    host: str,
    port: int,
    tenant: str,
    device_id: str,
    campaign_id: str,
    fw_version_code: int,
    laju_per_detik: float = 20.0,
    tls: bool | None = None,
) -> int:
    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    baris = conn.execute(
        "SELECT fw_version, chunk_size_byte, path_biner FROM ota_registri WHERE fw_version_code = %s",
        (fw_version_code,),
    ).fetchone()
    if baris is None:
        print(f"fw_version_code={fw_version_code} belum terdaftar.", file=sys.stderr)
        return 1

    fw_version, chunk_size_byte, path_biner = baris
    biner = Path(path_biner).read_bytes()
    manifes, potongan = bangun_manifes_dan_potongan(
        campaign_id=campaign_id,
        device_id=device_id,
        fw_version=fw_version,
        fw_version_code=fw_version_code,
        biner=biner,
        chunk_size_byte=chunk_size_byte,
    )

    ts_now = waktu_utc_iso()
    conn.execute(
        """
        INSERT INTO ota_kampanye (campaign_id, device_id, fw_version, fw_version_code, status_akhir, mulai_pada)
        VALUES (%s, %s, %s, %s, 'OFFERED', %s)
        ON CONFLICT(campaign_id) DO UPDATE SET
            device_id = EXCLUDED.device_id,
            fw_version = EXCLUDED.fw_version,
            fw_version_code = EXCLUDED.fw_version_code,
            status_akhir = EXCLUDED.status_akhir,
            mulai_pada = EXCLUDED.mulai_pada,
            selesai_pada = NULL,
            alasan_gagal = NULL
        """,
        (campaign_id, device_id, fw_version, fw_version_code, ts_now),
    )
    conn.commit()
    ekspor_registri_csv(conn)

    client_id = f"iot5-5c-ota-{os.getpid()}-{int(time.time())}"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    user = (os.getenv("IOT5_MQTT_USER") or "").strip()
    pw = os.getenv("IOT5_MQTT_PASS") or ""
    if user:
        client.username_pw_set(user, pw or None)

    tls_aktif = tls if tls is not None else _parse_bool(os.getenv("IOT5_MQTT_TLS"), default=(port == 8883))
    if tls_aktif:
        ca_certs = (os.getenv("IOT5_MQTT_CA_CERTS") or "").strip() or None
        client.tls_set(
            ca_certs=ca_certs,
            cert_reqs=ssl.CERT_REQUIRED,
            tls_version=ssl.PROTOCOL_TLS_CLIENT,
        )

    connected_evt = threading.Event()

    def _on_connect(_client, _userdata, _flags, reason_code, _properties=None):
        if not getattr(reason_code, "is_failure", reason_code != 0):
            connected_evt.set()

    def _on_disconnect(_client, _userdata, _disconnect_flags, _reason_code, _properties=None):
        connected_evt.clear()

    client.on_connect = _on_connect
    client.on_disconnect = _on_disconnect
    client.reconnect_delay_set(min_delay=1, max_delay=5)
    client.connect(host, port, keepalive=60)
    client.loop_start()

    if not connected_evt.wait(timeout=15):
        client.loop_stop()
        client.disconnect()
        print(f"Gagal terhubung ke broker MQTT {host}:{port} dalam 15 detik.", file=sys.stderr)
        return 1

    def _publish_retry(topic: str, payload: str, qos: int = 1, maks_coba: int = 5) -> None:
        terakhir: Exception | None = None
        for percobaan in range(1, maks_coba + 1):
            if not connected_evt.is_set():
                connected_evt.wait(timeout=10)
            try:
                info = client.publish(topic, payload, qos=qos)
                info.wait_for_publish(timeout=30)
                if info.is_published() or info.rc == mqtt.MQTT_ERR_SUCCESS:
                    return
                terakhir = RuntimeError(f"publish rc={info.rc}")
            except Exception as exc:
                terakhir = exc
            time.sleep(min(2.0, 0.4 * percobaan))
        raise RuntimeError(f"Gagal publish ke {topic} setelah {maks_coba}x: {terakhir}")

    topik_offer = f"iot5/{tenant}/{device_id}/ota/offer"
    topik_chunk = f"iot5/{tenant}/{device_id}/ota/chunk"
    _publish_retry(topik_offer, json.dumps(manifes), qos=1)
    print(f"[OTA-SERVER] Manifes dikirim ke {topik_offer} ({len(potongan)} potongan)")
    time.sleep(1.0)

    jeda = 1.0 / max(laju_per_detik, 1.0)
    for idx, p in enumerate(potongan, start=1):
        _publish_retry(topik_chunk, json.dumps(p), qos=1)
        if idx % 50 == 0 or idx == len(potongan):
            print(f"[OTA-SERVER] Progres {idx}/{len(potongan)} potongan")
        time.sleep(jeda)

    print(f"[OTA-SERVER] Seluruh {len(potongan)} potongan selesai dikirim.")
    client.loop_stop()
    client.disconnect()
    return 0


def main() -> int:
    _muat_dotenv()

    parser = argparse.ArgumentParser(description="Server OTA & Registri Firmware Kelas 5C")
    parser.add_argument("--dsn", "--db", dest="dsn", default=os.getenv("DATABASE_URL", ""))
    sub = parser.add_subparsers(dest="aksi", required=True)

    p_reg = sub.add_parser("daftar", help="Daftarkan biner firmware ke registri")
    p_reg.add_argument("--biner", required=True)
    p_reg.add_argument("--versi", required=True)
    p_reg.add_argument("--kode", type=int, required=True)
    p_reg.add_argument("--catatan", default="")

    p_kam = sub.add_parser("kampanye", help="Terbitkan ota/offer dan ota/chunk lewat MQTT")
    p_kam.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "127.0.0.1"))
    p_kam.add_argument("--port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    p_kam.add_argument("--tls", action=argparse.BooleanOptionalAction, default=None)
    p_kam.add_argument("--tenant", default=os.getenv("IOT5_TENANT", "g06"))
    p_kam.add_argument("--device", default="g06-b01")
    p_kam.add_argument("--campaign", required=True)
    p_kam.add_argument("--kode", type=int, required=True)
    p_kam.add_argument("--laju", type=float, default=20.0)

    args = parser.parse_args()
    conn = buka_db(args.dsn)
    try:
        if args.aksi == "daftar":
            info = daftar_firmware(conn, Path(args.biner), args.versi, args.kode, catatan=args.catatan)
            print(json.dumps(info, indent=2))
            return 0
        if args.aksi == "kampanye":
            return jalankan_kampanye_mqtt(
                conn,
                args.host,
                args.port,
                args.tenant,
                args.device,
                args.campaign,
                args.kode,
                args.laju,
                tls=args.tls,
            )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
