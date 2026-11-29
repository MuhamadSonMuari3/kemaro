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

def generate_asset_qr(asset_code, payload_url=None):
    """
    Menghasilkan file gambar QR Code untuk kode aset barang.
    """
    ensure_qr_dir()
    qr_content = payload_url if payload_url else asset_code
    
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(qr_content)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="#1e293b", back_color="white").convert('RGB')
    
    width, height = img.size
    new_height = height + 40
    new_img = Image.new('RGB', (width, new_height), 'white')
    new_img.paste(img, (0, 0))
    
    draw = ImageDraw.Draw(new_img)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    
    draw.text((width // 2, height + 8), str(asset_code), fill="#0f172a", anchor="mt", font=font)
    
    filename = f"qr_{asset_code.replace('/', '_').replace('-', '_')}.png"
    filepath = os.path.join(QR_DIR, filename)
    new_img.save(filepath, format="PNG")
    
    return f"qrcodes/{filename}"

def generate_room_qr(room_code, room_id):
    """
    Menghasilkan file gambar QR Code untuk pintu ruangan DBR.
    Saat discan, mengarah langsung ke URL DBR Ruangan: /dbr/<room_id>
    """
    ensure_qr_dir()
    qr_content = f"/dbr/{room_id}"
    
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(qr_content)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="#1e1b4b", back_color="white").convert('RGB')
    
    width, height = img.size
    new_height = height + 40
    new_img = Image.new('RGB', (width, new_height), 'white')
    new_img.paste(img, (0, 0))
    
    draw = ImageDraw.Draw(new_img)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    
    draw.text((width // 2, height + 8), f"DBR RUANGAN: {room_code}", fill="#1e1b4b", anchor="mt", font=font)
    
    filename = f"room_{room_code}.png"
    filepath = os.path.join(QR_DIR, filename)
    new_img.save(filepath, format="PNG")
    return f"qrcodes/{filename}"
