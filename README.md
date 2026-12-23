# Clipper

Aplikasi Windows untuk mengubah satu video panjang, misalnya podcast, menjadi banyak klip vertikal 9:16. Transkrip, caption, potong jeda, kamera yang mengikuti pembicara, SFX, dan zoom semuanya dikerjakan di laptop sendiri.

## Yang dibutuhkan

- Windows 10 atau 11, 64-bit
- Python 3.12 atau 3.13
- Microsoft Edge atau Google Chrome
- Ruang kosong sekitar 5 GB
- Internet untuk instalasi dan transkrip pertama
- GPU NVIDIA disarankan, tapi tidak wajib. Tanpa GPU, transkrip lebih lama dan memakai model Whisper yang lebih kecil.

## Cara instal

1. Kalau Python belum ada, buka Command Prompt lalu jalankan:

   ```
   winget install Python.Python.3.13
   ```

2. Di halaman ini, klik **Code**, lalu **Download ZIP**.
3. Klik kanan file ZIP-nya, pilih **Extract All**. Jangan menjalankan aplikasinya dari dalam ZIP.
4. Buka folder hasil ekstraknya, lalu klik dua kali `INSTAL.bat`. Tunggu sampai muncul "Selesai".
5. Klik dua kali `BUKA CLIPPER.bat`. Jendela hitam yang ikut terbuka jangan ditutup selama dipakai.

Kalau Windows menampilkan "Windows protected your PC", klik **More info**, lalu **Run anyway**. Peringatan itu muncul karena filenya diunduh dari internet dan tidak ditandatangani.

`INSTAL.bat` cukup dijalankan sekali. Jalankan lagi hanya kalau foldernya dipindah: hapus folder `.venv` dulu, baru instal ulang.

## Cara pakai

1. Pilih video panjang, lalu klik **Buat klip**. Transkrip pertama mengunduh model Whisper, sekitar 1,6 GB dengan GPU NVIDIA dan sekitar 0,5 GB tanpa GPU.
2. Pilih klip dan gaya captionnya. Klik kata untuk membetulkan ejaan, atau tekan bintangnya untuk menekankan kata itu.
3. Klik **Putar pratinjau** untuk melihat SFX dan zoom.
4. Ekspor. Hasilnya ada di folder `Hasil Aplikasi`, di sebelah folder aplikasi ini.

Petunjuk lain ada di `BACA DULU.txt`.

## Privasi

Video diproses di laptop dan tidak diunggah. Satu pengecualian: kalau kamu memilih **Claude** sebagai pemilih klip (pilihan ini hanya muncul kalau Claude Code terpasang), transkripnya dikirim ke Claude.

## Kalau ada masalah

- **"Python 3.12 atau 3.13 belum ada"**: jalankan perintah `winget` di atas, lalu buka `INSTAL.bat` lagi.
- **Tertulis "di CPU, ini lebih lama"**: GPU NVIDIA tidak terpakai. Transkrip tetap jadi, hanya lebih lambat. Coba perbarui driver NVIDIA.
- **Instalasi berhenti**: foto pesan di jendela hitam, lalu kirim ke yang memberimu aplikasi ini.

## Lisensi pihak ketiga

Font di folder `font` memakai SIL Open Font License (lihat `font/lisensi`). Model deteksi wajah YuNet memakai lisensi MIT (lihat `app/model/LISENSI-yunet.txt`).
