"""Split each story illustration into a background plate and a person layer (for 2.5D motion).

Usage: python3 prep_layers.py /path/to/selfie_multiclass_256x256.tflite
Model: https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite
Writes assets/story/layers/NN_bg.jpg (person removed and filled in) and NN_fg.png (person with soft alpha).
"""
import os, sys
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mpt
from mediapipe.tasks.python import vision
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "assets", "story"); OUT = os.path.join(SRC, "layers"); os.makedirs(OUT, exist_ok=True)
seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
    base_options=mpt.BaseOptions(model_asset_path=sys.argv[1]), output_category_mask=True))

for i in range(1, 9):
    a = np.array(Image.open(os.path.join(SRC, f"{i:02d}.jpg")).convert("RGB"))
    m = (np.squeeze(seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=a)).category_mask.numpy_view()) > 0)
    m = m.astype(np.uint8) * 255
    # person layer: slightly grown, soft edge
    grow = cv2.dilate(m, np.ones((5, 5), np.uint8))
    alpha = Image.fromarray(grow).filter(ImageFilter.GaussianBlur(3))
    fg = Image.fromarray(a).convert("RGBA"); fg.putalpha(alpha)
    fg.save(os.path.join(OUT, f"{i:02d}_fg.png"))
    # background plate: fill the hole left by the person (inpaint at low res, keep original pixels elsewhere)
    hole = cv2.dilate(m, np.ones((31, 31), np.uint8))
    s = 4; small = cv2.resize(a, (a.shape[1] // s, a.shape[0] // s), interpolation=cv2.INTER_AREA)
    hs = cv2.resize(hole, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST)
    filled = cv2.inpaint(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), hs, 9, cv2.INPAINT_TELEA)
    filled = cv2.cvtColor(cv2.resize(filled, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB)
    filled = cv2.GaussianBlur(filled, (0, 0), 6)
    k = (cv2.GaussianBlur(hole, (0, 0), 6) / 255.0)[..., None]
    bg = (a * (1 - k) + filled * k).astype(np.uint8)
    Image.fromarray(bg).save(os.path.join(OUT, f"{i:02d}_bg.jpg"), quality=92)
    ys, xs = np.where(m > 0)
    print(i, "person bbox", xs.min(), ys.min(), xs.max(), ys.max())
