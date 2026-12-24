#!/usr/bin/env python3
"""Make labelled contact sheets (3x2) of keyframes for quick triage.
Usage: contact_sheets.py <video_id> [...]   -> annotations_vision/sheets/<video_id>_<n>.jpg"""
import sys, pathlib
from PIL import Image, ImageDraw, ImageFont
ROOT = pathlib.Path(__file__).resolve().parents[1]
KF = ROOT/'raw/tiabtc/keyframes'; OUT = ROOT/'annotations_vision/sheets'
OUT.mkdir(parents=True, exist_ok=True)
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 34)
for vid in sys.argv[1:]:
    files = sorted((KF/vid).glob('[0-9]*.jpg'), key=lambda p: int(p.stem))
    W, H = 960, 540
    per = 6
    for n in range(0, len(files), per):
        chunk = files[n:n+per]
        sheet = Image.new('RGB', (W*3, H*2), 'black')
        for k, f in enumerate(chunk):
            im = Image.open(f).convert('RGB').resize((W, H))
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, 150, 44], fill='yellow')
            d.text((6, 4), f'{f.stem}s', fill='black', font=font)
            sheet.paste(im, ((k % 3)*W, (k // 3)*H))
        sheet.save(OUT/f'{vid}_{n//per+1}.jpg', quality=85)
    print(vid, len(files), 'frames ->', (len(files)+per-1)//per, 'sheets')
