# Masukan: ../hasil/dat/ota_timeline.dat (kolom angka murni: 1=indeks_kampanye 2=t_mulai_s 3=t_selesai_s 4=kode_keadaan)
load "gnuplot/umum.gp"
set output "../hasil/gbr/ota_timeline.pdf"

set xlabel "Waktu sejak kampanye pertama dimulai (detik)"
set ylabel "Indeks kampanye OTA"
set yrange [-0.6:*]
set ytics 1
unset grid
set style fill solid 0.85 border lc rgb "#334155"

plot "../hasil/dat/ota_timeline.dat" using (($2+$3)/2):1:(($3-$2)/2):(0.32):4 with boxxyerror lc variable notitle
