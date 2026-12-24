#!/usr/bin/env python3
"""Tahap 5 Rantai Laporan Otomatis: Membangkitkan nilai.tex dari hasil/stat.json.

Seluruh string dinetralkan dari karakter khusus LaTeX (Bagian 11.5 & T-SEC-01).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

MAP_ESCAPE_LATEX = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def escape_latex(teks: object) -> str:
    s = str(teks)
    return "".join(MAP_ESCAPE_LATEX.get(ch, ch) for ch in s)


def bangkit_nilai_tex(path_stat: Path, path_keluar: Path) -> None:
    raw = path_stat.read_bytes()
    sha_stat = hashlib.sha256(raw).hexdigest()
    d = json.loads(raw.decode("utf-8"))

    m = d["metadata"]
    p = d["penerimaan"]
    k = d["ketersediaan"]
    inf = d["inferensi_p3"]
    lat = d["latensi"]
    ota = d["ota"]
    uji = d["pembandingan_antarperangkat"]

    co = inf["co_ppm"]
    ch4 = inf["methane_ppm"]
    c2h4 = inf["ethylene_ppm"]
    dur_st = ota.get("rerata_durasi_per_keadaan_detik", {})
    ringkas_state = ", ".join(f"{escape_latex(st)}={float(val):.1f} s" for st, val in dur_st.items()) or "-"

    baris = [
        "% DIBANGKITKAN OLEH tools/bangkit_nilai.py -- JANGAN DIEDIT MANUAL.",
        f"% sumber : {escape_latex(path_stat.name)}",
        f"% sha256 : {sha_stat}",
        f"\\newcommand{{\\periodeAwal}}{{{escape_latex(m['periode_awal'])}}}",
        f"\\newcommand{{\\periodeAkhir}}{{{escape_latex(m['periode_akhir'])}}}",
        f"\\newcommand{{\\waktuBangkit}}{{{escape_latex(m['waktu_bangkit'])}}}",
        f"\\newcommand{{\\versiPembangkit}}{{{escape_latex(m['versi_pembangkit'])}}}",
        f"\\newcommand{{\\jumlahPerangkat}}{{{int(m['jumlah_perangkat'])}}}",
        f"\\newcommand{{\\barisDipakai}}{{{int(m['baris_dipakai'])}}}",
        f"\\newcommand{{\\barisDikecualikan}}{{{int(m['baris_dikecualikan'])}}}",
        f"\\newcommand{{\\hashStat}}{{{sha_stat}}}",
        f"\\newcommand{{\\hashStatPendek}}{{{sha_stat[:16]}}}",
        f"\\newcommand{{\\pesanDiterima}}{{{int(p['diterima'])}}}",
        f"\\newcommand{{\\pesanDitolak}}{{{int(p['ditolak'])}}}",
        f"\\newcommand{{\\pesanDuplikat}}{{{int(p['duplikat'])}}}",
        f"\\newcommand{{\\proporsiPenolakan}}{{{float(p.get('proporsi_penolakan', 0.0)):.4f}}}",
        f"\\newcommand{{\\lajuPenolakan}}{{{float(p['laju_penolakan_persen']):.2f}}}",
        f"\\newcommand{{\\proporsiDaring}}{{{float(k['proporsi_daring']):.4f}}}",
        f"\\newcommand{{\\episodeLuring}}{{{int(k['episode_luring'])}}}",
        f"\\newcommand{{\\durasiLuringTotalDetik}}{{{float(k.get('durasi_luring_total_detik', 0.0)):.1f}}}",
        f"\\newcommand{{\\coMin}}{{{float(co['min']):.2f}}}",
        f"\\newcommand{{\\coQSatu}}{{{float(co['q1']):.2f}}}",
        f"\\newcommand{{\\coMedian}}{{{float(co['median']):.2f}}}",
        f"\\newcommand{{\\coQTiga}}{{{float(co['q3']):.2f}}}",
        f"\\newcommand{{\\coMaks}}{{{float(co['maks']):.2f}}}",
        f"\\newcommand{{\\coIqr}}{{{float(co.get('iqr', 0.0)):.2f}}}",
        f"\\newcommand{{\\chEmpatMin}}{{{float(ch4['min']):.2f}}}",
        f"\\newcommand{{\\chEmpatQSatu}}{{{float(ch4['q1']):.2f}}}",
        f"\\newcommand{{\\chEmpatMedian}}{{{float(ch4['median']):.2f}}}",
        f"\\newcommand{{\\chEmpatQTiga}}{{{float(ch4['q3']):.2f}}}",
        f"\\newcommand{{\\chEmpatMaks}}{{{float(ch4['maks']):.2f}}}",
        f"\\newcommand{{\\chEmpatIqr}}{{{float(ch4.get('iqr', 0.0)):.2f}}}",
        f"\\newcommand{{\\cDuaHEmpatMin}}{{{float(c2h4['min']):.2f}}}",
        f"\\newcommand{{\\cDuaHEmpatQSatu}}{{{float(c2h4['q1']):.2f}}}",
        f"\\newcommand{{\\cDuaHEmpatMedian}}{{{float(c2h4['median']):.2f}}}",
        f"\\newcommand{{\\cDuaHEmpatQTiga}}{{{float(c2h4['q3']):.2f}}}",
        f"\\newcommand{{\\cDuaHEmpatMaks}}{{{float(c2h4['maks']):.2f}}}",
        f"\\newcommand{{\\cDuaHEmpatIqr}}{{{float(c2h4.get('iqr', 0.0)):.2f}}}",
        f"\\newcommand{{\\latensiMedian}}{{{float(lat['median_ms']):.2f}}}",
        f"\\newcommand{{\\latensiPsembilanlima}}{{{float(lat['p95_ms']):.2f}}}",
        f"\\newcommand{{\\latensiMaks}}{{{float(lat['maks_ms']):.2f}}}",
        f"\\newcommand{{\\latensiInfPapanMedian}}{{{float(lat.get('inferensi_papan_median_ms', 0.0)):.3f}}}",
        f"\\newcommand{{\\kampanyeOtaTotal}}{{{int(ota['total_kampanye'])}}}",
        f"\\newcommand{{\\kampanyeOtaSasaran}}{{{int(ota.get('perangkat_sasaran', 0))}}}",
        f"\\newcommand{{\\kampanyeOtaBerhasil}}{{{int(ota['confirmed'])}}}",
        f"\\newcommand{{\\kampanyeOtaGagal}}{{{int(ota['failed'])}}}",
        f"\\newcommand{{\\kampanyeOtaRollback}}{{{int(ota['rolled_back'])}}}",
        f"\\newcommand{{\\kampanyeOtaDurasiRerata}}{{{float(ota.get('rerata_durasi_kampanye_detik', 0.0)):.1f}}}",
        f"\\newcommand{{\\kampanyeOtaDurasiPerState}}{{{ringkas_state}}}",
        f"\\newcommand{{\\ujiJumlahPembandingan}}{{{int(uji['jumlah_pembandingan'])}}}",
        f"\\newcommand{{\\ujiPerangkatA}}{{{escape_latex(uji.get('perangkat_a', '-'))}}}",
        f"\\newcommand{{\\ujiPerangkatB}}{{{escape_latex(uji.get('perangkat_b', '-'))}}}",
        f"\\newcommand{{\\ujiStatU}}{{{float(uji.get('u_stat', 0.0)):.2f}}}",
        f"\\newcommand{{\\ujiPValue}}{{{float(uji['p_value']):.6f}}}",
        f"\\newcommand{{\\ujiUkuranEfek}}{{{float(uji['ukuran_efek_r']):.4f}}}",
        f"\\newcommand{{\\ujiCiBawah}}{{{float(uji['ci95_bawah']):.4f}}}",
        f"\\newcommand{{\\ujiCiAtas}}{{{float(uji['ci95_atas']):.4f}}}",
    ]
    path_keluar.parent.mkdir(parents=True, exist_ok=True)
    path_keluar.write_text("\n".join(baris) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bangkitkan nilai.tex dari stat.json")
    parser.add_argument("--stat", required=True)
    parser.add_argument("--keluar", required=True)
    args = parser.parse_args()
    bangkit_nilai_tex(Path(args.stat), Path(args.keluar))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
