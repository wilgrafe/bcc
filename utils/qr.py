import os

import qrcode


def ensure_qr_code(registration_code, output_dir):
    filename = f"{registration_code}.png"
    output_path = os.path.join(output_dir, filename)
    if os.path.exists(output_path):
        return output_path

    os.makedirs(output_dir, exist_ok=True)
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(registration_code)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(output_path)
    return output_path
