#!/usr/bin/env python3
"""
Portable build script for Fangzhou Wireframe VI 5.0.
Usage (from repo root):
  python3 scripts/build_vi.py                # Fast pure-stdlib rebuild from templates/ -> index.html & manual.html
  python3 scripts/build_vi.py --regen-logos  # Also regenerate 标志导出_线框新标/ PNGs & SVGs (requires pillow + numpy)
"""
import argparse, base64, io, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TPL_DIR = ROOT / "templates"
ORIG_DIR = ROOT / "assets" / "logos"
OUT_WIRE = ROOT / "标志导出_线框新标"

EMB = [
    (55, 0, 89, 55), (161, 0, 88, 55), (1, 55, 54, 55), (249, 55, 55, 55),
    (55, 111, 89, 54), (161, 111, 88, 54), (1, 166, 54, 53), (249, 166, 55, 53),
]

PATTERNS = {
    "__FONT_DISP__": r'font-family:\s*"FZDisplay";\s*src:\s*url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)',
    "__FONT_READ__": r'font-family:\s*"FZReading";\s*src:\s*url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)',
    "__LOGO10__": r'\.lg-hl\s*\{\s*background-image:\s*url\(data:image/png;base64,([A-Za-z0-9+/=]+)\);',
    "__LOGO2__": r'\.lg-hd\s*\{\s*background-image:\s*url\(data:image/png;base64,([A-Za-z0-9+/=]+)\);',
    "__LOGO9__": r'\.lg-sl\s*\{\s*background-image:\s*url\(data:image/png;base64,([A-Za-z0-9+/=]+)\);',
    "__M10__": r'\.lg-hl::after\s*\{\s*-webkit-mask-image:\s*url\(data:image/png;base64,([A-Za-z0-9+/=]+)\);',
    "__M2__": r'\.lg-hd::after\s*\{\s*-webkit-mask-image:\s*url\(data:image/png;base64,([A-Za-z0-9+/=]+)\);',
    "__M9__": r'\.lg-sl::after\s*\{\s*-webkit-mask-image:\s*url\(data:image/png;base64,([A-Za-z0-9+/=]+)\);',
}


def extract_existing_assets(index_html: str) -> dict:
    assets = {}
    for key, pat in PATTERNS.items():
        m = re.search(pat, index_html)
        if not m:
            raise RuntimeError(f"Could not extract {key} from existing index.html")
        b64 = m.group(1)
        raw = base64.b64decode(b64, validate=True)
        assert len(raw) > 1000, f"Extracted {key} unexpectedly small ({len(raw)}B)"
        assets[key] = b64
    return assets


def regen_wireframe_logos() -> dict:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    OUT_WIRE.mkdir(parents=True, exist_ok=True)

    def draw_wire_mask(W, H, ox=0.0, oy=0.0, scale=1.0, stroke=5.8, rx=6.0, ss=4):
        im = Image.new("L", (W * ss, H * ss), 0)
        dr = ImageDraw.Draw(im)
        lw = max(1, int(round(stroke * scale * ss)))
        rad = max(1, int(round(rx * scale * ss)))
        pad = (stroke * 0.25) * scale * ss
        for bx, by, bw, bh in EMB:
            x0 = (ox + bx) * scale * ss + pad
            y0 = (oy + by) * scale * ss + pad
            x1 = (ox + bx + bw) * scale * ss - pad
            y1 = (oy + by + bh) * scale * ss - pad
            dr.rounded_rectangle([x0, y0, x1, y1], radius=rad, outline=255, width=lw)
        return im.resize((W, H), Image.LANCZOS)

    def hex_rgb(h):
        h = h.lstrip("#")
        return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float32)

    def grad_rgb(W, H, stops, angle_deg=16.0):
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        rad = np.deg2rad(angle_deg)
        proj = (xx / max(1, W - 1)) * np.cos(rad) + (yy / max(1, H - 1)) * np.sin(rad)
        t = np.clip((proj - proj.min()) / max(1e-5, proj.max() - proj.min()), 0.0, 1.0)
        rgb = np.zeros((H, W, 3), dtype=np.float32)
        pts = [p for p, _ in stops]
        cols = [hex_rgb(c) for _, c in stops]
        for i in range(len(stops) - 1):
            p0, p1, c0, c1 = pts[i], pts[i + 1], cols[i], cols[i + 1]
            u = np.clip((t - p0) / max(1e-5, p1 - p0), 0.0, 1.0)
            sel = (t >= p0) & (t <= p1 if i == len(stops) - 2 else t < p1)
            for ch in range(3):
                rgb[:, :, ch] = np.where(sel, c0[ch] * (1 - u) + c1[ch] * u, rgb[:, :, ch])
        return np.clip(rgb, 0, 255).astype(np.uint8)

    updated = {}
    specs = [
        ("10", False, False, "10_线框_横版浅色.png", "__LOGO10__", "__M10__"),
        ("2",  True,  False, "2_线框_横版深色.png",  "__LOGO2__",  "__M2__"),
        ("9",  False, True,  "9_线框_竖版浅色.png",  "__LOGO9__",  "__M9__"),
        ("1",  True,  True,  "1_线框_竖版深色.png",  None,         None),
    ]
    for ver, is_dark, is_vert, fname, k_base, k_mask in specs:
        orig = Image.open(ORIG_DIR / f"{ver}.png").convert("RGBA")
        W, H = orig.size
        arr = np.array(orig, dtype=np.float32)
        r, b, a = arr[:, :, 0], arr[:, :, 2], arr[:, :, 3]
        yy, xx = np.mgrid[0:H, 0:W]
        emblem_region = (yy < 225) if is_vert else (xx < 315)
        an_w = np.clip((b - r - 12.0) / 40.0, 0.0, 1.0) * (a > 0) * (~emblem_region)

        base_arr = arr.copy()
        base_arr[emblem_region, 3] = 0.0
        base_arr[:, :, 3] *= 1.0 - np.clip((an_w - 0.15) / 0.55, 0.0, 1.0)
        base_img = Image.fromarray(np.clip(base_arr, 0, 255).astype(np.uint8))

        ox = 133 if is_vert else 0
        stroke = 6.8 if is_dark else 5.8
        wire_m = np.array(draw_wire_mask(W, H, ox=ox, stroke=stroke, rx=6.0, ss=4), dtype=np.float32)
        comb_alpha = np.clip(np.maximum(wire_m, a * np.clip(an_w * 1.35, 0.0, 1.0)), 0, 255).astype(np.uint8)

        mask_rgba = np.zeros((H, W, 4), dtype=np.uint8)
        mask_rgba[:, :, 0:3] = 255
        mask_rgba[:, :, 3] = comb_alpha
        mask_img = Image.fromarray(mask_rgba)

        stops = [(0.0, "#14354E"), (0.52, "#3B858D"), (1.0, "#2E7188")] if is_dark else [
            (0.0, "#C0FBFF"), (0.38, "#2BCFE1"), (0.74, "#8FDCD2"), (1.0, "#2BCFE1")
        ]
        layer = np.zeros((H, W, 4), dtype=np.uint8)
        layer[:, :, 0:3] = grad_rgb(W, H, stops)
        layer[:, :, 3] = comb_alpha

        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if not is_dark:
            glow_a = Image.fromarray(wire_m.astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=4.2))
            ga = np.zeros((H, W, 4), dtype=np.uint8)
            ga[:, :, 0], ga[:, :, 1], ga[:, :, 2] = 43, 207, 225
            ga[:, :, 3] = np.clip(np.array(glow_a, dtype=np.float32) * 0.56, 0, 255).astype(np.uint8)
            out = Image.alpha_composite(out, Image.fromarray(ga))
        out = Image.alpha_composite(out, base_img)
        out = Image.alpha_composite(out, Image.fromarray(layer))
        out.save(OUT_WIRE / fname, "PNG", optimize=True)

        if k_base:
            bb, mb = io.BytesIO(), io.BytesIO()
            base_img.save(bb, "PNG", optimize=True)
            mask_img.save(mb, "PNG", optimize=True)
            updated[k_base] = base64.b64encode(bb.getvalue()).decode("ascii")
            updated[k_mask] = base64.b64encode(mb.getvalue()).decode("ascii")
    return updated


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--regen-logos", action="store_true", help="Regenerate wireframe PNG logos from assets/logos/")
    args = ap.parse_args()

    assets = extract_existing_assets((ROOT / "index.html").read_text("utf-8"))
    if args.regen_logos:
        assets.update(regen_wireframe_logos())

    for tpl_name, out_name in [("deck_template.html", "index.html"), ("v4_template.html", "manual.html")]:
        html = (TPL_DIR / tpl_name).read_text("utf-8")
        for key, val in assets.items():
            if key not in html:
                raise RuntimeError(f"Placeholder {key} missing from templates/{tpl_name}")
            html = html.replace(key, val)
        leftover = re.findall(r"__[A-Z0-9_]+__", html)
        if leftover:
            raise RuntimeError(f"Unreplaced placeholders in {out_name}: {leftover}")
        (ROOT / out_name).write_text(html, "utf-8")
        print(f"BUILT {out_name} ({len(html)} chars)")

    # Validate JS syntax with node if available
    if subprocess.run(["which", "node"], capture_output=True).returncode == 0:
        for page in ["index.html", "manual.html", "assets.html"]:
            scripts = re.findall(r"<script>([\s\S]*?)</script>", (ROOT / page).read_text("utf-8"))
            tmp = pathlib.Path(f"/tmp/fz_check_{page}.js")
            tmp.write_text("\n;\n".join(scripts), "utf-8")
            subprocess.run(["node", "--check", str(tmp)], check=True)
        print("JS syntax check PASSED (index.html, manual.html, assets.html)")


if __name__ == "__main__":
    main()
