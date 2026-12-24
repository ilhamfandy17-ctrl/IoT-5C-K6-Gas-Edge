#!/usr/bin/env python3
"""Pelanggan pencatat broker uji Kelas 5C (Milestone M1 & M2).

Berlangganan `iot5/+/+/#` (mendukung CloudAMQP TLS port 8883 maupun broker lokal)
dan mencatat setiap pesan masuk ke stdout dan berkas log agar Kelas 5A dapat
memverifikasi publikasi MQTT & pesan LWT.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import ssl
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]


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


def main() -> int:
    _muat_dotenv()

    parser = argparse.ArgumentParser(description="Pelanggan pencatat broker uji 5C")
    parser.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    parser.add_argument("--tls", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--topik", default="iot5/+/+/#")
    parser.add_argument("--log", default="hasil/pencatat_broker.log")
    args = parser.parse_args()

    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    tls_aktif = args.tls if args.tls is not None else _parse_bool(os.getenv("IOT5_MQTT_TLS"), default=(args.port == 8883))

    def on_connect(client, userdata, flags, reason_code, properties=None):
        gagal = getattr(reason_code, "is_failure", reason_code != 0)
        if gagal:
            print(f"[PENCATAT] Gagal terhubung ke {args.host}:{args.port} (rc={reason_code})", file=sys.stderr, flush=True)
            return
        mode_tls = "TLS" if tls_aktif else "non-TLS"
        print(f"[PENCATAT] Terhubung ke {args.host}:{args.port} ({mode_tls}, rc={reason_code}), langganan {args.topik}", flush=True)
        client.subscribe(args.topik, qos=1)

    def on_message(client, userdata, msg):
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        teks = msg.payload.decode("utf-8", errors="replace")
        baris = f"{ts} | qos={msg.qos} | retain={int(msg.retain)} | {msg.topic} | {teks}"
        print(baris, flush=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(baris + "\n")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"iot5-5c-pencatat-{os.getpid()}")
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
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\n[PENCATAT] Dihentikan oleh pengguna.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
