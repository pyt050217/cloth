"""Compose Stage 19 technical-preview input panels for the two East Asian candidate photos.
STRICTLY labeled: photos are NOT consent-cleared for AI processing; 3D bodies use ESTIMATED placeholder
parameters, not the real person's body measurements; no paid fusion/try-on has been run."""
import os, json
from PIL import Image, ImageDraw, ImageFont
ROOT = '/home/pyt/workspace/ai-wardrobe/research/v18-stage19'
FONT = '/mnt/c/Windows/Fonts/msyh.ttc'
def font(sz): return ImageFont.truetype(FONT, sz, index=0)
BG = (244, 245, 248)
def label(im, text, sz=15, pad=5, color=(20, 24, 30)):
    out = Image.new('RGB', (im.width, im.height + sz + 2 * pad), BG); out.paste(im, (0, sz + 2 * pad)); ImageDraw.Draw(out).text((4, 2), text, fill=color, font=font(sz)); return out
def hcat(ims, gap=8):
    H = max(i.height for i in ims); W = sum(i.width for i in ims) + gap * (len(ims) - 1); o = Image.new('RGB', (W, H), BG); x = 0
    for i in ims: o.paste(i, (x, 0)); x += i.width + gap
    return o
def vcat(ims, gap=8):
    W = max(i.width for i in ims); H = sum(i.height for i in ims) + gap * (len(ims) - 1); o = Image.new('RGB', (W, H), BG); y = 0
    for i in ims: o.paste(i, (0, y)); y += i.height + gap
    return o
def fit(im, h):
    w = int(im.width * h / im.height); return im.resize((w, h), Image.LANCZOS)
blocks = []
for tag, title in [('preview_kr_asia01', '候选 A（仅技术预览，肖像/AI 处理授权未取得）：File:0924 예인 r.jpg · CC BY-SA 4.0 · woolliment（韩国）'),
                   ('preview_jp_asia05', '候选 B（仅技术预览，肖像/AI 处理授权未取得）：File:At teamLab Planets (48277798316).jpg · CC BY-SA 2.0 · Big Ben in Japan（日本）')]:
    d = os.path.join(ROOT, 'out', 'input_packages', tag)
    meta = json.load(open(os.path.join(d, 'input_package.json')))
    ims = []
    orig = Image.open(meta['candidate_photo']['source']).convert('RGB'); orig = fit(orig, 420)
    ims.append(label(orig, '原始全身照片（背景复杂/镜面反射/球鞋遮挡）', 13))
    face = Image.open(os.path.join(d, 'face_ref.jpg')).convert('RGB'); face = fit(face, 420); ims.append(label(face, '人脸参考裁切（分辨率低）', 13))
    for vw, lab in [('front', '拟合三维正面（估计参数，非真实身体）'), ('side', '拟合三维侧面'), ('back', '拟合三维背面')]:
        g = Image.open(os.path.join(d, f'geometry_render_{vw}.png')).convert('RGB'); g = fit(g, 420); ims.append(label(g, lab, 12))
    tgt = meta['user_parameters_estimated']
    sub = '目标（占位估计，非实测）: H=%g, B=%g, W=%g, Hp=%g, Sh=%g' % (tgt['height_cm'], tgt['bust_cm'], tgt['waist_cm'], tgt['hip_cm'], tgt['shoulder_width_cm'])
    blocks.append(label(hcat(ims, gap=6), title + '  |  ' + sub, 13, pad=6))
out = vcat(blocks, gap=12)
out.save(ROOT + '/assets/s19_preview_input_packages.jpg', quality=88)
print('saved', out.size)
