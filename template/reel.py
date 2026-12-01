"""Crea un Reel (video verticale 1080x1920, 9:16) con le foto vere dell'archivio, nello stile approvato.

Uso:  python3 template/reel.py reel.json
Il file JSON descrive il Reel, per esempio:

{
  "nome": "2026-12-09-reel-camere",
  "scene": [
    {"foto": "foto/camere/camera-letto-lampada-ottone-01.jpg", "posizione": "50% 50%",
     "titolo": "Good night, Rome", "sottotitolo": "Buonanotte, Roma."},
    {"foto": "foto/dettagli/comodino-marmo-verde-lampada-01.jpg", "movimento": "zoom-in",
     "testo_en": "Warm light and a quiet room.", "testo_it": "Luce calda e una camera silenziosa."},
    {"foto": "foto/camere/camera-poltrona-finestra-01.jpg", "movimento": "pan-destra",
     "testo_en": "5 minutes on foot from the Vatican.", "testo_it": "A 5 minuti a piedi dal Vaticano."}
  ],
  "chiusura": true
}

- La prima scena e' la copertina: logo in alto, titolo (inglese) e sottotitolo (italiano) in basso.
- Le altre scene hanno una frase in inglese e una in italiano (facoltative).
- "posizione": dove cade il centro del ritaglio verticale ("orizzontale verticale", come in render.py).
- "movimento": "pan-destra", "pan-sinistra", "zoom-in" o "zoom-out". Se manca: le foto orizzontali
  scorrono lentamente, quelle verticali si avvicinano piano.
- "durata": secondi per scena (default 3; la copertina 3.5).
- "chiusura": true aggiunge in fondo la scheda con logo e "5 minutes on foot from the Vatican".
Escono grafiche/<nome>.mp4 (H.264 + traccia audio muta) e grafiche/<nome>-copertina.jpg
(da usare come videoThumbnailUrl su Metricool). Testo dentro le zone sicure dei Reel.
"""
import html
import io
import json
import pathlib
import shutil
import subprocess
import sys

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONTS = ROOT / "template" / "fonts"
LOGO = ROOT / "brand" / "logo-scuro.svg"
W, H, FPS, FADE = 1080, 1920, 30, 0.5
HEART = ('<svg width="34" height="31" viewBox="0 0 24 22" style="position:relative;top:2px">'
         '<path fill="#D4A600" d="M12 21.6 10.3 20C4.2 14.5 0 10.7 0 6.1 0 2.5 2.8 0 6.3 0c2 0 3.9.9 5.7 2.6'
         'C13.8.9 15.7 0 17.7 0 21.2 0 24 2.5 24 6.1c0 4.6-4.2 8.4-10.3 13.9z"/></svg>')

CSS = f"""
@font-face{{font-family:'Cormorant Garamond';src:url('{(FONTS / "CormorantGaramond[wght].ttf").as_uri()}');font-weight:300 700}}
@font-face{{font-family:'Cormorant Garamond';src:url('{(FONTS / "CormorantGaramond-Italic[wght].ttf").as_uri()}');font-weight:300 700;font-style:italic}}
@font-face{{font-family:'Jost';src:url('{(FONTS / "Jost[wght].ttf").as_uri()}');font-weight:100 900}}
html,body{{margin:0;background:transparent}}
.p{{width:{W}px;height:{H}px;position:relative;overflow:hidden;font-family:'Jost',sans-serif}}
.banda{{position:absolute;left:0;top:250px;width:{W}px;height:200px;display:flex;flex-direction:column;
  align-items:center;justify-content:center;text-align:center;background:rgba(250,246,239,0.58)}}
.banda .n{{font-weight:500;font-size:22px;letter-spacing:.3em;margin-left:.3em;color:#2B1D13;margin-top:14px}}
.banda .r{{font-family:'Cormorant Garamond',serif;font-weight:500;font-size:25px;letter-spacing:.05em;color:#2B1D13;margin-top:4px}}
.scuro{{position:absolute;left:0;bottom:0;width:{W}px;height:1000px;background:linear-gradient(0deg,rgba(34,25,17,.85) 0%,rgba(34,25,17,.55) 50%,rgba(34,25,17,0) 100%)}}
.giu{{position:absolute;left:90px;bottom:440px;width:900px;display:flex;flex-direction:column;align-items:center;text-align:center}}
.tit{{display:flex;align-items:baseline;gap:14px;font-family:'Cormorant Garamond',serif;font-weight:500;line-height:1.05;color:#FAF6EF}}
.it{{font-family:'Cormorant Garamond',serif;font-style:italic;color:#E8D5A3}}
.en{{font-size:40px;line-height:1.35;color:#FAF6EF}}
.fondo{{position:absolute;inset:0;background:#2B1D13}}
"""

BANDA = (f'<div class="banda"><img src="{LOGO.as_uri()}" style="width:64px;height:70px">'
         '<div class="n">LES CHAMBRES D\'OR</div><div class="r">Hotel • Suite • Apartament</div></div>')


def esc(t):
    return html.escape(t or "")


def overlay_html(s, i):
    if s.get("_chiusura"):
        oro = (ROOT / "brand" / "logo-oro.svg").as_uri()
        return (f'<div class="p"><div class="fondo"></div><div style="position:absolute;top:620px;width:100%;text-align:center">'
                f'<img src="{oro}" style="width:96px;height:104px"><div style="font-weight:500;font-size:24px;letter-spacing:.3em;'
                'margin-top:18px;color:#E8D5A3">LES CHAMBRES D\'OR</div></div>'
                '<div class="giu" style="bottom:640px"><div class="tit" style="font-size:72px">5 minutes from the Vatican' + HEART +
                '</div><div class="it" style="font-size:44px;margin-top:16px">A 5 minuti a piedi dal Vaticano</div>'
                '<div class="en" style="font-size:30px;margin-top:40px;letter-spacing:.08em">VIA DEI GRACCHI 32 · PRATI · ROMA</div></div></div>')
    if i == 0:
        return (f'<div class="p">{BANDA}<div class="scuro"></div><div class="giu">'
                f'<div class="tit" style="font-size:88px">{esc(s.get("titolo"))}{HEART}</div>'
                f'<div class="it" style="font-size:48px;margin-top:14px">{esc(s.get("sottotitolo"))}</div></div></div>')
    if not (s.get("testo_en") or s.get("testo_it")):
        return '<div class="p"></div>'
    return (f'<div class="p"><div class="scuro" style="height:820px"></div><div class="giu">'
            f'<div class="en">{esc(s.get("testo_en"))}</div>'
            f'<div class="it" style="font-size:44px;line-height:1.3;margin-top:16px">{esc(s.get("testo_it"))}</div></div></div>')


def render_overlays(scene):
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    out = []
    with sync_playwright() as pw:
        args = ["--allow-file-access-from-files"]
        b = pw.chromium.launch(executable_path=chrome, args=args) if chrome else pw.chromium.launch(args=args)
        pg = b.new_page(viewport={"width": W, "height": H})
        tmp = ROOT / "template" / ".reel.html"
        for i, s in enumerate(scene):
            tmp.write_text(f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head>"
                           f"<body>{overlay_html(s, i)}</body></html>")
            pg.goto(tmp.as_uri())
            pg.wait_for_load_state("networkidle")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(250)
            png = pg.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": W, "height": H})
            out.append(Image.open(io.BytesIO(png)).convert("RGBA"))
        tmp.unlink(missing_ok=True)
        b.close()
    return out


def pct(v, default=50.0):
    try:
        return float(str(v).strip().rstrip("%"))
    except ValueError:
        return default


def crop_boxes(img, s, n):
    """Restituisce n riquadri (x0, y0, x1, y1) in proporzione 9:16 che scorrono o si avvicinano."""
    iw, ih = img.size
    px, py = [pct(p) for p in (s.get("posizione", "50% 50%").split() + ["50%"])[:2]]
    base_h = min(ih, iw * H / W)
    base_w = base_h * W / H
    mov = s.get("movimento") or ("pan-destra" if iw > ih else "zoom-in")
    boxes = []
    for k in range(n):
        t = k / max(1, n - 1)
        t = t * t * (3 - 2 * t)  # partenza e arrivo dolci
        if mov.startswith("zoom"):
            z = 1 + 0.10 * (t if mov == "zoom-in" else 1 - t)
            w, h = base_w / z, base_h / z
            cx = min(max(iw * px / 100, w / 2), iw - w / 2)
            cy = min(max(ih * py / 100, h / 2), ih - h / 2)
        else:
            w, h = base_w, base_h
            span = min(iw - w, w * 0.45)  # scorrimento lento: al massimo meta' inquadratura
            cx0 = min(max(iw * px / 100, w / 2 + span / 2), iw - w / 2 - span / 2)
            cx = cx0 + (t - 0.5) * span * (1 if mov == "pan-destra" else -1)
            cy = min(max(ih * py / 100, h / 2), ih - h / 2)
        boxes.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    return boxes


def main(spec_path):
    spec = json.loads(pathlib.Path(spec_path).read_text())
    scene = list(spec["scene"])
    if spec.get("chiusura"):
        scene.append({"_chiusura": True, "durata": 2.5})
    overlays = render_overlays(scene)
    out_dir = ROOT / "grafiche"
    mp4 = out_dir / f"{spec['nome']}.mp4"
    cover = out_dir / f"{spec['nome']}-copertina.jpg"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
         "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(mp4)], stdin=subprocess.PIPE)
    fade_n = int(FADE * FPS)
    prev_tail = None
    total = 0
    for i, (s, ov) in enumerate(zip(scene, overlays)):
        dur = float(s.get("durata", 3.5 if i == 0 else 3))
        n = int(dur * FPS) + (fade_n if i < len(scene) - 1 else 0)
        if s.get("_chiusura"):
            frames = (Image.new("RGB", (W, H), (43, 29, 19)) for _ in range(n))
        else:
            img = Image.open(ROOT / s["foto"]).convert("RGB")
            frames = (img.resize((W, H), Image.LANCZOS, box=b) for b in crop_boxes(img, s, n))
        tail = []
        for k, fr in enumerate(frames):
            # il testo entra dopo la dissolvenza (in 0,4 s) ed esce prima della foto successiva
            a = 1.0 if i == 0 else min(1.0, max(0.0, (k - fade_n) / (FPS * 0.4)))
            if i < len(scene) - 1 and k >= n - fade_n:
                a = min(a, (n - k) / (fade_n + 1))
            if a >= 1:
                o = ov
            else:
                o = ov.copy()
                o.putalpha(ov.getchannel("A").point(lambda v: int(v * a)))
            fr = Image.alpha_composite(fr.convert("RGBA"), o).convert("RGB")
            if i == 0 and k == 0:
                fr.save(cover, quality=92, optimize=True)
            if prev_tail is not None and k < len(prev_tail):
                fr = Image.blend(prev_tail[k], fr, (k + 1) / (len(prev_tail) + 1))
            if i < len(scene) - 1 and k >= n - fade_n:
                tail.append(fr)
                continue
            ff.stdin.write(fr.tobytes())
            total += 1
        prev_tail = tail or None
    ff.stdin.close()
    if ff.wait() != 0:
        sys.exit("ffmpeg non e' riuscito a creare il video")
    print(f"{mp4.relative_to(ROOT)}  ({total / FPS:.1f} s)")
    print(cover.relative_to(ROOT))


if __name__ == "__main__":
    main(sys.argv[1])
