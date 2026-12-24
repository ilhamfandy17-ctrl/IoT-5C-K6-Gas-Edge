#!/usr/bin/env bash
# Satu perintah untuk seluruh rantai laporan otomatis Kelas 5C (Bagian 12 & Lampiran D.4).
# Pemakaian: ./jalankan.sh <awal> <akhir> [waktu_bangkit_tetap]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PY_BIN="${IOT5_PYTHON:-/Users/moreno/miniconda3/envs/datamining/bin/python}"

AWAL="${1:?periode awal wajib diisi, mis. 2026-01-01T00:00:00Z}"
AKHIR="${2:?periode akhir wajib diisi, mis. 2027-12-31T23:59:59Z}"
WAKTU_TETAP="${3:-}"

KERJA="$(mktemp -d)"
trap 'rm -rf "$KERJA"' EXIT

mkdir -p "$ROOT_DIR/hasil/dat" "$ROOT_DIR/hasil/gbr"

cd "$SCRIPT_DIR"

# 1 & 2. Kueri & Agregasi -> hasil/dat/*.dat (dan sinkronkan ke dok/dat/*.dat)
"$PY_BIN" tools/agregasi.py --awal "$AWAL" --akhir "$AKHIR" --keluar "$ROOT_DIR/hasil/dat"

# 3. Statistik -> hasil/stat.json + .sha256
if [ -n "$WAKTU_TETAP" ]; then
  "$PY_BIN" tools/statistik.py --masukan "$ROOT_DIR/hasil/dat" --awal "$AWAL" --akhir "$AKHIR" --keluar "$ROOT_DIR/hasil/stat.json" --waktu-bangkit "$WAKTU_TETAP"
else
  "$PY_BIN" tools/statistik.py --masukan "$ROOT_DIR/hasil/dat" --awal "$AWAL" --akhir "$AKHIR" --keluar "$ROOT_DIR/hasil/stat.json"
fi
(cd "$ROOT_DIR/hasil" && shasum -a 256 stat.json > stat.json.sha256)

# 4. Gnuplot -> hasil/gbr/*.pdf
for gp in gnuplot/penerimaan_laju.gp gnuplot/ketersediaan_perangkat.gp gnuplot/sebaran_inferensi_P3.gp gnuplot/latensi_cdf.gp gnuplot/ota_timeline.gp; do
  gnuplot "$gp"
done

# Salin pasangan .dat, .gp, dan .pdf ke dok/ agar struktur Bagian 15.1.2 juga terpenuhi utuh
mkdir -p "$ROOT_DIR/dok/dat" "$ROOT_DIR/dok/gnuplot" "$ROOT_DIR/dok/gbr"
cp "$ROOT_DIR/hasil/dat/"*.dat "$ROOT_DIR/dok/dat/"
cp "$SCRIPT_DIR/gnuplot/"*.gp "$ROOT_DIR/dok/gnuplot/"
cp "$ROOT_DIR/hasil/gbr/"*.pdf "$ROOT_DIR/dok/gbr/"

# 5. Bangkitkan nilai.tex
"$PY_BIN" tools/bangkit_nilai.py --stat "$ROOT_DIR/hasil/stat.json" --keluar "$SCRIPT_DIR/nilai.tex"

# 6. pdflatex TANPA shell-escape, DENGAN batas waktu 120s & direktori kerja terpisah (T-SEC-03, Listing D.8)
jalankan_dengan_timeout() {
  local batas="$1"
  shift
  if command -v timeout >/dev/null 2>&1; then
    timeout "$batas" "$@"
  elif command -v gtimeout >/dev/null 2>&1; then
    gtimeout "$batas" "$@"
  else
    "$PY_BIN" - "$batas" "$@" <<'PYEOF'
import subprocess, sys
batas_s = int(sys.argv[1])
cmd = sys.argv[2:]
sys.exit(subprocess.run(cmd, timeout=batas_s).returncode)
PYEOF
  fi
}

for _ in 1 2; do
  TEXINPUTS="$SCRIPT_DIR:$SCRIPT_DIR/templat:" jalankan_dengan_timeout 120 pdflatex -interaction=nonstopmode -no-shell-escape -output-directory "$KERJA" "$SCRIPT_DIR/templat/laporan.tex" >"$KERJA/pdflatex.log" || { tail -n 30 "$KERJA/pdflatex.log"; exit 1; }
done

TGL="$(date -u +%Y%m%d)"
OUT_PDF="$ROOT_DIR/hasil/laporan_${TGL}.pdf"
cp "$KERJA/laporan.pdf" "$OUT_PDF"
(cd "$ROOT_DIR/hasil" && shasum -a 256 "laporan_${TGL}.pdf" > "laporan_${TGL}.pdf.sha256")
echo "Selesai: $OUT_PDF (berkas perantara di hasil/dat dan hasil/stat.json disimpan)."
