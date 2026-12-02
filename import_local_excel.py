import os
import sys
import sqlite3
import openpyxl
from qr_service import generate_asset_qr, generate_room_qr

def import_local_excel(excel_path):
    if not os.path.isfile(excel_path):
        print(f"File tidak ditemukan: {excel_path}")
        return

    db_path = os.path.join(os.path.dirname(__file__), 'sim_aset.db')
    print(f"Menghubungkan langsung ke SQLite lokal: {db_path} (Tanpa Turso/Vercel)")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    print(f"Membuka file Excel: {excel_path} ...")
    wb = openpyxl.load_workbook(excel_path, data_only=True)
    sheet = wb.active

    # Baca header baris pertama
    header_row = [str(sheet.cell(row=1, column=col).value or '').strip() for col in range(1, sheet.max_column + 1)]
    col_idx = {h.lower(): i + 1 for i, h in enumerate(header_row)}

    # Muat master ruangan yang sudah ada
    existing_rooms = {r[1]: r[0] for r in cursor.execute('SELECT id, code FROM rooms').fetchall()}

    imported_count = 0
    updated_count = 0
    rooms_created = 0

    max_row = sheet.max_row
    print(f"Total baris pada Excel: {max_row - 1}")

    for row_num in range(2, max_row + 1):
        inv_no = sheet.cell(row=row_num, column=col_idx.get('inventory number', 1)).value
        if not inv_no:
            continue
        asset_code = str(inv_no).strip()

        sap_no = sheet.cell(row=row_num, column=col_idx.get('nomor aset', 2)).value
        sap_no = str(sap_no).strip() if sap_no is not None else ''

        loc = sheet.cell(row=row_num, column=col_idx.get('location', 4)).value or '2701A'
        room_code_val = sheet.cell(row=row_num, column=col_idx.get('room', 5)).value or '000000'
        room_code = str(room_code_val).strip()

        room_name_val = sheet.cell(row=row_num, column=col_idx.get('nama ruangan', 6)).value
        room_name = str(room_name_val).strip() if room_name_val else f"Ruang {room_code}"

        cost_center = str(sheet.cell(row=row_num, column=col_idx.get('resp. cost center', 7)).value or '7127010000').strip()
        kondisi_raw = str(sheet.cell(row=row_num, column=col_idx.get('kondisi barang', 9)).value or 'B').strip().upper()

        if kondisi_raw == 'RB':
            condition = 'Rusak Berat'
        elif kondisi_raw == 'RR':
            condition = 'Rusak Ringan'
        else:
            condition = 'Baik'

        tahun_val = sheet.cell(row=row_num, column=col_idx.get('tahun', 10)).value
        try:
            year = int(float(str(tahun_val).strip()))
        except Exception:
            year = 2024

        pengguna = str(sheet.cell(row=row_num, column=col_idx.get('pengguna', 12)).value or 'KOPG').strip()
        name = str(sheet.cell(row=row_num, column=col_idx.get('nama aset/sskel', 13)).value or 'Aset OJK').strip()

        desc1 = str(sheet.cell(row=row_num, column=col_idx.get('asset description line 1', 14)).value or '').strip()
        desc2 = str(sheet.cell(row=row_num, column=col_idx.get('asset description line 2', 15)).value or '').strip()
        main_text = str(sheet.cell(row=row_num, column=col_idx.get('asset main no.text', 16)).value or '').strip()

        brand_model = desc1 if desc1 else name
        notes_parts = [p for p in [desc2, main_text] if p and p != desc1]
        notes = " | ".join(notes_parts) if notes_parts else desc1

        # Pastikan Ruangan Tersedia
        if room_code not in existing_rooms:
            building = 'Gedung Kantor OJK' if '2701A' in str(loc) else 'Rumah Jabatan OJK'
            floor = f"Lantai {room_code[:2]}" if len(room_code) >= 2 and room_code[:2].isdigit() else 'Lantai Dasar'
            cursor.execute('''
                INSERT INTO rooms (code, name, building, floor, pic_name, pic_nip, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (room_code, room_name, building, floor, 'Petugas Inventaris KOPG', '00000', f'Lokasi {loc} - DBR'))
            room_id = cursor.lastrowid
            existing_rooms[room_code] = room_id
            rooms_created += 1
            generate_room_qr(room_code, room_id)
        else:
            room_id = existing_rooms[room_code]

        # Generate QR Code path
        qr_path = generate_asset_qr(asset_code)

        # Cek apakah aset sudah ada di DB
        existing_asset = cursor.execute('SELECT id FROM assets WHERE asset_code = ?', (asset_code,)).fetchone()
        if existing_asset:
            cursor.execute('''
                UPDATE assets
                SET sap_no = ?, name = ?, room_id = ?, cost_center = ?, brand = ?,
                    acquisition_year = ?, condition = ?, penguasaan = ?, notes = ?,
                    qr_code_path = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (
                sap_no, name, room_id, cost_center, brand_model,
                year, condition, pengguna, notes, qr_path, existing_asset[0]
            ))
            updated_count += 1
        else:
            cursor.execute('''
                INSERT INTO assets (
                    asset_code, sap_no, is_asset, nup, name, room_id, cost_center,
                    brand, acquisition_year, acquisition_cost, quantity, unit,
                    condition, status, penguasaan, notes, qr_code_path
                ) VALUES (?, ?, 1, 1, ?, ?, ?, ?, ?, 0, 1, 'SA', ?, 'Digunakan', ?, ?, ?)
            ''', (
                asset_code, sap_no, name, room_id, cost_center,
                brand_model, year, condition, pengguna, notes, qr_path
            ))
            asset_id = cursor.lastrowid
            cursor.execute('''
                INSERT INTO asset_history (asset_id, to_room_id, new_condition, action_type, notes, recorded_by)
                VALUES (?, ?, ?, 'Import Excel Lokal', 'Data diimpor ke database lokal.', 'Admin Logistik KOPG')
            ''', (asset_id, room_id, condition))
            imported_count += 1

        if (row_num - 1) % 500 == 0:
            print(f"Proses {row_num - 1}/{max_row - 1} baris...")

    conn.commit()
    conn.close()

    print("\n=== HASIL IMPORT LOKAL KE sim_aset.db ===")
    print(f"Total baris diproses : {max_row - 1}")
    print(f"Aset baru diimpor    : {imported_count}")
    print(f"Aset diperbarui      : {updated_count}")
    print(f"Ruangan baru dibuat  : {rooms_created}")

if __name__ == '__main__':
    excel_file = sys.argv[1] if len(sys.argv) > 1 else 'Data_aset_KOPG_test.xlsx'
    import_local_excel(excel_file)
