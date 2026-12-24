# Masukan: ../hasil/dat/sebaran_lima_angka_P3.dat (kolom angka murni: 1=idx_gas 2=min 3=q1 4=median 5=q3 6=maks)
# Diagram kotak (boxplot 5-angka) untuk tugas regresi P3/D3 sesuai Tabel 12.1 Kelompok 3.
load "gnuplot/umum.gp"
set output "../hasil/gbr/sebaran_inferensi_P3.pdf"

set xlabel "Target konsentrasi gas P3/D3 (1=CO, 2=CH_4, 3=C_2H_4)"
set ylabel "Konsentrasi prediksi (ppm)"
set xrange [0.4:3.6]
set yrange [0:*]
set xtics ("1 (CO)" 1, "2 (CH_4)" 2, "3 (C_2H_4)" 3)
set boxwidth 0.36 absolute
set bars 1.5

plot "../hasil/dat/sebaran_lima_angka_P3.dat" using 1:3:2:6:5 with candlesticks fs pattern 2 border lc rgb "#265C91" lw 1.8 lc rgb "#265C91" title "Rentang Q1-Q3 & Min-Maks" whiskerbars 0.5, \
     "" using 1:4:4:4:4 with candlesticks lt -1 lw 2.6 lc rgb "#842020" title "Median (Q2)"
