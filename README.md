# Sistem Informasi Digitalisasi DBR & Katalog Aset Berbasis QR Code (Python Web)

Aplikasi berbasis web menggunakan **Python Flask** dan generator **QR Code** untuk digitalisasi **Daftar Barang Ruangan (DBR)** serta **Katalog Aset & Inventaris**.

Dirancang khusus untuk mengoptimalkan efisiensi pengelolaan sarana prasarana, mempermudah stock opname, penelusuran fisik barang, dan pelaporan resmi BMN (Barang Milik Negara/Daerah/Instansi).

---

## 🚀 Fitur Unggulan

1. **Dashboard Eksekutif & Statistik Aset**
   - Ringkasan total aset, sebaran di ruangan DBR, status kondisi barang (Baik, Rusak Ringan, Rusak Berat), dan riwayat aktivitas mutasi terkini.

2. **Daftar Barang Ruangan (DBR) Digital**
   - Manajemen ruangan dan penanggung jawab (PIC) lengkap dengan NIP.
   - Setiap ruangan memiliki lembar DBR otomatis yang menampilkan seluruh aset di ruangan tersebut.
   - Fitur **Cetak Lembar DBR Resmi** siap tanda tangan pimpinan dan PIC ruangan.

3. **Katalog Aset & Inventaris Terpadu**
   - Pencatatan kode barang unik, NUP (Nomor Urut Pendaftaran), merk/tipe, nomor seri (S/N), tahun dan nilai perolehan.
   - Filter cepat berdasarkan ruangan, kondisi barang, dan pencarian kata kunci.

4. **Otomatisasi Generator & Pencetakan Label QR Code**
   - Setiap kali aset baru didaftarkan, sistem otomatis menghasilkan file QR Code beresolusi tinggi.
   - **Cetak Stiker Label Satuan (7.2 cm x 4.2 cm)** lengkap dengan nama instansi, kode aset, dan peringatan inventaris.
   - **Cetak Massal Format A4 Grid** untuk mempermudah pencetakan banyak label stiker sekaligus pada kertas stiker label.

5. **Kamera Scanner QR Code & Pencarian Instan**
   - Dukungan scan langsung via kamera smartphone/laptop (menggunakan library HTML5-QRCode).
   - Dukungan barcode scanner handheld USB untuk pencarian dan stock opname di lapangan.

6. **Pencatatan Mutasi Ruangan & Riwayat Audit (Asset Lifecycle)**
   - Form pemindahan barang antar-ruangan yang otomatis memperbarui lembar DBR ruangan lama dan ruangan baru.
   - Timeline audit lengkap dengan tanggal, nama petugas, kondisi barang sebelum dan sesudah mutasi, serta alasan mutasi.

---

## 🛠️ Persyaratan & Instalasi

### 1. Prasyarat
- Python 3.9+ (Sudah teruji pada Python 3.12)
- pip package manager

### 2. Instalasi Dependensi
```bash
pip install -r requirements.txt
```

Paket utama yang digunakan:
- `Flask`: Framework web ringan dan cepat
- `qrcode[pil]` & `Pillow`: Generator QR code dan manipulasi stiker label
- `openpyxl`: Modul export data Excel
- `reportlab`: Utilitas dokumen cetak

---

## 💻 Cara Menjalankan Aplikasi

1. **Inisialisasi Database & Contoh Data (Opsional):**
   ```bash
   python seed_data.py
   ```

2. **Jalankan Web Server:**
   ```bash
   python app.py
   ```

3. **Buka di Browser:**
   Akses `http://localhost:5000` melalui browser Chrome, Edge, Firefox, atau browser smartphone Anda.

---

## 📂 Struktur File Proyek

```text
c:\catalog-assets/
├── app.py                      # Controller utama Flask & routing
├── database.py                 # Skema & inisialisasi SQLite database
├── qr_service.py               # Generator file QR code & stiker
├── seed_data.py                # Script sampel data ruangan & aset
├── requirements.txt            # Daftar pustaka Python
├── static/
│   └── qrcodes/                # Tempat penyimpanan file gambar QR Code
└── templates/
    ├── base.html               # Layout induk Tailwind CSS & Phosphor Icons
    ├── dashboard.html          # Halaman ringkasan & statistik
    ├── dbr_list.html           # Daftar seluruh ruangan DBR
    ├── dbr_detail.html         # Lembar inventaris barang per ruangan
    ├── dbr_print.html          # Format cetak resmi formulir DBR
    ├── room_form.html          # Form tambah ruangan baru
    ├── asset_list.html         # Katalog seluruh aset & filter pencarian
    ├── asset_detail.html       # Rincian aset, QR code, & riwayat mutasi
    ├── asset_form.html         # Form pendaftaran aset baru
    ├── asset_edit.html         # Form edit data spesifikasi aset
    ├── asset_mutate.html       # Form pemindahan ruangan & perubahan kondisi
    ├── asset_label_single.html # Template cetak 1 stiker QR code
    ├── asset_labels_all.html   # Template cetak massal lembar stiker A4
    └── asset_scan.html         # Scanner QR Code kamera HTML5
```

---

## 📱 Panduan Alur Kerja di Lapangan (Stock Opname)

1. **Pendaftaran:** Admin menginput aset pada menu *Tambah Aset*, QR Code langsung otomatis terbentuk.
2. **Penempelan:** Buka *Cetak Stiker Label QR*, cetak menggunakan printer stiker/kertas HVS label, lalu tempelkan pada fisik barang.
3. **Pemeriksaan / Audit:** Saat audit ruangan, pengawas cukup membuka menu *Scan QR* dari smartphone dan mengarahkan kamera ke label barang. Halaman aset akan otomatis terbuka untuk verifikasi apakah barang tersebut berada di ruangan yang benar sesuai lembar DBR.
4. **Mutasi:** Jika barang dipindahkan ke ruangan lain, klik tombol *Mutasi Ruangan* agar lembar DBR kedua ruangan langsung tersinkronisasi.
