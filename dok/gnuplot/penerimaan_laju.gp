# Masukan: ../hasil/dat/penerimaan_laju.dat (kolom angka murni: 1=indeks 2=diterima 3=ditolak 4=duplikat)
load "gnuplot/umum.gp"
set output "../hasil/gbr/penerimaan_laju.pdf"

set xlabel "Indeks jendela waktu (jam UTC)"
set ylabel "Jumlah pesan (pesan/jam)"
set yrange [0:*]
set xtics 1

plot "../hasil/dat/penerimaan_laju.dat" using 1:2 ls 1 with linespoints title "Diterima", \
     "" using 1:3 ls 9 with linespoints title "Ditolak (surat mati)", \
     "" using 1:4 ls 2 with linespoints title "Duplikat dibuang"
