# umum.gp -- pengaturan bersama seluruh gambar laporan otomatis 5C.
set terminal pdfcairo enhanced font "Helvetica,10" size 12cm,8cm
set encoding utf8
set datafile separator whitespace
set datafile missing "NA"

set border 3 lw 1 lc rgb "#6E6E6E"
set xtics nomirror
set ytics nomirror
set grid ytics lc rgb "#D6DBE1" lw 1 lt 1
set key top left reverse Left samplen 2 spacing 1.2

# Deret dibedakan oleh warna DAN jenis garis/penanda agar terbaca di cetakan hitam-putih.
set style line 1 lc rgb "#265C91" lw 2 pt 7 ps 0.7 dt 1
set style line 2 lc rgb "#964B00" lw 2 pt 5 ps 0.7 dt 2
set style line 3 lc rgb "#185636" lw 2 pt 9 ps 0.8 dt 4
set style line 4 lc rgb "#462D6E" lw 2 pt 11 ps 0.8 dt 5
set style line 9 lc rgb "#842020" lw 1.5 dt 3
