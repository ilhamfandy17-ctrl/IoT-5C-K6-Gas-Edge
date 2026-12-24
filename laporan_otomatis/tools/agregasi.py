#!/usr/bin/env python3
"""Tahap 1 & 2 Rantai Laporan Otomatis (Bagian 12.1): Agregasi Kueri -> dat/*.dat.

Membaca berkas kueri SQL dari `laporan_otomatis/query/` terhadap PostgreSQL (Neon),
menyaring `synthetic = 0` dan `di_luar_rentang = 0`, lalu menulis berkas `.dat`
berkolom angka murni untuk gnuplot.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path
from typing import Any

try:
    import psycopg  # type: ignore
    from psycopg.rows import dict_row  # type: ignore
except ImportError:
    psycopg = None
    dict_row = None

ROOT_DIR = Path(__file__).resolve().parents[2]
LAP_DIR = Path(__file__).resolve().parents[1]
QUERY_DIR = LAP_DIR / "query"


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


def _dapatkan_dsn(dsn: str | Path | None = None) -> str:
    if isinstance(dsn, Path):
        target = (os.getenv("DATABASE_URL") or "").strip()
    else:
        target = (dsn or os.getenv("DATABASE_URL") or "").strip()
    if not target:
        raise RuntimeError("DATABASE_URL belum diatur. Isi DATABASE_URL pada berkas .env.")
    if "USER:PASSWORD@" in target or "ep-your-project" in target:
        raise RuntimeError("DATABASE_URL di .env masih placeholder. Ganti dengan Connection String Neon Anda.")
    return target


def _parse_iso_utc(ts: str) -> dt.datetime | None:
    try:
        s = ts.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc)
    except Exception:
        return None


def jalankan_agregasi(dsn: str | Path | None, awal: str, akhir: str, dir_keluar: Path) -> None:
    if psycopg is None or dict_row is None:
        raise RuntimeError("Pustaka psycopg belum terpasang (`pip install psycopg[binary]`).")
    dir_keluar.mkdir(parents=True, exist_ok=True)
    conn = psycopg.connect(_dapatkan_dsn(dsn), row_factory=dict_row, connect_timeout=10)
    params = {"awal": awal, "akhir": akhir}

    try:
        # 1. penerimaan_laju.dat (kolom numerik murni: indeks diterima ditolak duplikat)
        sql_pen = (QUERY_DIR / "penerimaan.sql").read_text(encoding="utf-8")
        rows_pen = conn.execute(sql_pen, params).fetchall()
        with (dir_keluar / "penerimaan_laju.dat").open("w", encoding="utf-8") as f:
            f.write("# indeks diterima ditolak duplikat\n")
            if not rows_pen:
                f.write("0 0 0 0\n")
            else:
                for i, r in enumerate(rows_pen):
                    f.write(f"{i} {int(r['diterima'])} {int(r['ditolak'])} {int(r['duplikat'])}\n")

        # 2. ketersediaan_perangkat.dat (kolom numerik: indeks_perangkat proporsi_daring episode_luring durasi_luring_s)
        sql_ket = (QUERY_DIR / "ketersediaan.sql").read_text(encoding="utf-8")
        rows_ket = conn.execute(sql_ket, params).fetchall()
        per_dev: dict[str, list[dict[str, Any]]] = {}
        for r in rows_ket:
            per_dev.setdefault(r["device_id"], []).append(r)

        with (dir_keluar / "ketersediaan_perangkat.dat").open("w", encoding="utf-8") as f:
            f.write("# indeks_perangkat proporsi_daring episode_luring durasi_luring_s\n")
            if not per_dev:
                f.write("1 0.0000 0 0.0\n")
            else:
                for idx, (_dev, lst) in enumerate(sorted(per_dev.items()), start=1):
                    dur_on = 0.0
                    dur_off = 0.0
                    ep_luring = sum(1 for x in lst if x["status"] == "offline")
                    for j in range(len(lst) - 1):
                        t0 = _parse_iso_utc(lst[j]["ts_efektif"])
                        t1 = _parse_iso_utc(lst[j + 1]["ts_efektif"])
                        delta = max((t1 - t0).total_seconds(), 0.0) if (t0 and t1) else 0.0
                        if lst[j]["status"] == "online":
                            dur_on += delta
                        else:
                            dur_off += delta
                    tot_dur = dur_on + dur_off
                    if tot_dur > 0:
                        prop = dur_on / tot_dur
                    else:
                        jml_online = sum(1 for x in lst if x["status"] == "online")
                        prop = jml_online / len(lst) if lst else 0.0
                    f.write(f"{idx} {prop:.4f} {ep_luring} {dur_off:.2f}\n")

        # 3. inferensi_P3.dat & latensi_cdf.dat (Kelatenan ujung ke ujung = ts_terima - ts_perangkat pada ts_sync=1)
        sql_inf = (QUERY_DIR / "inferensi_p3.sql").read_text(encoding="utf-8")
        rows_inf = conn.execute(sql_inf, params).fetchall()
        e2e_ms_list: list[float] = []
        with (dir_keluar / "inferensi_P3.dat").open("w", encoding="utf-8") as f:
            f.write("# indeks idx_perangkat co_ppm methane_ppm ethylene_ppm latensi_e2e_ms latensi_inf_ms\n")
            devs_sorted = sorted({r["device_id"] for r in rows_inf})
            dev_idx_map = {d: i + 1 for i, d in enumerate(devs_sorted)}
            for idx, r in enumerate(rows_inf):
                co = float(r["co_ppm"]) if r["co_ppm"] is not None else 0.0
                ch4 = float(r["methane_ppm"]) if r["methane_ppm"] is not None else 0.0
                c2h4 = float(r["ethylene_ppm"]) if r["ethylene_ppm"] is not None else 0.0
                lat_inf_ms = float(r["latensi_inferensi_us"]) / 1000.0
                t_dev = _parse_iso_utc(r["ts_perangkat"]) if r["ts_sync"] == 1 else None
                t_rcv = _parse_iso_utc(r["ts_terima"])
                if t_dev and t_rcv and t_rcv >= t_dev:
                    lat_e2e_ms = (t_rcv - t_dev).total_seconds() * 1000.0
                    e2e_ms_list.append(lat_e2e_ms)
                else:
                    lat_e2e_ms = lat_inf_ms
                f.write(
                    f"{idx} {dev_idx_map[r['device_id']]} {co:.4f} {ch4:.4f} {c2h4:.4f} {lat_e2e_ms:.3f} {lat_inf_ms:.4f}\n"
                )

        if not e2e_ms_list and rows_inf:
            e2e_ms_list = [float(r["latensi_inferensi_us"]) / 1000.0 for r in rows_inf]
        latensi_ms_sorted = sorted(e2e_ms_list)
        with (dir_keluar / "latensi_cdf.dat").open("w", encoding="utf-8") as f:
            f.write("# latensi_e2e_ms proporsi_kumulatif\n")
            n_lat = len(latensi_ms_sorted)
            if n_lat == 0:
                f.write("0.0 0.0\n")
            else:
                for i, v in enumerate(latensi_ms_sorted, start=1):
                    f.write(f"{v:.4f} {i / n_lat:.6f}\n")

        # 3b. Ringkasan 5 angka (min, q1, median, q3, maks) untuk diagram kotak gnuplot (Tabel 12.1 Kelompok 3)
        import numpy as np

        gas_cols = [
            (1, [float(r["co_ppm"]) for r in rows_inf if r["co_ppm"] is not None]),
            (2, [float(r["methane_ppm"]) for r in rows_inf if r["methane_ppm"] is not None]),
            (3, [float(r["ethylene_ppm"]) for r in rows_inf if r["ethylene_ppm"] is not None]),
        ]
        with (dir_keluar / "sebaran_lima_angka_P3.dat").open("w", encoding="utf-8") as f:
            f.write("# idx_gas min q1 median q3 maks\n")
            for idx_g, vals in gas_cols:
                if not vals:
                    f.write(f"{idx_g} 0 0 0 0 0\n")
                else:
                    a = np.array(vals, dtype=float)
                    f.write(
                        f"{idx_g} {np.min(a):.4f} {np.percentile(a,25):.4f} {np.median(a):.4f} "
                        f"{np.percentile(a,75):.4f} {np.max(a):.4f}\n"
                    )

        # 4. ota_timeline.dat (kolom: indeks_kampanye t_mulai_s t_selesai_s kode_keadaan)
        sql_ota = (QUERY_DIR / "ota_kampanye.sql").read_text(encoding="utf-8")
        rows_ota = conn.execute(sql_ota, params).fetchall()
        kode_map = {
            "DOWNLOADING": 1,
            "VERIFYING": 2,
            "SELF_TEST": 3,
            "CONFIRMED": 4,
            "FAILED": 5,
            "ROLLED_BACK": 6,
        }
        with (dir_keluar / "ota_timeline.dat").open("w", encoding="utf-8") as f:
            f.write("# indeks_kampanye t_mulai_s t_selesai_s kode_keadaan\n")
            if not rows_ota:
                f.write("0 0.0 1.0 4\n")
            else:
                t_awal_kam = _parse_iso_utc(rows_ota[0]["mulai_pada"])
                for idx, r in enumerate(rows_ota):
                    t_m = _parse_iso_utc(r["mulai_pada"])
                    t_s = _parse_iso_utc(r["selesai_pada"]) if r["selesai_pada"] else None
                    s0 = max((t_m - t_awal_kam).total_seconds(), 0.0) if (t_m and t_awal_kam) else idx * 30.0
                    s1 = (
                        max((t_s - t_awal_kam).total_seconds(), s0 + 1.0)
                        if (t_s and t_awal_kam)
                        else s0 + 25.0
                    )
                    kd = kode_map.get(r["status_akhir"], 4)
                    f.write(f"{idx} {s0:.2f} {s1:.2f} {kd}\n")
    finally:
        conn.close()


def main() -> int:
    _muat_dotenv()
    parser = argparse.ArgumentParser(description="Agregasi data laporan 5C (Neon PostgreSQL)")
    parser.add_argument("--dsn", "--db", dest="dsn", default=os.getenv("DATABASE_URL", ""))
    parser.add_argument("--awal", required=True)
    parser.add_argument("--akhir", required=True)
    parser.add_argument("--keluar", required=True)
    args = parser.parse_args()
    try:
        jalankan_agregasi(args.dsn, args.awal, args.akhir, Path(args.keluar))
    except Exception as exc:
        print(f"[AGREGASI] Gagal: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
