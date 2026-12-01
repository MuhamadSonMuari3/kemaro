import io
import os
import tempfile
import qrcode
from PIL import Image, ImageDraw, ImageFont

# Pada Vercel Serverless (Linux Lambda), filesystem bersifat read-only kecuali folder temp
if os.environ.get('VERCEL'):
    QR_DIR = os.path.join(tempfile.gettempdir(), 'qrcodes')
else:
    QR_DIR = os.path.join(os.path.dirname(__file__), 'static', 'qrcodes')

def ensure_qr_dir():
    if not os.path.exists(QR_DIR):
        os.makedirs(QR_DIR, exist_ok=True)

def _render_qr_bytes(qr_content, label_text, fill_color, text_color):
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(qr_content)
    qr.make(fit=True)

    img = qr.make_image(fill_color=fill_color, back_color="white").convert('RGB')

    width, height = img.size
    new_height = height + 40
    new_img = Image.new('RGB', (width, new_height), 'white')
    new_img.paste(img, (0, 0))

    draw = ImageDraw.Draw(new_img)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None

    draw.text((width // 2, height + 8), label_text, fill=text_color, anchor="mt", font=font)

    buf = io.BytesIO()
    new_img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def build_asset_qr_image(asset_code, payload_url=None):
    """
    Menghasilkan gambar QR Code aset di memory (BytesIO).
    """
    qr_content = payload_url if payload_url else asset_code
    return _render_qr_bytes(qr_content, str(asset_code), "#1e293b", "#0f172a")


def build_room_qr_image(room_code, room_id):
    """
    Menghasilkan gambar QR Code ruangan DBR di memory (BytesIO).
    """
    qr_content = f"/dbr/{room_id}"
    return _render_qr_bytes(qr_content, f"DBR RUANGAN: {room_code}", "#1e1b4b", "#1e1b4b")


def generate_asset_qr(asset_code, payload_url=None):
    """
    Menghasilkan file gambar QR Code untuk kode aset barang.
    """
    filename = f"qr_{asset_code.replace('/', '_').replace('-', '_')}.png"
    if not os.environ.get('VERCEL'):
        ensure_qr_dir()
        buf = build_asset_qr_image(asset_code, payload_url)
        filepath = os.path.join(QR_DIR, filename)
        with open(filepath, "wb") as f:
            f.write(buf.getvalue())
    return f"qrcodes/{filename}"


def generate_room_qr(room_code, room_id):
    """
    Menghasilkan file gambar QR Code untuk pintu ruangan DBR.
    Saat discan, mengarah langsung ke URL DBR Ruangan: /dbr/<room_id>
    """
    filename = f"room_{room_code}.png"
    if not os.environ.get('VERCEL'):
        ensure_qr_dir()
        buf = build_room_qr_image(room_code, room_id)
        filepath = os.path.join(QR_DIR, filename)
        with open(filepath, "wb") as f:
            f.write(buf.getvalue())
    return f"qrcodes/{filename}"
