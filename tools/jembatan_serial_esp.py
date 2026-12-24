#!/usr/bin/env python3
"""Jembatan Serial USB ESP32-S3 -> CloudAMQP MQTT TLS (Platform Kelas 5C).

Membaca keluaran inferensi nyata dari papan fisik ESP32-S3 (firmware Kelas 5A
`iot5_edge_5a`) melalui port serial USB (mis. `COM12`), lalu meneruskannya
sebagai muatan JSON kontrak v1.0 ke broker CloudAMQP TLS (`iguana.lmq.cloudamqp.com:8883`)
agar diterima `layanan_ingestion.py`, disimpan ke Neon PostgreSQL, dan tampil
di dasbor lokal.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import ssl
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_ID = "P3-D3-mlp-int8-v1"
DEFAULT_MODEL_SHA256 = "7801c6df79cafe7504bc378fb8531eecaa3cd5a2b64146d6d51a208e8a104e88"

RE_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
RE_PERANGKAT = re.compile(
    r"Perangkat:\s+tenant=([^,\s]+),\s+device_id=([^,\s]+),\s+fw=([^,\s]+),\s+"
    r"slot_aktif=([^,\s]+),\s+model_sha256=([0-9a-fA-F]+)"
)
RE_REPLAY = re.compile(
    r"\[replay #(\d+)\]\s+sumber=Some\(\"([^\"]+)\"\),\s+"
    r"co=([0-9eE.+-]+)\s+ppm,\s+ch4=([0-9eE.+-]+)\s+ppm,\s+"
    r"c2h4=([0-9eE.+-]+)\s+ppm,\s+latensi=(\d+)\s+us"
)


def _muat_dotenv(path_env: Path = ROOT_DIR / ".env") -> None:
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


def deteksi_port_esp32(pilihan: str | None = None) -> str:
    if pilihan:
        return pilihan
    try:
        from serial.tools import list_ports  # type: ignore

        ports = list(list_ports.comports())
        for p in ports:
            desc = f"{p.description} {p.hwid}".upper()
            if "303A" in desc or "ESP" in desc or "CP210" in desc or "CH340" in desc or "USB SERIAL" in desc:
                return p.device
        if ports:
            return ports[0].device
    except Exception:
        pass
    return "COM12"


class KonteksJembatan:
    """Menjaga state identitas perangkat, penghitung msg_id, dan pembatas laju alarm."""

    def __init__(self, tenant: str, device_id: str, fw_version: str = "0.1.0", slot_aktif: str = "ota_0") -> None:
        self.tenant = tenant
        self.device_id = device_id
        self.fw_version = fw_version
        self.slot_aktif = slot_aktif
        self.model_sha256 = DEFAULT_MODEL_SHA256
        self.run_tag = f"r{int(time.time())}"
        self.t_mulai = time.monotonic()
        self.seq = 1
        self.last_alarm: dict[str, float] = {}

    def next_msg_id(self, tag: str | None = None) -> str:
        n = self.seq
        self.seq += 1
        if tag:
            return f"{self.device_id}-{tag}-{self.run_tag}-{n:09d}"
        return f"{self.device_id}-{self.run_tag}-{n:09d}"

    def uptime_ms(self) -> int:
        return int((time.monotonic() - self.t_mulai) * 1000)

    def topik(self, kategori: str, subtopik: str) -> str:
        return f"iot5/{self.tenant}/{self.device_id}/{kategori}/{subtopik}"

    def header(self, tag: str | None = None) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "device_id": self.device_id,
            "msg_id": self.next_msg_id(tag),
            "ts": waktu_utc_iso(),
            "ts_sync": True,
            "uptime_ms": self.uptime_ms(),
            "fw_version": self.fw_version,
            "mode": "replay",
            "synthetic": False,
        }

    def state_online(self, status: str, alasan: str) -> dict[str, Any]:
        m = self.header("state")
        m.update({"status": status, "alasan": alasan, "slot_aktif": self.slot_aktif})
        return m

    def telemetry_inference(
        self,
        co_ppm: float,
        ch4_ppm: float,
        c2h4_ppm: float,
        latensi_us: int,
        sumber: str,
    ) -> dict[str, Any]:
        m = self.header()
        m.update(
            {
                "model_id": DEFAULT_MODEL_ID,
                "model_sha256": self.model_sha256,
                "tugas": "regresi",
                "label": None,
                "label_idx": None,
                "skor": None,
                "nilai": {
                    "co_ppm": round(co_ppm, 6),
                    "methane_ppm": round(ch4_ppm, 6),
                    "ethylene_ppm": round(c2h4_ppm, 6),
                },
                "nilai_satuan": "ppm",
                "latensi_inferensi_us": int(latensi_us),
                "sumber_cuplikan": sumber,
            }
        )
        return m

    def telemetry_health(self, reconnect_count: int, publish_gagal: int) -> dict[str, Any]:
        m = self.header("health")
        m.update(
            {
                "heap_bebas_byte": 240000,
                "rssi_dbm": -55,
                "reconnect_count": int(reconnect_count),
                "publish_gagal_count": int(publish_gagal),
                "reset_reason": "power_on",
                "slot_aktif": self.slot_aktif,
            }
        )
        return m

    def ota_status_idle(self) -> dict[str, Any]:
        slot_sasaran = "ota_1" if self.slot_aktif == "ota_0" else "ota_0"
        m = self.header("ota")
        m.update(
            {
                "campaign_id": "",
                "state": "IDLE",
                "state_sebelumnya": "IDLE",
                "alasan": None,
                "chunk_diterima": 0,
                "chunk_total": 0,
                "fw_version_berjalan": self.fw_version,
                "fw_version_sasaran": self.fw_version,
                "slot_aktif": self.slot_aktif,
                "slot_sasaran": slot_sasaran,
            }
        )
        return m

    def cek_alarm_konsentrasi(self, co_ppm: float, ch4_ppm: float, c2h4_ppm: float) -> dict[str, Any] | None:
        if not (co_ppm > 300.0 or ch4_ppm > 300.0 or c2h4_ppm > 30.0):
            return None
        now = time.monotonic()
        if now - self.last_alarm.get("konsentrasi_tinggi", -999.0) < 10.0:
            return None
        self.last_alarm["konsentrasi_tinggi"] = now
        if c2h4_ppm > 30.0:
            pemicu, ambang = c2h4_ppm, 30.0
        elif co_ppm > 300.0:
            pemicu, ambang = co_ppm, 300.0
        else:
            pemicu, ambang = ch4_ppm, 300.0
        m = self.header("alarm")
        m.update(
            {
                "jenis": "konsentrasi_tinggi",
                "tingkat": "peringatan",
                "nilai_pemicu": round(pemicu, 3),
                "ambang": ambang,
                "pesan": "Prediksi konsentrasi gas ESP32-S3 melampaui ambang peringatan.",
            }
        )
        return m


def main() -> int:
    _muat_dotenv()

    parser = argparse.ArgumentParser(description="Jembatan Serial USB ESP32-S3 -> CloudAMQP MQTT TLS")
    parser.add_argument("--port", default="", help="Port serial ESP32-S3 (mis. COM12)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate serial (default: 115200)")
    parser.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--mqtt-port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    parser.add_argument("--tls", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--tenant", default=os.getenv("IOT5_TENANT", "g06"))
    parser.add_argument("--device", default=os.getenv("IOT5_DEVICE_ID", "g06-b01"))
    parser.add_argument("--reset", action="store_true", help="Reset ESP32-S3 saat mulai agar banner boot terbaca")
    args = parser.parse_args()

    try:
        import serial  # type: ignore
    except ImportError:
        print("Pustaka pyserial belum terpasang (`pip install pyserial`).", file=sys.stderr)
        return 1

    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    serial_port = deteksi_port_esp32(args.port or None)
    tls_aktif = args.tls if args.tls is not None else _parse_bool(os.getenv("IOT5_MQTT_TLS"), default=(args.mqtt_port == 8883))
    ctx = KonteksJembatan(tenant=args.tenant, device_id=args.device)

    client_id = f"{ctx.device_id}-usb-bridge-{os.getpid()}"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    user = (os.getenv("IOT5_MQTT_USER") or "").strip()
    pw = os.getenv("IOT5_MQTT_PASS") or ""
    if user:
        client.username_pw_set(user, pw or None)
    if tls_aktif:
        ca_certs = (os.getenv("IOT5_MQTT_CA_CERTS") or "").strip() or None
        client.tls_set(ca_certs=ca_certs, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS_CLIENT)

    topik_state = ctx.topik("state", "online")
    client.will_set(topik_state, json.dumps(ctx.state_online("offline", "will")), qos=1, retain=True)

    connected_evt = threading.Event()
    reconnects = 0
    pub_gagal = 0

    def on_connect(_c, _ud, _fl, rc, _pr=None):
        gagal = getattr(rc, "is_failure", rc != 0)
        if gagal:
            print(f"[SERIAL-BRIDGE] Gagal koneksi MQTT {args.host}:{args.mqtt_port} (rc={rc})", file=sys.stderr, flush=True)
            return
        connected_evt.set()
        print(f"[SERIAL-BRIDGE] Terhubung ke CloudAMQP {args.host}:{args.mqtt_port} (TLS={tls_aktif})", flush=True)

    def on_disconnect(_c, _ud, _fl, rc, _pr=None):
        nonlocal reconnects
        connected_evt.clear()
        reconnects += 1
        print(f"[SERIAL-BRIDGE] Terputus dari MQTT (rc={rc}), menyambung ulang...", file=sys.stderr, flush=True)

    client.reconnect_delay_set(min_delay=1, max_delay=15)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.connect(args.host, args.mqtt_port, keepalive=60)
    client.loop_start()

    if not connected_evt.wait(timeout=15):
        client.loop_stop()
        client.disconnect()
        print(f"[SERIAL-BRIDGE] Timeout koneksi ke {args.host}:{args.mqtt_port}", file=sys.stderr)
        return 1

    online_sent = False
    last_health = 0.0

    def kirim_mqtt(topik: str, payload: dict[str, Any], qos: int = 1, retain: bool = False) -> bool:
        nonlocal pub_gagal
        try:
            info = client.publish(topik, json.dumps(payload), qos=qos, retain=retain)
            info.wait_for_publish(timeout=10)
            return True
        except Exception as exc:
            pub_gagal += 1
            print(f"[SERIAL-BRIDGE] Gagal terbit ke {topik}: {exc}", file=sys.stderr, flush=True)
            return False

    print(f"[SERIAL-BRIDGE] Membuka port serial {serial_port} @ {args.baud}...", flush=True)
    try:
        while True:
            try:
                ser = serial.Serial()
                ser.port = serial_port
                ser.baudrate = args.baud
                ser.timeout = 1.0
                ser.dtr = False
                ser.rts = False
                ser.open()

                if args.reset:
                    ser.rts = True
                    time.sleep(0.1)
                    ser.rts = False

                print(f"[SERIAL-BRIDGE] Mendengarkan inferensi ESP32-S3 pada {serial_port}...", flush=True)
                with ser:
                    while True:
                        raw = ser.readline().decode("utf-8", errors="replace")
                        if not raw:
                            continue
                        bersih = RE_ANSI.sub("", raw).strip()
                        if not bersih:
                            continue

                        m_dev = RE_PERANGKAT.search(bersih)
                        if m_dev:
                            ctx.tenant = m_dev.group(1)
                            ctx.device_id = m_dev.group(2)
                            ctx.fw_version = m_dev.group(3)
                            ctx.slot_aktif = m_dev.group(4)
                            ctx.model_sha256 = m_dev.group(5)
                            print(
                                f"[SERIAL-BRIDGE] Terdeteksi ESP32-S3: {ctx.tenant}/{ctx.device_id} "
                                f"fw={ctx.fw_version} slot={ctx.slot_aktif}",
                                flush=True,
                            )
                            continue

                        m_rpl = RE_REPLAY.search(bersih)
                        if not m_rpl:
                            continue

                        idx_rpl = int(m_rpl.group(1))
                        sumber = m_rpl.group(2)
                        co = float(m_rpl.group(3))
                        ch4 = float(m_rpl.group(4))
                        c2h4 = float(m_rpl.group(5))
                        lat_us = int(m_rpl.group(6))

                        if not connected_evt.is_set():
                            connected_evt.wait(timeout=10)

                        if not online_sent:
                            if kirim_mqtt(ctx.topik("state", "online"), ctx.state_online("online", "boot"), qos=1, retain=True):
                                online_sent = True
                                kirim_mqtt(ctx.topik("ota", "status"), ctx.ota_status_idle(), qos=1, retain=False)

                        inf_msg = ctx.telemetry_inference(co, ch4, c2h4, lat_us, sumber)
                        if kirim_mqtt(ctx.topik("telemetry", "inference"), inf_msg, qos=1, retain=False):
                            print(
                                f"[SERIAL-BRIDGE] #{idx_rpl} -> CloudAMQP | {sumber} | "
                                f"CO={co:.2f} CH4={ch4:.2f} C2H4={c2h4:.2f} ({lat_us} us)",
                                flush=True,
                            )

                        alarm_msg = ctx.cek_alarm_konsentrasi(co, ch4, c2h4)
                        if alarm_msg is not None:
                            kirim_mqtt(ctx.topik("event", "alarm"), alarm_msg, qos=1, retain=False)

                        now = time.monotonic()
                        if now - last_health >= 60.0:
                            if kirim_mqtt(ctx.topik("telemetry", "health"), ctx.telemetry_health(reconnects, pub_gagal), qos=1, retain=False):
                                last_health = now

            except serial.SerialException as exc:
                print(f"[SERIAL-BRIDGE] Port {serial_port} terputus/sibuk ({exc}), mencoba ulang 3 dtk...", file=sys.stderr, flush=True)
                time.sleep(3)
    except KeyboardInterrupt:
        print("\n[SERIAL-BRIDGE] Dihentikan.")
    finally:
        if online_sent and connected_evt.is_set():
            kirim_mqtt(ctx.topik("state", "online"), ctx.state_online("offline", "shutdown"), qos=1, retain=True)
        client.loop_stop()
        client.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
