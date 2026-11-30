import openpyxl
import csv
import io
import os
import re
from database import get_db
from qr_service import generate_asset_qr, generate_room_qr

def parse_and_import_excel(file_stream, filename):
    """
    Mem-parse file Excel (.xlsx) atau CSV yang mendukung 2 varian format resmi:
    1. FORMAT DBR PER RUANGAN (DAFTAR BARANG RUANGAN BARANG MILIK OJK)
       - Memiliki blok berulang untuk tiap ruangan:
         'Nama Ruangan : Ruang Security', 'Kode Ruangan : 001201'
         Kolom: No | Kode Registrasi | Nama Barang | Merk/Tipe | Tahun Perolehan | Jumlah Barang | Penguasaan | Ket
         Diakhiri blok tanda tangan pejabat dan tanggal.
    2. FORMAT REKAPITULASI SATKER (DAFTAR REKAPITULASI BARANG SATUAN KERJA)
       - Satu tabel besar dengan kolom:
         KODE REGISTRASI | COSTCENTER | NAMA BARANG | MERK/TIPE | TAHUN PEROLEHAN | JUMLAH BARANG | SATUAN | KONDISI BARANG | LOKASI (GEDUNG, LANTAI, KODE RUANGAN, NAMA RUANGAN) | PENGUASAAN | KETERANGAN
    """
    rows_data = []

    if filename.lower().endswith('.csv'):
        content = file_stream.read()
        if isinstance(content, bytes):
            try:
                decoded = content.decode('utf-8-sig')
            except UnicodeDecodeError:
                decoded = content.decode('latin-1')
        else:
            decoded = content
        reader = csv.reader(io.StringIO(decoded))
        for r in reader:
            rows_data.append([str(c).strip() if c is not None else '' for c in r])
    else:
        wb = openpyxl.load_workbook(file_stream, data_only=True)
        sheet = wb.active
        for r in sheet.iter_rows(values_only=True):
            rows_data.append([str(c).strip() if c is not None else '' for c in r])

    # Deteksi Format 1 (DBR Per Ruangan) vs Format 2 (Rekapitulasi Satker)
    full_text_sample = " ".join([" ".join(r) for r in rows_data[:35]]).upper()
    is_dbr_room_format = "DAFTAR BARANG RUANGAN" in full_text_sample and ("NAMA RUANGAN" in full_text_sample or "KODE RUANGAN" in full_text_sample)

    if is_dbr_room_format:
        items_to_import, room_metadata = parse_dbr_room_blocks(rows_data)
    else:
        items_to_import, room_metadata = parse_recap_satker_table(rows_data)

    # Simpan ke Database
    conn = get_db()
    cursor = conn.cursor()

    imported_count = 0
    updated_count = 0
    rooms_created = 0

    existing_rooms = {r['code']: r['id'] for r in cursor.execute('SELECT id, code FROM rooms').fetchall()}

    for item in items_to_import:
        room_code = item['room_code']
        room_name = item['room_name'] or f"Ruangan {room_code}"
        
        # 1. Pastikan Ruangan Ada
        if room_code not in existing_rooms:
            meta = room_metadata.get(room_code, {})
            building = item.get('building') or meta.get('building') or 'Gedung Kantor OJK'
            floor = item.get('floor') or meta.get('floor') or 'Lantai ' + room_code[:2] if len(room_code) >= 2 and room_code[:2].isdigit() else 'Lantai Dasar'
            pic_name = meta.get('pic_name') or 'DOYOBA SIE PRATAMA'
            pic_nip = meta.get('pic_nip') or '01115'

            cursor.execute('''
                INSERT INTO rooms (code, name, building, floor, pic_name, pic_nip, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (room_code, room_name, building, floor, pic_name, pic_nip, f"Satker OJK ({item.get('penguasaan', 'OJK')})"))
            room_id = cursor.lastrowid
            existing_rooms[room_code] = room_id
            rooms_created += 1
            generate_room_qr(room_code, room_id)
        else:
            room_id = existing_rooms[room_code]

        # 2. Generate QR Code untuk Aset
        asset_code = item['asset_code']
        qr_path = generate_asset_qr(asset_code)

        # 3. Sanitasi Tahun & Kondisi
        try:
            year = int(float(str(item.get('acquisition_year', '2024')).strip() or '2024'))
        except Exception:
            year = 2024

        cond = item.get('condition', 'Baik')
        if 'RUSAK BERAT' in cond.upper():
            cond = 'Rusak Berat'
        elif 'RUSAK' in cond.upper():
            cond = 'Rusak Ringan'
        else:
            cond = 'Baik'

        cost_center = item.get('cost_center') or '7127010000 - Kantor OJK Prov. Sumsel'
        penguasaan = item.get('penguasaan') or 'OJK'
        notes = item.get('notes', '')

        # 4. Insert or Update Aset
        existing_asset = cursor.execute('SELECT id FROM assets WHERE asset_code = ?', (asset_code,)).fetchone()
        
        if existing_asset:
            cursor.execute('''
                UPDATE assets
                SET name = ?, room_id = ?, cost_center = ?, brand = ?,
                    acquisition_year = ?, unit = ?, condition = ?,
                    penguasaan = ?, notes = ?, qr_code_path = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (
                item['name'], room_id, cost_center, item.get('brand_model', '-'),
                year, item.get('unit', 'SA'), cond, penguasaan, notes,
                qr_path, existing_asset['id']
            ))
            updated_count += 1
        else:
            cursor.execute('''
                INSERT INTO assets (
                    asset_code, nup, name, room_id, cost_center, brand,
                    acquisition_year, acquisition_cost, quantity, unit,
                    condition, status, penguasaan, notes, qr_code_path
                ) VALUES (?, 1, ?, ?, ?, ?, ?, 0, 1, ?, ?, 'Digunakan', ?, ?, ?)
            ''', (
                asset_code, item['name'], room_id, cost_center, item.get('brand_model', '-'),
                year, item.get('unit', 'SA'), cond, penguasaan, notes, qr_path
            ))
            asset_id = cursor.lastrowid
            cursor.execute('''
                INSERT INTO asset_history (asset_id, to_room_id, new_condition, action_type, notes, recorded_by)
                VALUES (?, ?, ?, 'Import Excel DBR', 'Data barang diimpor dari file inventaris ruangan.', 'Import System')
            ''', (asset_id, room_id, cond))
            imported_count += 1

    conn.commit()
    conn.close()

    return {
        'total_rows': len(items_to_import),
        'imported': imported_count,
        'updated': updated_count,
        'rooms_created': rooms_created
    }


def parse_dbr_room_blocks(rows_data):
    """
    Parser khusus untuk FORMAT DBR PER RUANGAN (BARANG MILIK OJK):
    Membaca blok demi blok:
    - Nama Ruangan: ...
    - Kode Ruangan: ...
    - No | Kode Registrasi | Nama Barang | Merk/Tipe | Tahun Perolehan | Jumlah Barang | Penguasaan | Ket
    - ... data barang ...
    - Tanda tangan (Asisten Direktur, Analis Divisi, NIP)
    """
    items = []
    room_meta = {}

    current_room_code = None
    current_room_name = None
    current_satker = "7127010000 - Kantor OJK Prov. Sumsel"
    table_mode = False
    col_map = {}

    for row_idx, row in enumerate(rows_data):
        if not row:
            continue

        row_joined = " ".join([c for c in row if c]).strip()
        row_upper = row_joined.upper()

        # Deteksi awal blok baru: "DAFTAR BARANG RUANGAN"
        if "DAFTAR BARANG RUANGAN" in row_upper:
            table_mode = False
            col_map = {}
            continue

        # Ekstraksi Nama Ruangan & Kode Ruangan
        if "NAMA RUANGAN" in row_upper or "KODE RUANGAN" in row_upper:
            for cell_idx, cell in enumerate(row):
                cell_s = str(cell).strip()
                if "NAMA RUANGAN" in cell_s.upper():
                    # Jika ada titik dua di dalam sel yang sama
                    if ':' in cell_s:
                        val = cell_s.split(':', 1)[-1].strip()
                    else:
                        val = ''
                    # Jika nilai di sel berikutnya
                    if not val and cell_idx + 1 < len(row):
                        next_val = str(row[cell_idx + 1]).strip()
                        if next_val.startswith(':'):
                            next_val = next_val[1:].strip()
                        val = next_val
                    if val and val.upper() != 'NAMA RUANGAN':
                        current_room_name = val
                
                if "KODE RUANGAN" in cell_s.upper():
                    if ':' in cell_s:
                        val = cell_s.split(':', 1)[-1].strip()
                    else:
                        val = ''
                    if not val and cell_idx + 1 < len(row):
                        next_val = str(row[cell_idx + 1]).strip()
                        if next_val.startswith(':'):
                            next_val = next_val[1:].strip()
                        val = next_val
                    if val and val.upper() != 'KODE RUANGAN':
                        current_room_code = val

            if current_room_code and current_room_code.upper() != 'KODE RUANGAN':
                # Tentukan estimasi gedung & lantai dari kode ruangan (misal: 010101 -> Lantai 1)
                floor_name = 'Lantai Dasar'
                if len(current_room_code) >= 2 and current_room_code[:2].isdigit():
                    fl_num = int(current_room_code[:2])
                    floor_name = f"Lantai {fl_num}" if fl_num > 0 else "Lantai Dasar / Basement"

                room_meta[current_room_code] = {
                    'name': current_room_name or f"Ruang {current_room_code}",
                    'building': 'Gedung Kantor OJK',
                    'floor': floor_name,
                    'pic_name': 'DOYOBA SIE PRATAMA',
                    'pic_nip': '01115'
                }
            continue

        # Deteksi baris header tabel: No, Kode Registrasi, Nama Barang, ...
        if ("KODE REGISTRASI" in row_upper or "KODE BARANG" in row_upper) and "NAMA BARANG" in row_upper:
            table_mode = True
            col_map = {}
            for c_idx, cell in enumerate(row):
                c_clean = str(cell).upper().strip()
                if "KODE REGISTRASI" in c_clean or "KODE BARANG" in c_clean:
                    col_map['code'] = c_idx
                elif "NAMA BARANG" in c_clean:
                    col_map['name'] = c_idx
                elif "MERK" in c_clean:
                    col_map['brand'] = c_idx
                elif "TAHUN" in c_clean:
                    col_map['year'] = c_idx
                elif "JUMLAH" in c_clean:
                    col_map['qty'] = c_idx
                elif "PENGUASAAN" in c_clean:
                    col_map['penguasaan'] = c_idx
                elif "KET" in c_clean:
                    col_map['notes'] = c_idx
            continue

        # Deteksi akhir data barang / tanda tangan
        if any(term in row_upper for term in ["TIDAK DIBENARKAN MEMINDAHKAN", "PIMPINAN SATUAN KERJA", "ASISTEN DIREKTUR", "NIP."]):
            table_mode = False
            continue

        # Pembacaan Data Barang saat table_mode aktif
        if table_mode and current_room_code and col_map.get('code') is not None:
            code_val = row[col_map['code']].strip() if col_map['code'] < len(row) else ''
            name_val = row[col_map.get('name', 2)].strip() if col_map.get('name') < len(row) else ''

            if not code_val or not name_val:
                continue
            if "KODE REGISTRASI" in code_val.upper():
                continue

            def get_c(key, default=''):
                idx = col_map.get(key)
                if idx is not None and idx < len(row):
                    return row[idx].strip()
                return default

            item = {
                'asset_code': code_val,
                'name': name_val,
                'brand_model': get_c('brand', '-'),
                'acquisition_year': get_c('year', '2022'),
                'quantity': get_c('qty', '1'),
                'unit': 'SA',
                'condition': 'Baik',
                'room_code': current_room_code,
                'room_name': current_room_name or f"Ruang {current_room_code}",
                'cost_center': current_satker,
                'penguasaan': get_c('penguasaan', 'DLOG'),
                'notes': get_c('notes', '')
            }
            items.append(item)

    return items, room_meta


def parse_recap_satker_table(rows_data):
    """
    Parser untuk format tabel rekapitulasi satker biasa (single big table)
    """
    col_map = {}
    items = []
    room_meta = {}
    header_found = False

    for row_idx, row in enumerate(rows_data):
        if not row:
            continue
        row_str = [c.upper() for c in row]

        if any("KODE REGISTRASI" in c for c in row_str) or any("KODE BARANG" in c for c in row_str):
            header_found = True
            for idx, col_val in enumerate(row_str):
                if "KODE REGISTRASI" in col_val or "KODE BARANG" in col_val:
                    col_map['code'] = idx
                elif "COSTCENTER" in col_val or "COST CENTER" in col_val:
                    col_map['costcenter'] = idx
                elif "NAMA BARANG" in col_val:
                    col_map['name'] = idx
                elif "MERK" in col_val:
                    col_map['brand'] = idx
                elif "TAHUN" in col_val:
                    col_map['year'] = idx
                elif "JUMLAH" in col_val:
                    col_map['qty'] = idx
                elif "SATUAN" in col_val:
                    col_map['unit'] = idx
                elif "KONDISI" in col_val:
                    col_map['condition'] = idx
                elif "GEDUNG" in col_val:
                    col_map['building'] = idx
                elif "LANTAI" in col_val:
                    col_map['floor'] = idx
                elif "KODE RUANGAN" in col_val:
                    col_map['room_code'] = idx
                elif "NAMA RUANGAN" in col_val:
                    col_map['room_name'] = idx
                elif "PENGUASAAN" in col_val:
                    col_map['penguasaan'] = idx
                elif "KETERANGAN" in col_val:
                    col_map['notes'] = idx

            # Cek subheader baris berikutnya
            if row_idx + 1 < len(rows_data):
                next_row = [c.upper() for c in rows_data[row_idx + 1]]
                for idx, col_val in enumerate(next_row):
                    if "GEDUNG" in col_val and 'building' not in col_map:
                        col_map['building'] = idx
                    elif "LANTAI" in col_val and 'floor' not in col_map:
                        col_map['floor'] = idx
                    elif "KODE RUANGAN" in col_val and 'room_code' not in col_map:
                        col_map['room_code'] = idx
                    elif "NAMA RUANGAN" in col_val and 'room_name' not in col_map:
                        col_map['room_name'] = idx
            continue

        if header_found:
            if not row or len(row) <= max(col_map.values(), default=0):
                continue
            code_val = row[col_map.get('code', 1)].strip() if col_map.get('code') is not None else ''
            name_val = row[col_map.get('name', 3)].strip() if col_map.get('name') is not None else ''

            if any(term in "".join(row).lower() for term in ["mengetahui", "pemimpin satker", "penanggung jawab"]):
                continue
            if not code_val and not name_val:
                continue
            if "KODE REGISTRASI" in code_val.upper() or "KODE RUANGAN" in code_val.upper():
                continue

            def get_val(key, default=''):
                idx = col_map.get(key)
                if idx is not None and idx < len(row):
                    return row[idx].strip()
                return default

            r_code = get_val('room_code', 'R-001')
            r_name = get_val('room_name', f"Ruang {r_code}")
            bld = get_val('building', 'Gedung Kantor')
            flr = get_val('floor', 'Lantai 1')

            room_meta[r_code] = {
                'name': r_name,
                'building': bld,
                'floor': flr,
                'pic_name': 'Petugas Satker OJK',
                'pic_nip': '-'
            }

            item = {
                'asset_code': code_val,
                'cost_center': get_val('costcenter', '7127010000 - Kantor OJK Prov. Sumsel'),
                'name': name_val or 'Barang Inventaris',
                'brand_model': get_val('brand', '-'),
                'acquisition_year': get_val('year', '2024'),
                'quantity': get_val('qty', '1'),
                'unit': get_val('unit', 'SA'),
                'condition': get_val('condition', 'Baik'),
                'building': bld,
                'floor': flr,
                'room_code': r_code,
                'room_name': r_name,
                'penguasaan': get_val('penguasaan', 'KOPG'),
                'notes': get_val('notes', '')
            }
            items.append(item)

    return items, room_meta
