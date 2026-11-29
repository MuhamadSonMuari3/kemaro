from database import get_db, init_db
from qr_service import generate_asset_qr

def populate_sample_assets():
    init_db()
    conn = get_db()
    cursor = conn.cursor()

    # Periksa apakah sudah ada data aset
    cursor.execute('SELECT COUNT(*) FROM assets')
    if cursor.fetchone()[0] > 0:
        print("Data aset sudah ada, melewati seed.")
        conn.close()
        return

    sample_assets = [
        # (asset_code, nup, name, cat_code, room_code, brand, model, sn, year, cost, condition, notes)
        ('AST-ELK-2024-0001', 1, 'Laptop ThinkPad T14 Gen 4', 'ELK', 'R-301', 'Lenovo', 'Core i7-1365U 16GB 512GB SSD', 'PF-498A19', 2024, 21500000, 'Baik', 'Inventaris kerja operasional Bagian Umum'),
        ('AST-ELK-2023-0002', 1, 'Proyektor Laser Full HD', 'ELK', 'R-101', 'Epson', 'EB-L520U 5200 Lumens', 'EP-902341', 2023, 18200000, 'Baik', 'Terpasang di ceiling Ruang Rapat Graha'),
        ('AST-ELK-2024-0003', 1, 'PC All-in-One Workstation', 'ELK', 'R-201', 'HP', 'Pavilion 27-ca1001d', 'HP-887102', 2024, 16000000, 'Baik', 'PC Praktikum Lab Komputer No. 01'),
        ('AST-ELK-2024-0004', 2, 'PC All-in-One Workstation', 'ELK', 'R-201', 'HP', 'Pavilion 27-ca1001d', 'HP-887103', 2024, 16000000, 'Baik', 'PC Praktikum Lab Komputer No. 02'),
        ('AST-MBR-2022-0005', 1, 'Meja Rapat Konferensi Kayu Jati', 'MBR', 'R-101', 'Informa Business', 'Custom Solid Oval 20 Seat', 'INF-OVAL-20', 2022, 28000000, 'Baik', 'Meja bundar konferensi oval ruang rapat utama'),
        ('AST-MBR-2023-0006', 1, 'Kursi Ergonomis High-Back Mesh', 'MBR', 'R-301', 'Ergohuman', 'Fit Pro Mesh Black', 'ERGO-8812', 2023, 4200000, 'Baik', 'Kursi kerja staf analis kepegawaian'),
        ('AST-AC-2021-0007', 1, 'AC Split 2 PK Inverter', 'AC-HVAC', 'R-101', 'Daikin', 'FTKQ50UVM4', 'DK-992381A', 2021, 9800000, 'Rusak Ringan', 'Perlu servis rutin & isi freon berkala'),
        ('AST-ELK-2022-0008', 1, 'Printer Laser Multifungsi Network', 'ELK', 'R-301', 'Canon', 'imageRUNNER 2206N', 'CN-551982', 2022, 14500000, 'Baik', 'Printer fotokopi & scanner jaringan bersama')
    ]

    for item in sample_assets:
        code, nup, name, cat_code, room_code, brand, model, sn, year, cost, cond, notes = item
        
        # Ambil category_id & room_id
        cursor.execute('SELECT id FROM categories WHERE code = ?', (cat_code,))
        cat_row = cursor.fetchone()
        cat_id = cat_row[0] if cat_row else None

        cursor.execute('SELECT id FROM rooms WHERE code = ?', (room_code,))
        room_row = cursor.fetchone()
        room_id = room_row[0] if room_row else None

        # Generate QR
        qr_path = generate_asset_qr(code)

        cursor.execute('''
            INSERT INTO assets (
                asset_code, nup, name, category_id, room_id, brand, model,
                serial_number, acquisition_year, acquisition_cost, condition,
                notes, qr_code_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (code, nup, name, cat_id, room_id, brand, model, sn, year, cost, cond, notes, qr_path))
        
        asset_id = cursor.lastrowid
        cursor.execute('''
            INSERT INTO asset_history (asset_id, to_room_id, new_condition, action_type, notes, recorded_by)
            VALUES (?, ?, ?, 'Pendaftaran Aset', 'Inisialisasi sistem katalog aset & DBR.', 'Sistem')
        ''', (asset_id, room_id, cond))

    conn.commit()
    conn.close()
    print("Sample data aset dan QR code berhasil dibuat.")

if __name__ == '__main__':
    populate_sample_assets()
