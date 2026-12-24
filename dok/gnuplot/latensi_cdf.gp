# Masukan: ../hasil/dat/latensi_cdf.dat (kolom angka murni: 1=latensi_e2e_ms 2=proporsi_kumulatif)
load "gnuplot/umum.gp"
set output "../hasil/gbr/latensi_cdf.pdf"

set xlabel "Kelatenan ujung ke ujung (ms)"
set ylabel "Proporsi kumulatif (rasio 0-1)"
set yrange [0:1.05]
set xrange [0:*]
set key bottom right

plot "../hasil/dat/latensi_cdf.dat" using 1:2 ls 1 with steps title "CDF empiris kelatenan"
