import os
import base64
import hashlib
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response, session, send_from_directory, send_file
from database import get_db, init_db
from qr_service import generate_asset_qr, build_asset_qr_image, build_room_qr_image
from import_service import parse_and_import_excel

app = Flask(__name__)
app.secret_key = 'kemaro_ojk_secret_key_super_secure_2026'

# Pastikan database terinisialisasi
init_db()

@app.context_processor
def inject_globals():
    return {
        'today_date': datetime.now().strftime('%d %B %Y'),
        'current_user': session.get('user')
    }

# Decorator proteksi login
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            flash('Silakan login terlebih dahulu untuk mengakses sistem KEMARO.', 'warning')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

# Middleware Proteksi Login Global: Seluruh halaman wajib login kecuali login & static assets
@app.before_request
def require_login_globally():
    # Daftar endpoint publik yang tidak memerlukan login
    public_endpoints = ['login', 'static', 'serve_dynamic_qrcode']
    
    if request.endpoint and request.endpoint not in public_endpoints:
        if 'user' not in session:
            # Jika user belum login, alihkan langsung ke halaman login
            return redirect(url_for('login', next=request.url))

# Endpoint untuk melayani QR Code secara on-the-fly di memory (kompatibel dengan Vercel Serverless) atau dari static local
@app.route('/static/qrcodes/<path:filename>')
def serve_dynamic_qrcode(filename):
    local_dir = os.path.join(app.root_path, 'static', 'qrcodes')
    if os.path.exists(os.path.join(local_dir, filename)):
        return send_from_directory(local_dir, filename)

    conn = get_db()
    try:
        if filename.startswith('room_') and filename.endswith('.png'):
            room_code = filename[5:-4]
            room = conn.execute('SELECT id FROM rooms WHERE code = ?', (room_code,)).fetchone()
            if room:
                buf = build_room_qr_image(room_code, room['id'])
                return send_file(buf, mimetype='image/png')
        elif filename.startswith('qr_') and filename.endswith('.png'):
            asset = conn.execute(
                'SELECT asset_code FROM assets WHERE qr_code_path = ?',
                (f"qrcodes/{filename}",)
            ).fetchone()
            if asset:
                buf = build_asset_qr_image(asset['asset_code'])
                return send_file(buf, mimetype='image/png')
    finally:
        conn.close()

    return send_from_directory(local_dir, filename)

# ----------------- 0. AUTENTIKASI (LOGIN & LOGOUT) -----------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        if not username or not password:
            flash('Username dan password wajib diisi.', 'danger')
            return render_template('login.html')

        pwd_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()

        conn = get_db()
        cursor = conn.cursor()
        user = cursor.execute('''
            SELECT id, username, fullname, nip, role, is_active
            FROM users
            WHERE username = ? AND password_hash = ?
        ''', (username, pwd_hash)).fetchone()

        if user:
            if not user['is_active']:
                conn.close()
                flash('Akun ini sedang dinonaktifkan. Hubungi Administrator.', 'danger')
                return render_template('login.html')

            # Update waktu last login
            cursor.execute('UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?', (user['id'],))
            conn.commit()
            conn.close()

            # Simpan session
            session['user'] = {
                'id': user['id'],
                'username': user['username'],
                'fullname': user['fullname'],
                'nip': user['nip'],
                'role': user['role']
            }

            flash(f'Selamat datang kembali, {user["fullname"]}!', 'success')
            next_url = request.args.get('next')
            return redirect(next_url or url_for('dashboard'))
        else:
            conn.close()
            flash('Username atau password salah. Silakan coba lagi.', 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user', None)
    flash('Anda telah berhasil keluar (logout) dari sistem.', 'info')
    return redirect(url_for('login'))

# ----------------- 1. DASHBOARD -----------------
@app.route('/')
def dashboard():
    # Menampilkan tampilan dashboard simpel sesuai desain 4 kotak
    return render_template('dashboard_simple.html')

@app.route('/dashboard/stats')
def dashboard_stats():
    conn = get_db()
    cursor = conn.cursor()

    # Statistik total
    total_assets = cursor.execute('SELECT COUNT(*) FROM assets').fetchone()[0]
    total_rooms = cursor.execute('SELECT COUNT(*) FROM rooms').fetchone()[0]
    good_condition = cursor.execute("SELECT COUNT(*) FROM assets WHERE condition = 'Baik'").fetchone()[0]
    broken_condition = cursor.execute("SELECT COUNT(*) FROM assets WHERE condition != 'Baik'").fetchone()[0]

    # Ruangan & jumlah item
    rooms = cursor.execute('''
        SELECT r.*, COUNT(a.id) as total_items
        FROM rooms r
        LEFT JOIN assets a ON r.id = a.room_id
        GROUP BY r.id
        ORDER BY r.code ASC
        LIMIT 6
    ''').fetchall()

    # Aset terbaru
    recent_assets = cursor.execute('''
        SELECT a.*, r.name as room_name, r.code as room_code
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        ORDER BY a.id DESC
        LIMIT 5
    ''').fetchall()

    # Riwayat mutasi/audit terbaru
    recent_history = cursor.execute('''
        SELECT h.*, a.name as asset_name, a.asset_code
        FROM asset_history h
        JOIN assets a ON h.asset_id = a.id
        ORDER BY h.id DESC
        LIMIT 5
    ''').fetchall()

    conn.close()

    stats = {
        'total_assets': total_assets,
        'total_rooms': total_rooms,
        'good_condition': good_condition,
        'broken_condition': broken_condition
    }

    return render_template('dashboard.html', stats=stats, rooms=rooms, recent_assets=recent_assets, recent_history=recent_history)

@app.route('/katalog-foto')
def katalog_foto():
    query_q = request.args.get('q', '').strip()
    query_room = request.args.get('room_id', '').strip()

    sql = '''
        SELECT a.*, r.name as room_name, r.code as room_code, c.name as category_name
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        LEFT JOIN categories c ON a.category_id = c.id
        WHERE 1=1
    '''
    params = []
    if query_q:
        sql += " AND (a.name LIKE ? OR a.asset_code LIKE ? OR a.brand LIKE ?)"
        wild = f"%{query_q}%"
        params.extend([wild, wild, wild])
    if query_room:
        sql += " AND a.room_id = ?"
        params.append(query_room)

    sql += " ORDER BY a.id DESC"

    conn = get_db()
    cursor = conn.cursor()
    assets = cursor.execute(sql, params).fetchall()
    rooms = cursor.execute('SELECT id, code, name FROM rooms ORDER BY code ASC').fetchall()
    conn.close()
    return render_template('katalog_foto.html', assets=assets, rooms=rooms)

@app.route('/qr-ruangan')
def qr_ruangan():
    conn = get_db()
    cursor = conn.cursor()
    rooms = cursor.execute('''
        SELECT r.*, COUNT(a.id) as total_items
        FROM rooms r
        LEFT JOIN assets a ON r.id = a.room_id
        GROUP BY r.id
        ORDER BY r.code ASC
    ''').fetchall()
    conn.close()
    return render_template('qr_ruangan.html', rooms=rooms)



# ----------------- 2. DAFTAR BARANG RUANGAN (DBR) -----------------
@app.route('/dbr')
def dbr_list():
    conn = get_db()
    cursor = conn.cursor()
    rooms = cursor.execute('''
        SELECT r.*, COUNT(a.id) as total_items
        FROM rooms r
        LEFT JOIN assets a ON r.id = a.room_id
        GROUP BY r.id
        ORDER BY r.code ASC
    ''').fetchall()
    conn.close()
    return render_template('dbr_list.html', rooms=rooms)

@app.route('/dbr/<int:room_id>')
def dbr_detail(room_id):
    conn = get_db()
    cursor = conn.cursor()
    room = cursor.execute('SELECT * FROM rooms WHERE id = ?', (room_id,)).fetchone()
    if not room:
        flash('Ruangan tidak ditemukan.', 'danger')
        return redirect(url_for('dbr_list'))

    assets = cursor.execute('''
        SELECT a.*, c.name as category_name
        FROM assets a
        LEFT JOIN categories c ON a.category_id = c.id
        WHERE a.room_id = ?
        ORDER BY a.asset_code ASC
    ''', (room_id,)).fetchall()
    conn.close()

    return render_template('dbr_detail.html', room=room, assets=assets)

@app.route('/dbr/<int:room_id>/print')
def dbr_print(room_id):
    conn = get_db()
    cursor = conn.cursor()
    room = cursor.execute('SELECT * FROM rooms WHERE id = ?', (room_id,)).fetchone()
    if not room:
        flash('Ruangan tidak ditemukan.', 'danger')
        return redirect(url_for('dbr_list'))

    assets = cursor.execute('''
        SELECT a.*, c.name as category_name
        FROM assets a
        LEFT JOIN categories c ON a.category_id = c.id
        WHERE a.room_id = ?
        ORDER BY a.asset_code ASC
    ''', (room_id,)).fetchall()
    conn.close()

    return render_template('dbr_print.html', room=room, assets=assets)

@app.route('/room/add', methods=['GET', 'POST'])
def room_add():
    if request.method == 'POST':
        code = request.form['code'].strip().upper()
        name = request.form['name'].strip()
        building = request.form.get('building', '').strip()
        floor = request.form.get('floor', '').strip()
        pic_name = request.form.get('pic_name', '').strip()
        pic_nip = request.form.get('pic_nip', '').strip()
        description = request.form.get('description', '').strip()

        conn = get_db()
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO rooms (code, name, building, floor, pic_name, pic_nip, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (code, name, building, floor, pic_name, pic_nip, description))
            conn.commit()
            flash(f'Ruangan {name} ({code}) berhasil ditambahkan ke DBR.', 'success')
            return redirect(url_for('dbr_list'))
        except Exception as e:
            flash(f'Gagal menambahkan ruangan: {e}', 'danger')
        finally:
            conn.close()

    return render_template('room_form.html')


# ----------------- 3. KATALOG ASET & INVENTARIS -----------------
@app.route('/assets')
def asset_list():
    query_q = request.args.get('q', '').strip()
    query_room = request.args.get('room_id', '').strip()
    query_cond = request.args.get('condition', '').strip()
    query_type = request.args.get('type', '').strip() # 'asset' atau 'nonasset'
    
    # Pagination
    try:
        page = int(request.args.get('page', 1))
        if page < 1:
            page = 1
    except ValueError:
        page = 1
    
    per_page = 10
    offset = (page - 1) * per_page

    where_clauses = ["1=1"]
    params = []

    if query_q:
        where_clauses.append("(a.name LIKE ? OR a.asset_code LIKE ? OR a.brand LIKE ? OR a.serial_number LIKE ? OR a.sap_no LIKE ?)")
        wild = f"%{query_q}%"
        params.extend([wild, wild, wild, wild, wild])

    if query_room:
        where_clauses.append("a.room_id = ?")
        params.append(query_room)

    if query_cond:
        where_clauses.append("a.condition = ?")
        params.append(query_cond)

    if query_type == 'asset':
        where_clauses.append("(a.is_asset = 1 OR a.is_asset IS NULL)")
    elif query_type == 'nonasset':
        where_clauses.append("a.is_asset = 0")

    where_sql = " AND ".join(where_clauses)

    conn = get_db()
    cursor = conn.cursor()

    # Hitung total aset sesuai filter
    count_sql = f'''
        SELECT COUNT(*)
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        LEFT JOIN categories c ON a.category_id = c.id
        WHERE {where_sql}
    '''
    total_items = cursor.execute(count_sql, params).fetchone()[0]
    total_pages = max(1, (total_items + per_page - 1) // per_page)


@app.route('/master-data/pic/<int:room_id>/edit', methods=['POST'])
def master_data_pic_edit(room_id):
    pic_name = request.form.get('pic_name', '').strip()
    pic_nip = request.form.get('pic_nip', '').strip()

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE rooms
        SET pic_name = ?, pic_nip = ?
        WHERE id = ?
    ''', (pic_name, pic_nip, room_id))
    conn.commit()
    conn.close()

    flash('Data PIC ruangan berhasil diperbarui.', 'success')
    return redirect(url_for('master_data', tab='users', q=request.form.get('q', ''), page=request.form.get('page', 1)))

    # Ambil data aset 10 per halaman
    sql = f'''
        SELECT a.*, r.name as room_name, r.code as room_code, c.name as category_name
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        LEFT JOIN categories c ON a.category_id = c.id
        WHERE {where_sql}
        ORDER BY a.id DESC
        LIMIT ? OFFSET ?
    '''
    query_params = list(params) + [per_page, offset]
    assets = cursor.execute(sql, query_params).fetchall()
    
    rooms = cursor.execute('SELECT id, code, name FROM rooms ORDER BY code ASC').fetchall()
    conn.close()

    pagination = {
        'page': page,
        'per_page': per_page,
        'total_items': total_items,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
        'prev_page': page - 1,
        'next_page': page + 1,
        'start_index': offset + 1 if total_items > 0 else 0,
        'end_index': min(offset + len(assets), total_items)
    }

    return render_template('asset_list.html', assets=assets, rooms=rooms, pagination=pagination)

@app.route('/asset/add', methods=['GET', 'POST'])
def asset_add():
    conn = get_db()
    cursor = conn.cursor()

    if request.method == 'POST':
        asset_code = request.form['asset_code'].strip().upper()
        nup = int(request.form.get('nup', 1))
        name = request.form['name'].strip()
        category_id = request.form.get('category_id') or None
        room_id = request.form.get('room_id') or None
        brand = request.form.get('brand', '').strip()
        model = request.form.get('model', '').strip()
        serial_number = request.form.get('serial_number', '').strip()
        acquisition_year = int(request.form.get('acquisition_year', datetime.now().year))
        acquisition_cost = float(request.form.get('acquisition_cost', 0))
        condition = request.form.get('condition', 'Baik')
        notes = request.form.get('notes', '').strip()

        # Generate QR code file
        qr_path = generate_asset_qr(asset_code)

        try:
            cursor.execute('''
                INSERT INTO assets (
                    asset_code, nup, name, category_id, room_id, brand, model,
                    serial_number, acquisition_year, acquisition_cost, condition,
                    notes, qr_code_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                asset_code, nup, name, category_id, room_id, brand, model,
                serial_number, acquisition_year, acquisition_cost, condition,
                notes, qr_path
            ))
            asset_id = cursor.lastrowid

            # Catat riwayat pendaftaran pertama
            cursor.execute('''
                INSERT INTO asset_history (asset_id, to_room_id, new_condition, action_type, notes, recorded_by)
                VALUES (?, ?, ?, 'Pendaftaran Aset', 'Aset baru diregistrasikan ke dalam katalog.', 'Admin Inventaris')
            ''', (asset_id, room_id, condition))

            conn.commit()
            flash(f'Aset {name} ({asset_code}) berhasil didaftarkan dan QR Code terbit.', 'success')
            return redirect(url_for('asset_detail', asset_id=asset_id))
        except Exception as e:
            flash(f'Gagal mendaftarkan aset: {e}', 'danger')
        finally:
            conn.close()

    # Suggest format kode unik
    count = cursor.execute('SELECT COUNT(*) FROM assets').fetchone()[0]
    suggested_code = f"AST-INV-{datetime.now().year}-{count + 1:04d}"

    categories = cursor.execute('SELECT * FROM categories ORDER BY name ASC').fetchall()
    rooms = cursor.execute('SELECT * FROM rooms ORDER BY code ASC').fetchall()
    conn.close()

    default_room_id = request.args.get('default_room_id')
    return render_template('asset_form.html', categories=categories, rooms=rooms, suggested_code=suggested_code, default_room_id=default_room_id)

@app.route('/asset/<int:asset_id>')
def asset_detail(asset_id):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('''
        SELECT a.*, r.name as room_name, r.code as room_code, r.building, r.floor,
               c.name as category_name
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        LEFT JOIN categories c ON a.category_id = c.id
        WHERE a.id = ?
    ''', (asset_id,)).fetchone()

    if not asset:
        flash('Data aset tidak ditemukan.', 'danger')
        return redirect(url_for('asset_list'))

    history = cursor.execute('''
        SELECT h.*, fr.name as from_room_name, tr.name as to_room_name
        FROM asset_history h
        LEFT JOIN rooms fr ON h.from_room_id = fr.id
        LEFT JOIN rooms tr ON h.to_room_id = tr.id
        WHERE h.asset_id = ?
        ORDER BY h.id DESC
    ''', (asset_id,)).fetchall()
    conn.close()

    return render_template('asset_detail.html', asset=asset, history=history)

@app.route('/asset/<int:asset_id>/edit', methods=['GET', 'POST'])
def asset_edit(asset_id):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('SELECT * FROM assets WHERE id = ?', (asset_id,)).fetchone()

    if not asset:
        conn.close()
        flash('Aset tidak ditemukan.', 'danger')
        return redirect(url_for('asset_list'))

    if request.method == 'POST':
        name = request.form['name'].strip()
        nup = int(request.form.get('nup', 1))
        category_id = request.form.get('category_id') or None
        status = request.form.get('status', 'Digunakan')
        brand = request.form.get('brand', '').strip()
        model = request.form.get('model', '').strip()
        serial_number = request.form.get('serial_number', '').strip()
        acquisition_year = int(request.form.get('acquisition_year', 2026))
        acquisition_cost = float(request.form.get('acquisition_cost', 0))
        notes = request.form.get('notes', '').strip()
        photo_filename = asset['photo_filename']

        photo = request.files.get('photo')
        if photo and photo.filename:
            ext = os.path.splitext(photo.filename)[1].lower()
            mime_map = {
                '.jpg': 'image/jpeg',
                '.jpeg': 'image/jpeg',
                '.png': 'image/png',
                '.webp': 'image/webp',
                '.gif': 'image/gif',
            }
            if ext in mime_map:
                raw_bytes = photo.read()
                b64_str = base64.b64encode(raw_bytes).decode('utf-8')
                photo_filename = f"data:{mime_map[ext]};base64,{b64_str}"
            else:
                flash('Format foto tidak didukung. Gunakan JPG, PNG, WEBP, atau GIF.', 'warning')

        cursor.execute('''
            UPDATE assets
            SET name = ?, nup = ?, category_id = ?, status = ?, brand = ?,
                model = ?, serial_number = ?, acquisition_year = ?,
                acquisition_cost = ?, notes = ?, photo_filename = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (name, nup, category_id, status, brand, model, serial_number, acquisition_year, acquisition_cost, notes, photo_filename, asset_id))
        conn.commit()
        conn.close()

        flash('Informasi aset berhasil diperbarui.', 'success')
        return redirect(url_for('asset_detail', asset_id=asset_id))

    categories = cursor.execute('SELECT * FROM categories ORDER BY name ASC').fetchall()
    conn.close()
    return render_template('asset_edit.html', asset=asset, categories=categories)

@app.route('/asset/<int:asset_id>/mutate', methods=['GET', 'POST'])
def asset_mutate(asset_id):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('''
        SELECT a.*, r.name as room_name, r.code as room_code
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        WHERE a.id = ?
    ''', (asset_id,)).fetchone()

    if not asset:
        flash('Aset tidak ditemukan.', 'danger')
        return redirect(url_for('asset_list'))

    if request.method == 'POST':
        to_room_id = int(request.form['to_room_id'])
        new_condition = request.form.get('new_condition', asset['condition'])
        notes = request.form.get('notes', '').strip()
        recorded_by = request.form.get('recorded_by', 'Petugas Inventaris')

        from_room_id = asset['room_id']

        # Update data aset
        cursor.execute('''
            UPDATE assets
            SET room_id = ?, condition = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (to_room_id, new_condition, asset_id))

        # Catat history mutasi
        cursor.execute('''
            INSERT INTO asset_history (
                asset_id, from_room_id, to_room_id, previous_condition,
                new_condition, action_type, notes, recorded_by
            ) VALUES (?, ?, ?, ?, ?, 'Mutasi Ruangan', ?, ?)
        ''', (
            asset_id, from_room_id, to_room_id, asset['condition'],
            new_condition, notes, recorded_by
        ))

        conn.commit()
        conn.close()

        flash(f'Mutasi aset {asset["asset_code"]} ke ruangan baru berhasil dicatat.', 'success')
        return redirect(url_for('asset_detail', asset_id=asset_id))

    rooms = cursor.execute('SELECT * FROM rooms ORDER BY code ASC').fetchall()
    conn.close()
    return render_template('asset_mutate.html', asset=asset, rooms=rooms)

@app.route('/asset/<int:asset_id>/regenerate-qr')
def asset_generate_qr(asset_id):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('SELECT asset_code FROM assets WHERE id = ?', (asset_id,)).fetchone()
    if asset:
        qr_path = generate_asset_qr(asset['asset_code'])
        cursor.execute('UPDATE assets SET qr_code_path = ? WHERE id = ?', (qr_path, asset_id))
        conn.commit()
        flash('QR Code berhasil diperbarui.', 'success')
    conn.close()
    return redirect(url_for('asset_detail', asset_id=asset_id))


# ----------------- 4. CETAK STIKER LABEL QR CODE -----------------
@app.route('/asset/<int:asset_id>/delete', methods=['POST'])
def asset_delete_single(asset_id):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('SELECT asset_code, name, qr_code_path FROM assets WHERE id = ?', (asset_id,)).fetchone()
    if asset:
        # Hapus file QR code jika ada
        if asset['qr_code_path']:
            qr_full_path = os.path.join(app.root_path, 'static', asset['qr_code_path'])
            if os.path.exists(qr_full_path):
                try:
                    os.remove(qr_full_path)
                except Exception:
                    pass

        cursor.execute('DELETE FROM assets WHERE id = ?', (asset_id,))
        conn.commit()
        flash(f"Aset {asset['name']} ({asset['asset_code']}) berhasil dihapus.", 'success')
    else:
        flash("Aset tidak ditemukan.", 'danger')
    conn.close()
    return redirect(request.referrer or url_for('asset_list'))

@app.route('/assets/batch-delete', methods=['POST'])
def asset_batch_delete():
    selected_ids = request.form.getlist('selected_assets')
    if not selected_ids:
        flash("Pilih minimal satu aset yang ingin dihapus.", 'warning')
        return redirect(url_for('asset_list'))

    conn = get_db()
    cursor = conn.cursor()
    
    # Ambil list qr code untuk dibersihkan
    placeholders = ','.join(['?'] * len(selected_ids))
    assets = cursor.execute(f"SELECT qr_code_path FROM assets WHERE id IN ({placeholders})", selected_ids).fetchall()
    for a in assets:
        if a['qr_code_path']:
            qr_full_path = os.path.join(app.root_path, 'static', a['qr_code_path'])
            if os.path.exists(qr_full_path):
                try:
                    os.remove(qr_full_path)
                except Exception:
                    pass

    cursor.execute(f"DELETE FROM assets WHERE id IN ({placeholders})", selected_ids)
    conn.commit()
    deleted_count = cursor.rowcount
    conn.close()

    flash(f"Berhasil menghapus {deleted_count} aset yang dipilih dari katalog.", 'success')
    return redirect(url_for('asset_list'))

@app.route('/asset/<int:asset_id>/label')
def asset_print_label(asset_id):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('''
        SELECT a.*, r.name as room_name, r.code as room_code
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        WHERE a.id = ?
    ''', (asset_id,)).fetchone()
    conn.close()

    if not asset:
        flash('Aset tidak ditemukan.', 'danger')
        return redirect(url_for('asset_list'))

    return render_template('asset_label_single.html', asset=asset)

@app.route('/assets/print-labels')
def print_all_labels():
    conn = get_db()
    cursor = conn.cursor()
    assets = cursor.execute('''
        SELECT a.*, r.name as room_name, r.code as room_code
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        ORDER BY a.asset_code ASC
    ''').fetchall()
    conn.close()
    return render_template('asset_labels_all.html', assets=assets)


# ----------------- 5. SCANNER & LOOKUP QR CODE -----------------
@app.route('/scan')
def asset_scan():
    return render_template('asset_scan.html')

@app.route('/scan/lookup', methods=['POST'])
def asset_scan_lookup():
    code = request.form.get('asset_code', '').strip().upper()
    return redirect(url_for('asset_lookup_code', code=code))

@app.route('/asset/lookup')
def asset_lookup_code():
    code = request.args.get('code', '').strip()
    if not code:
        flash('Kode aset tidak boleh kosong.', 'danger')
        return redirect(url_for('asset_scan'))

    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('SELECT id FROM assets WHERE UPPER(asset_code) = ?', (code.upper(),)).fetchone()
    conn.close()

    if asset:
        return redirect(url_for('asset_detail', asset_id=asset['id']))
    else:
        flash(f'Barang dengan kode "{code}" tidak ditemukan dalam sistem.', 'danger')
        return redirect(url_for('asset_scan'))

# API JSON Endpoint untuk mobile scanner eksternal jika dibutuhkan
@app.route('/api/asset/<asset_code>')
def api_get_asset(asset_code):
    conn = get_db()
    cursor = conn.cursor()
    asset = cursor.execute('''
        SELECT a.*, r.name as room_name, r.code as room_code
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        WHERE UPPER(a.asset_code) = ?
    ''', (asset_code.upper(),)).fetchone()
    conn.close()

    if asset:
        return jsonify(dict(asset))
    return jsonify({'error': 'Not found'}), 404

# ----------------- 6. IMPORT EXCEL / CSV -----------------
@app.route('/import-excel', methods=['GET', 'POST'])
def import_excel():
    if request.method == 'POST':
        if 'excel_file' not in request.files:
            flash('Tidak ada file yang dipilih.', 'danger')
            return redirect(request.url)
        
        file = request.files['excel_file']
        if file.filename == '':
            flash('Pilih file Excel (.xlsx) atau CSV terlebih dahulu.', 'danger')
            return redirect(request.url)

        try:
            res = parse_and_import_excel(file.stream, file.filename)
            flash(
                f"Proses import sukses! Total: {res['total_rows']} baris diproses, "
                f"{res['imported']} aset baru didaftarkan, {res['updated']} aset diperbarui, "
                f"dan {res['rooms_created']} ruangan DBR baru otomatis dibentuk lengkap dengan QR Code.",
                'success'
            )
            return redirect(url_for('asset_list'))
        except Exception as e:
            flash(f"Gagal memproses file import: {str(e)}", 'danger')
            return redirect(request.url)

    return render_template('import_excel.html')

@app.route('/download-template')
def download_template():
    sample_csv = """DAFTAR REKAPITULASI BARANG SATUAN KERJA,,,,,,,,,,,,,,
Per - 30.06.2026,,,,,,,,,,,,,,
,,,,,,,,,,,,,,
Bidang,,,,,,,,,,,,,,
Satker,,: KOJK Provinsi Sumatera Selatan ( KOPG ),,,,,,,,,,,,
Unit Kerja,,,,,,,,,,,,,,
Kode Unit Kerja,,,,,,,,,,,,,,
,,,,,,,,,,,,,,
,,,,,,,,,,,,,,
No.,KODE REGISTRASI,COSTCENTER,NAMA BARANG,MERK/TIPE,TAHUN PEROLEHAN,JUMLAH BARANG,SATUAN,KONDISI BARANG,LOKASI,,,,PENGUASAAN,KETERANGAN
,,,,,,,,,GEDUNG,LANTAI,KODE RUANGAN,NAMA RUANGAN,,
,,,,,,,,,,,,,,
1,7570200301010012,7127010000 - KOPG,Genset,Genset MT7500S By Honda,2024,1,SA,Baik,2701B,01,2701B-012901,RUMAH JABATAN KANTOR OJK PROV. SUMATERA SELATAN,KOPG,Hibah BMN ke BMOJK
2,7570200302010011,7127010000 - KOPG,PC Desktop,PC Desktop DELL,2015,1,SA,Baik,2701A,08,2701A-082601,RUANG SEKRETARIS KEPALA KANTOR,KOPG,Optiplex 7020
"""
    return Response(
        sample_csv,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=template_rekapitulasi_aset.csv"}
    )

# ----------------- 7. MASTER DATA, LAPORAN & PENGATURAN KEMARO -----------------
@app.route('/master-data')
def master_data():
    tab = request.args.get('tab', 'lokasi')
    search_q = request.args.get('q', '').strip()

    # Pagination per 10 (disamakan dengan katalog aset)
    try:
        page = int(request.args.get('page', 1))
        if page < 1:
            page = 1
    except ValueError:
        page = 1

    per_page = 10
    offset = (page - 1) * per_page

    conn = get_db()
    cursor = conn.cursor()

    rooms = []
    categories = []
    users_pic = []
    total_items = 0

    if tab == 'lokasi':
        where_sql = "1=1"
        params = []
        if search_q:
            where_sql += " AND (r.name LIKE ? OR r.code LIKE ? OR r.building LIKE ? OR r.floor LIKE ? OR r.pic_name LIKE ?)"
            wild = f"%{search_q}%"
            params.extend([wild, wild, wild, wild, wild])

        count_sql = f"SELECT COUNT(*) FROM rooms r WHERE {where_sql}"
        total_items = cursor.execute(count_sql, params).fetchone()[0]

        sql = f'''
            SELECT r.*, COUNT(a.id) as total_items
            FROM rooms r
            LEFT JOIN assets a ON r.id = a.room_id
            WHERE {where_sql}
            GROUP BY r.id
            ORDER BY r.building ASC, r.floor ASC, r.code ASC
            LIMIT ? OFFSET ?
        '''
        query_params = list(params) + [per_page, offset]
        rooms = cursor.execute(sql, query_params).fetchall()

    elif tab == 'kategori':
        where_sql = "1=1"
        params = []
        if search_q:
            where_sql += " AND (c.name LIKE ? OR c.code LIKE ? OR c.description LIKE ?)"
            wild = f"%{search_q}%"
            params.extend([wild, wild, wild])

        count_sql = f"SELECT COUNT(*) FROM categories c WHERE {where_sql}"
        total_items = cursor.execute(count_sql, params).fetchone()[0]

        sql = f'''
            SELECT c.*, COUNT(a.id) as total_assets
            FROM categories c
            LEFT JOIN assets a ON c.id = a.category_id
            WHERE {where_sql}
            GROUP BY c.id
            ORDER BY c.name ASC
            LIMIT ? OFFSET ?
        '''
        query_params = list(params) + [per_page, offset]
        categories = cursor.execute(sql, query_params).fetchall()

    elif tab == 'pengguna':
        where_sql = "1=1"
        params = []
        if search_q:
            where_sql += " AND (r.pic_name LIKE ? OR r.pic_nip LIKE ? OR r.name LIKE ?)"
            wild = f"%{search_q}%"
            params.extend([wild, wild, wild])

        count_sql = f"SELECT COUNT(*) FROM rooms r WHERE r.pic_name IS NOT NULL AND r.pic_name != '' AND {where_sql}"
        total_items = cursor.execute(count_sql, params).fetchone()[0]

        sql = f'''
            SELECT r.*
            FROM rooms r
            WHERE r.pic_name IS NOT NULL AND r.pic_name != '' AND {where_sql}
            ORDER BY r.pic_name ASC
            LIMIT ? OFFSET ?
        '''
        query_params = list(params) + [per_page, offset]
        users_pic = cursor.execute(sql, query_params).fetchall()

    total_pages = max(1, (total_items + per_page - 1) // per_page)


@app.route('/master-data/pic/<int:room_id>/edit', methods=['POST'])
def master_data_pic_edit(room_id):
    pic_name = request.form.get('pic_name', '').strip()
    pic_nip = request.form.get('pic_nip', '').strip()

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE rooms
        SET pic_name = ?, pic_nip = ?
        WHERE id = ?
    ''', (pic_name, pic_nip, room_id))
    conn.commit()
    conn.close()

    flash('Data PIC ruangan berhasil diperbarui.', 'success')
    return redirect(url_for('master_data', tab='users', q=request.form.get('q', ''), page=request.form.get('page', 1)))

    pagination = {
        'page': page,
        'per_page': per_page,
        'total_items': total_items,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
        'prev_page': page - 1,
        'next_page': page + 1,
        'start_index': offset + 1 if total_items > 0 else 0,
        'end_index': min(offset + per_page, total_items)
    }

    conn.close()
    return render_template('master_data.html', active_tab=tab, rooms=rooms, categories=categories, users_pic=users_pic, pagination=pagination)

@app.route('/laporan')
def laporan():
    conn = get_db()
    cursor = conn.cursor()
    total_assets = cursor.execute('SELECT COUNT(*) FROM assets').fetchone()[0]
    total_rooms = cursor.execute('SELECT COUNT(*) FROM rooms').fetchone()[0]
    conn.close()
    return render_template('laporan.html', total_assets=total_assets, total_rooms=total_rooms)

@app.route('/laporan/katalog-buku-print')
def katalog_buku_print():
    conn = get_db()
    cursor = conn.cursor()

    # Ambil barang dikelompokkan berdasarkan nama, merk/tipe, tahun perolehan
    # Menghasilkan representasi item yang memiliki jumlah dan foto
    raw_assets = cursor.execute('''
        SELECT a.name, a.brand, a.model, a.acquisition_year, a.photo_filename, a.qr_code_path, a.asset_code,
               COUNT(a.id) as total_qty
        FROM assets a
        GROUP BY a.name, a.brand, a.model, a.acquisition_year
        ORDER BY a.acquisition_year ASC, a.name ASC
    ''').fetchall()
    conn.close()

    # Format ke halaman: 1 Halaman = 5 baris. Setiap baris memiliki item1 dan item2 (total 10 item per halaman)
    items_list = [dict(a) for a in raw_assets]
    catalog_pages = []
    page_num = 2  # Halaman 1 adalah Cover

    for i in range(0, len(items_list), 10):
        chunk = items_list[i:i+10]
        rows = []
        for r_idx in range(0, len(chunk), 2):
            item1 = chunk[r_idx]
            item2 = chunk[r_idx + 1] if r_idx + 1 < len(chunk) else None
            rows.append({'item1': item1, 'item2': item2})
        catalog_pages.append((page_num, rows))
        page_num += 1

    return render_template('katalog_buku_print.html', catalog_pages=catalog_pages)

@app.route('/laporan/download-dokumen')
def download_system_report():
    report_path = os.path.join(r"C:\Users\adnan\.gemini\antigravity\brain\314776b3-3891-45d1-ac83-43f2fe33c838", "laporan_rancang_bangun_kemaro.md")
    if os.path.exists(report_path):
        with open(report_path, 'r', encoding='utf-8') as f:
            content = f.read()
    else:
        content = "# Laporan Sistem KEMARO\n\nDokumen resmi KEMARO KOJK Provinsi Sumatera Selatan."

    return Response(
        content,
        mimetype="text/markdown",
        headers={"Content-disposition": "attachment; filename=Laporan_Rancang_Bangun_KEMARO_KOJK_Sumsel.md"}
    )

@app.route('/assets/export-excel')
def asset_export_excel():
    conn = get_db()
    cursor = conn.cursor()
    assets = cursor.execute('''
        SELECT a.asset_code, a.sap_no, a.name, a.brand, a.model, a.serial_number,
               a.acquisition_year, a.acquisition_cost, a.quantity, a.unit,
               a.condition, a.status, a.penguasaan, a.cost_center,
               r.name as room_name, r.code as room_code, r.building, r.floor,
               c.name as category_name
        FROM assets a
        LEFT JOIN rooms r ON a.room_id = r.id
        LEFT JOIN categories c ON a.category_id = c.id
        ORDER BY a.id ASC
    ''').fetchall()
    conn.close()

    # Ekspor ke format CSV / TSV kompatibel Excel
    output = "KODE ASET,NO SAP,NAMA BARANG,KATEGORI,MERK/TIPE,SERIAL NUMBER,TAHUN,NILAI,JUMLAH,SATUAN,KONDISI,STATUS,RUANGAN,GEDUNG,LANTAI,PENGUASAAN,COSTCENTER\n"
    for a in assets:
        row = [
            f'"{a["asset_code"] or ""}"',
            f'"{a["sap_no"] or ""}"',
            f'"{a["name"] or ""}"',
            f'"{a["category_name"] or ""}"',
            f'"{a["brand"] or ""} {a["model"] or ""}"',
            f'"{a["serial_number"] or ""}"',
            f'{a["acquisition_year"] or ""}',
            f'{a["acquisition_cost"] or 0}',
            f'{a["quantity"] or 1}',
            f'"{a["unit"] or "SA"}"',
            f'"{a["condition"] or "Baik"}"',
            f'"{a["status"] or "Digunakan"}"',
            f'"{a["room_name"] or ""}"',
            f'"{a["building"] or ""}"',
            f'"{a["floor"] or ""}"',
            f'"{a["penguasaan"] or "KOPG"}"',
            f'"{a["cost_center"] or ""}"'
        ]
        output += ",".join(row) + "\n"

    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=rekap_katalog_barang_kemaro.csv"}
    )

@app.route('/pengaturan')
def pengaturan():
    tab = request.args.get('tab', 'peran')
    conn = get_db()
    cursor = conn.cursor()

    # Daftar semua user & perannya
    users_list = cursor.execute('''
        SELECT id, username, fullname, nip, role, is_active, last_login, created_at
        FROM users
        ORDER BY id ASC
    ''').fetchall()

    # Riwayat perubahan
    history = cursor.execute('''
        SELECT h.*, a.name as asset_name, a.asset_code
        FROM asset_history h
        JOIN assets a ON h.asset_id = a.id
        ORDER BY h.id DESC
        LIMIT 50
    ''').fetchall()

    # Validasi data
    total_assets = cursor.execute('SELECT COUNT(*) FROM assets').fetchone()[0]
    without_room = cursor.execute('SELECT COUNT(*) FROM assets WHERE room_id IS NULL').fetchone()[0]
    broken_assets = cursor.execute("SELECT COUNT(*) FROM assets WHERE condition != 'Baik'").fetchone()[0]

    validation = {
        'total_assets': total_assets,
        'without_room': without_room,
        'broken_assets': broken_assets
    }

    conn.close()
    return render_template('pengaturan.html', active_tab=tab, users_list=users_list, history=history, validation=validation)

# ----------------- MANAJEMEN USER & HAK AKSES -----------------
@app.route('/users/create', methods=['POST'])
def user_create():
    # Hanya super_admin yang berhak menambah user
    current_role = session.get('user', {}).get('role')
    if current_role != 'super_admin':
        flash('Akses ditolak: Hanya Super Admin yang dapat menambahkan pengguna.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    username = request.form.get('username', '').strip()
    fullname = request.form.get('fullname', '').strip()
    nip = request.form.get('nip', '').strip()
    role = request.form.get('role', 'pic_ruangan')
    password = request.form.get('password', '').strip()
    is_active = 1 if request.form.get('is_active') == '1' else 0

    if not username or not fullname or not password:
        flash('Username, Nama Lengkap, dan Password wajib diisi.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    pwd_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO users (username, password_hash, fullname, nip, role, is_active)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (username, pwd_hash, fullname, nip, role, is_active))
        conn.commit()
        flash(f'Pengguna {username} ({fullname}) berhasil didaftarkan.', 'success')
    except Exception as e:
        flash(f'Gagal menambahkan pengguna: {str(e)}', 'danger')
    finally:
        conn.close()

    return redirect(url_for('pengaturan', tab='peran'))

@app.route('/users/<int:user_id>/edit', methods=['POST'])
def user_edit(user_id):
    current_user_id = session.get('user', {}).get('id')
    current_role = session.get('user', {}).get('role')

    # Hanya super_admin atau user yang bersangkutan yang bisa mengedit
    if current_role != 'super_admin' and current_user_id != user_id:
        flash('Akses ditolak.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    fullname = request.form.get('fullname', '').strip()
    nip = request.form.get('nip', '').strip()
    password = request.form.get('password', '').strip()
    
    # Hanya super_admin yang boleh mengganti role dan status aktif akun
    conn = get_db()
    cursor = conn.cursor()

    user = cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        conn.close()
        flash('Pengguna tidak ditemukan.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    if current_role == 'super_admin':
        role = request.form.get('role', user['role'])
        is_active = 1 if request.form.get('is_active') == '1' else 0
        
        # Proteksi agar super_admin tidak menonaktifkan akun sendiri atau mengubah role sendiri menjadi non-admin
        if current_user_id == user_id:
            role = 'super_admin'
            is_active = 1
    else:
        role = user['role']
        is_active = user['is_active']

    try:
        if password:
            pwd_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()
            cursor.execute('''
                UPDATE users 
                SET fullname = ?, nip = ?, role = ?, is_active = ?, password_hash = ?
                WHERE id = ?
            ''', (fullname, nip, role, is_active, pwd_hash, user_id))
        else:
            cursor.execute('''
                UPDATE users 
                SET fullname = ?, nip = ?, role = ?, is_active = ?
                WHERE id = ?
            ''', (fullname, nip, role, is_active, user_id))
        
        conn.commit()

        # Update session jika yang diedit adalah akun yang sedang login
        if current_user_id == user_id:
            session['user']['fullname'] = fullname
            session['user']['nip'] = nip
            session['user']['role'] = role
            session.modified = True

        flash(f'Data pengguna {user["username"]} berhasil diperbarui.', 'success')
    except Exception as e:
        flash(f'Gagal memperbarui pengguna: {str(e)}', 'danger')
    finally:
        conn.close()

    return redirect(url_for('pengaturan', tab='peran'))

@app.route('/users/<int:user_id>/toggle-status', methods=['POST'])
def user_toggle_status(user_id):
    current_user_id = session.get('user', {}).get('id')
    current_role = session.get('user', {}).get('role')

    if current_role != 'super_admin':
        flash('Akses ditolak.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    if current_user_id == user_id:
        flash('Anda tidak dapat menonaktifkan akun Anda sendiri.', 'warning')
        return redirect(url_for('pengaturan', tab='peran'))

    conn = get_db()
    cursor = conn.cursor()
    user = cursor.execute('SELECT is_active, username FROM users WHERE id = ?', (user_id,)).fetchone()
    if user:
        new_status = 0 if user['is_active'] == 1 else 1
        cursor.execute('UPDATE users SET is_active = ? WHERE id = ?', (new_status, user_id))
        conn.commit()
        status_text = 'diaktifkan' if new_status == 1 else 'dinonaktifkan'
        flash(f'Akun {user["username"]} berhasil {status_text}.', 'success')
    conn.close()
    return redirect(url_for('pengaturan', tab='peran'))

@app.route('/users/<int:user_id>/delete', methods=['POST'])
def user_delete(user_id):
    current_user_id = session.get('user', {}).get('id')
    current_role = session.get('user', {}).get('role')

    if current_role != 'super_admin':
        flash('Akses ditolak: Hanya Super Admin yang berhak menghapus pengguna.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    if current_user_id == user_id:
        flash('Anda tidak dapat menghapus akun Anda sendiri.', 'danger')
        return redirect(url_for('pengaturan', tab='peran'))

    conn = get_db()
    cursor = conn.cursor()
    user = cursor.execute('SELECT username FROM users WHERE id = ?', (user_id,)).fetchone()
    if user:
        cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
        conn.commit()
        flash(f'Pengguna {user["username"]} berhasil dihapus.', 'success')
    conn.close()
    return redirect(url_for('pengaturan', tab='peran'))

@app.route('/mutasi')
def mutasi_shortcut():
    return redirect(url_for('asset_list'))

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
