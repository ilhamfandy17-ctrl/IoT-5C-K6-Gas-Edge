#!/usr/bin/env python3
"""Tahap 3 Rantai Laporan Otomatis: Menghitung 6 Kelompok Statistik (Tabel 12.1).

Menghasilkan `hasil/stat.json` secara deterministik atas berkas `.dat` dan Neon PostgreSQL.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

try:
    import psycopg  # type: ignore
    from psycopg.rows import dict_row  # type: ignore
except ImportError:
    psycopg = None
    dict_row = None

ROOT_DIR = Path(__file__).resolve().parents[2]
VERSI_PEMBANGKIT = "iot5-5c-laporan/1.1"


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


def _ringkasan_lima_angka(arr: list[float]) -> dict[str, float]:
    if not arr:
        return {"min": 0.0, "q1": 0.0, "median": 0.0, "q3": 0.0, "maks": 0.0, "iqr": 0.0, "std": 0.0, "n": 0}
    a = np.array(arr, dtype=float)
    q1 = float(np.percentile(a, 25))
    q3 = float(np.percentile(a, 75))
    return {
        "min": round(float(np.min(a)), 4),
        "q1": round(q1, 4),
        "median": round(float(np.median(a)), 4),
        "q3": round(q3, 4),
        "maks": round(float(np.max(a)), 4),
        "iqr": round(q3 - q1, 4),
        "std": round(float(np.std(a, ddof=1)) if len(a) > 1 else 0.0, 4),
        "n": int(len(a)),
    }


def hitung_statistik(
    dsn: str | Path | None,
    dir_dat: Path,
    awal: str,
    akhir: str,
    waktu_bangkit: str | None = None,
) -> dict[str, Any]:
    if psycopg is None or dict_row is None:
        raise RuntimeError("Pustaka psycopg belum terpasang (`pip install psycopg[binary]`).")
    conn = psycopg.connect(_dapatkan_dsn(dsn), row_factory=dict_row, connect_timeout=10)
    try:
        # 1. Kesehatan penerimaan (total, per perangkat, alasan penolakan)
        p_rows = conn.execute(
            """
            SELECT hasil, COUNT(*) AS jml
            FROM penghitung_penerimaan
            WHERE ts_catatan >= %s AND ts_catatan <= %s
            GROUP BY hasil
            """,
            (awal, akhir),
        ).fetchall()
        cnt = {"diterima": 0, "ditolak": 0, "duplikat": 0}
        for r in p_rows:
            cnt[r["hasil"]] = int(r["jml"])
        total_masuk = cnt["diterima"] + cnt["ditolak"] + cnt["duplikat"]
        laju_tolak = round((cnt["ditolak"] / total_masuk) * 100.0, 4) if total_masuk > 0 else 0.0
        proporsi_tolak = round(cnt["ditolak"] / total_masuk, 6) if total_masuk > 0 else 0.0

        per_dev_pen_rows = conn.execute(
            """
            SELECT device_id,
                   SUM(CASE WHEN hasil = 'diterima' THEN 1 ELSE 0 END) AS diterima,
                   SUM(CASE WHEN hasil = 'ditolak' THEN 1 ELSE 0 END) AS ditolak,
                   SUM(CASE WHEN hasil = 'duplikat' THEN 1 ELSE 0 END) AS duplikat
            FROM penghitung_penerimaan
            WHERE ts_catatan >= %s AND ts_catatan <= %s
            GROUP BY device_id
            ORDER BY device_id ASC
            """,
            (awal, akhir),
        ).fetchall()
        per_perangkat_penerimaan = [
            {
                "device_id": r["device_id"],
                "diterima": int(r["diterima"]),
                "ditolak": int(r["ditolak"]),
                "duplikat": int(r["duplikat"]),
            }
            for r in per_dev_pen_rows
        ]

        alasan_rows = conn.execute(
            """
            SELECT alasan_penolakan, COUNT(*) AS jml
            FROM surat_mati
            WHERE ts_terima >= %s AND ts_terima <= %s
            GROUP BY alasan_penolakan
            ORDER BY alasan_penolakan ASC
            """,
            (awal, akhir),
        ).fetchall()
        rincian_tolak = {r["alasan_penolakan"]: int(r["jml"]) for r in alasan_rows}

        # 2. Ketersediaan perangkat (proporsi daring, jumlah & lama episode luring per perangkat)
        ket_rows = conn.execute(
            """
            SELECT device_id, status, alasan, ts_efektif
            FROM status_online_riwayat
            WHERE synthetic = 0 AND ts_efektif >= %s AND ts_efektif <= %s
            ORDER BY device_id ASC, ts_efektif ASC
            """,
            (awal, akhir),
        ).fetchall()
        per_dev_ket: dict[str, list[dict[str, Any]]] = {}
        for r in ket_rows:
            per_dev_ket.setdefault(r["device_id"], []).append(r)

        ringkas_ket_dev = []
        tot_on_s = 0.0
        tot_off_s = 0.0
        ep_luring_total = 0
        for dev, lst in sorted(per_dev_ket.items()):
            d_on = 0.0
            d_off = 0.0
            ep_off = sum(1 for x in lst if x["status"] == "offline")
            ep_luring_total += ep_off
            for j in range(len(lst) - 1):
                t0 = _parse_iso_utc(lst[j]["ts_efektif"])
                t1 = _parse_iso_utc(lst[j + 1]["ts_efektif"])
                delta = max((t1 - t0).total_seconds(), 0.0) if (t0 and t1) else 0.0
                if lst[j]["status"] == "online":
                    d_on += delta
                else:
                    d_off += delta
            tot_on_s += d_on
            tot_off_s += d_off
            prop = d_on / (d_on + d_off) if (d_on + d_off) > 0 else (
                sum(1 for x in lst if x["status"] == "online") / len(lst) if lst else 0.0
            )
            ringkas_ket_dev.append(
                {
                    "device_id": dev,
                    "proporsi_daring": round(prop, 4),
                    "episode_luring": ep_off,
                    "durasi_luring_detik": round(d_off, 2),
                }
            )

        if (tot_on_s + tot_off_s) > 0:
            prop_daring = round(tot_on_s / (tot_on_s + tot_off_s), 4)
        elif ket_rows:
            prop_daring = round(sum(1 for r in ket_rows if r["status"] == "online") / len(ket_rows), 4)
        else:
            prop_daring = 0.0

        # 3. Sebaran inferensi P3 (wajib saring synthetic=0 AND di_luar_rentang=0)
        baris_dikecualikan = conn.execute(
            """
            SELECT COUNT(*) AS jml FROM telemetri_inferensi
            WHERE (synthetic = 1 OR di_luar_rentang = 1)
              AND ts_efektif >= %s AND ts_efektif <= %s
            """,
            (awal, akhir),
        ).fetchone()["jml"]

        inf_rows = conn.execute(
            """
            SELECT device_id, ts_perangkat, ts_sync, ts_terima, co_ppm, methane_ppm, ethylene_ppm, latensi_inferensi_us
            FROM telemetri_inferensi
            WHERE synthetic = 0 AND di_luar_rentang = 0
              AND ts_efektif >= %s AND ts_efektif <= %s
            ORDER BY device_id ASC, ts_efektif ASC
            """,
            (awal, akhir),
        ).fetchall()

        per_dev_co: dict[str, list[float]] = {}
        co_all, ch4_all, c2h4_all, lat_e2e_ms_all, lat_inf_ms_all = [], [], [], [], []
        for r in inf_rows:
            dev = r["device_id"]
            if r["co_ppm"] is not None:
                v = float(r["co_ppm"])
                co_all.append(v)
                per_dev_co.setdefault(dev, []).append(v)
            if r["methane_ppm"] is not None:
                ch4_all.append(float(r["methane_ppm"]))
            if r["ethylene_ppm"] is not None:
                c2h4_all.append(float(r["ethylene_ppm"]))
            l_inf = float(r["latensi_inferensi_us"]) / 1000.0
            lat_inf_ms_all.append(l_inf)
            t_dev = _parse_iso_utc(r["ts_perangkat"]) if r["ts_sync"] == 1 else None
            t_rcv = _parse_iso_utc(r["ts_terima"])
            if t_dev and t_rcv and t_rcv >= t_dev:
                lat_e2e_ms_all.append((t_rcv - t_dev).total_seconds() * 1000.0)

        # 4. Kelatenan ujung ke ujung (ts_terima - ts_perangkat; fallback latensi inferensi bila belum ada ts_sync=1)
        sumber_lat = lat_e2e_ms_all if lat_e2e_ms_all else lat_inf_ms_all
        if sumber_lat:
            a_lat = np.array(sumber_lat, dtype=float)
            lat_stat = {
                "median_ms": round(float(np.median(a_lat)), 4),
                "p95_ms": round(float(np.percentile(a_lat, 95)), 4),
                "maks_ms": round(float(np.max(a_lat)), 4),
                "n_tersinkron": len(lat_e2e_ms_all),
                "inferensi_papan_median_ms": round(float(np.median(lat_inf_ms_all)), 4) if lat_inf_ms_all else 0.0,
            }
        else:
            lat_stat = {
                "median_ms": 0.0,
                "p95_ms": 0.0,
                "maks_ms": 0.0,
                "n_tersinkron": 0,
                "inferensi_papan_median_ms": 0.0,
            }

        # 5. Kampanye OTA + rata-rata durasi per keadaan (Tabel 12.1 Kelompok 5)
        ota_rows = conn.execute(
            """
            SELECT campaign_id, device_id, status_akhir, mulai_pada, selesai_pada
            FROM ota_kampanye
            WHERE mulai_pada >= %s AND mulai_pada <= %s
            ORDER BY mulai_pada ASC
            """,
            (awal, akhir),
        ).fetchall()
        ota_cnt: dict[str, int] = {}
        dev_sasaran = set()
        durasi_kampanye_s = []
        for r in ota_rows:
            st = r["status_akhir"]
            ota_cnt[st] = ota_cnt.get(st, 0) + 1
            dev_sasaran.add(r["device_id"])
            t0 = _parse_iso_utc(r["mulai_pada"])
            t1 = _parse_iso_utc(r["selesai_pada"]) if r["selesai_pada"] else None
            if t0 and t1 and t1 >= t0:
                durasi_kampanye_s.append((t1 - t0).total_seconds())

        st_ota_rows = conn.execute(
            """
            SELECT campaign_id, device_id, state, ts_terima
            FROM ota_status_riwayat
            WHERE synthetic = 0 AND ts_terima >= %s AND ts_terima <= %s
            ORDER BY campaign_id ASC, device_id ASC, id ASC
            """,
            (awal, akhir),
        ).fetchall()
        dur_per_state: dict[str, list[float]] = {}
        grp_st: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in st_ota_rows:
            grp_st.setdefault((r["campaign_id"], r["device_id"]), []).append(r)
        for _k, lst in grp_st.items():
            for j in range(len(lst) - 1):
                t0 = _parse_iso_utc(lst[j]["ts_terima"])
                t1 = _parse_iso_utc(lst[j + 1]["ts_terima"])
                if t0 and t1 and t1 >= t0:
                    dur_per_state.setdefault(lst[j]["state"], []).append((t1 - t0).total_seconds())
        rerata_state_s = {k: round(float(np.mean(v)), 3) for k, v in sorted(dur_per_state.items()) if v}

        # 6. Pembandingan antarperangkat (Mann-Whitney U dua sisi pada co_ppm)
        devs_cmp = sorted(per_dev_co.keys())
        uji_antar: dict[str, Any] = {
            "uji": "Mann-Whitney U (dua sisi)",
            "hipotesis_nol": "Distribusi pembacaan konsentrasi CO (ppm) antara kedua perangkat yang menjalankan firmware berversi sama adalah identik (tidak terdapat pergeseran lokasi median).",
            "hipotesis_alternatif": "Distribusi pembacaan konsentrasi CO (ppm) antara kedua perangkat berbeda secara sistematis (dua sisi).",
            "jumlah_pembandingan": 0,
            "koreksi_pembandingan": "Tidak diperlukan koreksi multipel (m = 1 pembandingan terencana).",
            "p_value": 1.0,
            "ukuran_efek_r": 0.0,
            "ci95_bawah": 0.0,
            "ci95_atas": 0.0,
            "catatan_asumsi": "Uji Mann-Whitney U mengasumsikan kemandirian antarpengamatan, sedangkan deret waktu sensor gas memiliki autokorelasi serial; nilai p dapat terlalu optimistis sehingga dilaporkan sebagai indikator eksploratif bersama ukuran efek rank-biserial r.",
        }
        if len(devs_cmp) >= 2 and len(per_dev_co[devs_cmp[0]]) >= 2 and len(per_dev_co[devs_cmp[1]]) >= 2:
            x = np.array(per_dev_co[devs_cmp[0]], dtype=float)
            y = np.array(per_dev_co[devs_cmp[1]], dtype=float)
            res = stats.mannwhitneyu(x, y, alternative="two-sided")
            n1, n2 = len(x), len(y)
            r_rb = 1.0 - (2.0 * float(res.statistic)) / (n1 * n2)
            se_r = float(np.sqrt((1.0 / max(n1 + n2 - 3, 1))))
            uji_antar.update(
                {
                    "jumlah_pembandingan": 1,
                    "perangkat_a": devs_cmp[0],
                    "perangkat_b": devs_cmp[1],
                    "n_a": n1,
                    "n_b": n2,
                    "u_stat": round(float(res.statistic), 4),
                    "p_value": round(float(res.pvalue), 6),
                    "ukuran_efek_r": round(float(r_rb), 4),
                    "ci95_bawah": round(float(max(-1.0, r_rb - 1.96 * se_r)), 4),
                    "ci95_atas": round(float(min(1.0, r_rb + 1.96 * se_r)), 4),
                }
            )

        jumlah_perangkat = max(len(per_dev_ket), len(per_dev_co))
        return {
            "metadata": {
                "periode_awal": awal,
                "periode_akhir": akhir,
                "waktu_bangkit": waktu_bangkit or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "versi_pembangkit": VERSI_PEMBANGKIT,
                "jumlah_perangkat": jumlah_perangkat,
                "baris_dipakai": len(inf_rows),
                "baris_dikecualikan": int(baris_dikecualikan),
            },
            "penerimaan": {
                **cnt,
                "proporsi_penolakan": proporsi_tolak,
                "laju_penolakan_persen": laju_tolak,
                "per_perangkat": per_perangkat_penerimaan,
                "rincian_alasan_penolakan": rincian_tolak,
            },
            "ketersediaan": {
                "proporsi_daring": prop_daring,
                "episode_luring": ep_luring_total,
                "durasi_luring_total_detik": round(tot_off_s, 2),
                "per_perangkat": ringkas_ket_dev,
            },
            "inferensi_p3": {
                "co_ppm": _ringkasan_lima_angka(co_all),
                "methane_ppm": _ringkasan_lima_angka(ch4_all),
                "ethylene_ppm": _ringkasan_lima_angka(c2h4_all),
            },
            "latensi": lat_stat,
            "ota": {
                "total_kampanye": sum(ota_cnt.values()),
                "perangkat_sasaran": len(dev_sasaran),
                "confirmed": ota_cnt.get("CONFIRMED", 0),
                "failed": ota_cnt.get("FAILED", 0),
                "rolled_back": ota_cnt.get("ROLLED_BACK", 0),
                "rerata_durasi_kampanye_detik": round(float(np.mean(durasi_kampanye_s)), 2) if durasi_kampanye_s else 0.0,
                "rerata_durasi_per_keadaan_detik": rerata_state_s,
            },
            "pembandingan_antarperangkat": uji_antar,
        }
    finally:
        conn.close()


def main() -> int:
    _muat_dotenv()
    parser = argparse.ArgumentParser(description="Statistik otomatis laporan 5C (Neon PostgreSQL)")
    parser.add_argument("--dsn", "--db", dest="dsn", default=os.getenv("DATABASE_URL", ""))
    parser.add_argument("--masukan", required=True)
    parser.add_argument("--awal", required=True)
    parser.add_argument("--akhir", required=True)
    parser.add_argument("--keluar", required=True)
    parser.add_argument("--waktu-bangkit", default=None)
    args = parser.parse_args()

    try:
        stat = hitung_statistik(args.dsn, Path(args.masukan), args.awal, args.akhir, args.waktu_bangkit)
    except Exception as exc:
        print(f"[STATISTIK] Gagal: {exc}", file=sys.stderr)
        return 1
    out = Path(args.keluar)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(stat, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
