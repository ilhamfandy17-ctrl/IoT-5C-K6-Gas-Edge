# Masukan: ../hasil/dat/ketersediaan_perangkat.dat (kolom angka murni: 1=indeks_perangkat 2=proporsi_daring 3=episode_luring)
load "gnuplot/umum.gp"
set output "../hasil/gbr/ketersediaan_perangkat.pdf"

set xlabel "Indeks perangkat terdaftar"
set ylabel "Proporsi waktu daring (rasio 0-1)"
set xrange [0.3:*]
set yrange [0:1.10]
set xtics 1
set boxwidth 0.45 absolute

plot "../hasil/dat/ketersediaan_perangkat.dat" using 1:2 with boxes fs pattern 1 border lc rgb "#265C91" lc rgb "#265C91" title "Proporsi waktu daring"
