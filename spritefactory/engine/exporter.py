"""Exporters for PNG frames, spritesheets, animated GIFs, and ZIP bundles with JSON metadata."""

from __future__ import annotations

import json
import math
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image

from .evaluator import CompiledState, compile_script


def build_spritesheet(
    state: CompiledState,
    layout: str = "auto",
    grid_cols: int | None = None,
) -> Image.Image:
    """Compose all frames (and rows) of a CompiledState into a single RGBA spritesheet."""
    if not state.grid or not state.grid[0]:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))

    sample = state.grid[0][0].to_pil_image()
    fw, fh = sample.size
    eff_layout = (layout or state.layout or "auto").lower()

    if state.rows > 1 and eff_layout in ("auto", "rows", "horizontal"):
        cols = state.frames
        rows = state.rows
        sheet = Image.new("RGBA", (fw * cols, fh * rows), (0, 0, 0, 0))
        for r in range(rows):
            for f in range(cols):
                img = state.grid[r][f].to_pil_image()
                sheet.paste(img, (f * fw, r * fh))
        return sheet

    flat: list[Image.Image] = []
    for r in range(state.rows):
        for f in range(state.frames):
            flat.append(state.grid[r][f].to_pil_image())

    total = len(flat)
    if eff_layout == "vertical":
        cols, rows = 1, total
    elif eff_layout == "grid":
        cols = max(1, grid_cols or math.ceil(math.sqrt(total)))
        rows = math.ceil(total / cols)
    else:  # auto / horizontal
        cols, rows = total, 1

    sheet = Image.new("RGBA", (fw * cols, fh * rows), (0, 0, 0, 0))
    for idx, img in enumerate(flat):
        c = idx % cols
        r = idx // cols
        sheet.paste(img, (c * fw, r * fh))
    return sheet


def export_png(image: Image.Image, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out, format="PNG")
    return out


def _rgba_to_gif_frame(img: Image.Image) -> Image.Image:
    """Convert an RGBA image to a palette GIF frame preserving 1-bit transparency."""
    rgba = img.convert("RGBA")
    alpha = rgba.split()[3]
    # Quantize RGB using 255 colors so index 255 stays reserved for transparency
    rgb = rgba.convert("RGB")
    pal_img = rgb.quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    palette = pal_img.getpalette() or []
    if len(palette) < 256 * 3:
        palette.extend([0] * (256 * 3 - len(palette)))
    palette[255 * 3 : 255 * 3 + 3] = [0, 0, 0]
    pal_img.putpalette(palette)
    mask = alpha.point(lambda a: 255 if a < 128 else 0, mode="1")
    pal_img.paste(255, mask)
    pal_img.info["transparency"] = 255
    return pal_img


def export_gif(
    state: CompiledState,
    path: str | Path,
    row: int = 0,
    fps: int | None = None,
) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = max(0, min(row, state.rows - 1))
    use_fps = max(1, fps if fps is not None else state.fps)
    duration_ms = max(20, int(round(1000.0 / use_fps)))
    frames = [_rgba_to_gif_frame(buf.to_pil_image()) for buf in state.grid[r]]
    if not frames:
        raise ValueError("Cannot export GIF with 0 frames")
    frames[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=0,
        disposal=2,
        transparency=255,
    )
    return out


def export_frames(state: CompiledState, out_dir: str | Path, prefix: str | None = None) -> list[Path]:
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    pref = prefix or state.name
    written: list[Path] = []
    for r in range(state.rows):
        for f in range(state.frames):
            img = state.grid[r][f].to_pil_image()
            if state.rows > 1:
                fname = f"{pref}_r{r}_{state.row_names[r]}_f{f:02d}.png"
            else:
                fname = f"{pref}_f{f:02d}.png"
            p = folder / fname
            img.save(p, format="PNG")
            written.append(p)
    return written


def _pil_to_png_bytes(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def export_bundle_zip(
    source: str,
    zip_path: str | Path,
    all_variants: bool = False,
    layout: str = "auto",
    active_variant: str = "default",
    grid_cols: int | None = None,
) -> Path:
    out = Path(zip_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    base_proj = compile_script(source, variant=active_variant)
    variant_list = base_proj.variants if all_variants else [active_variant]

    metadata: dict[str, object] = {
        "name": base_proj.name,
        "frame_size": [base_proj.width, base_proj.height],
        "fps": base_proj.fps,
        "seamless": base_proj.seamless,
        "supersample": base_proj.supersample,
        "variants": {},
    }

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for var in variant_list:
            proj = base_proj if var == active_variant else compile_script(source, variant=var)
            var_suffix = "" if var == "default" else f"_{var}"
            var_meta: dict[str, object] = {}
            for state_name, st in proj.states.items():
                sheet = build_spritesheet(st, layout=layout, grid_cols=grid_cols)
                sheet_fname = f"{proj.name}{var_suffix}_{state_name}_{sheet.width}x{sheet.height}.png"
                zf.writestr(sheet_fname, _pil_to_png_bytes(sheet))

                static_fname = None
                if st.frames > 1 or st.rows > 1:
                    first_img = st.grid[0][0].to_pil_image()
                    static_fname = f"{proj.name}{var_suffix}_{state_name}_frame0_{first_img.width}x{first_img.height}.png"
                    zf.writestr(static_fname, _pil_to_png_bytes(first_img))

                var_meta[state_name] = {
                    "frames": st.frames,
                    "rows": st.rows,
                    "row_names": st.row_names,
                    "fps": st.fps,
                    "sheet_file": sheet_fname,
                    "sheet_size": [sheet.width, sheet.height],
                    "frame0_file": static_fname,
                }
            metadata["variants"][var] = var_meta  # type: ignore[index]

        zf.writestr("metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False))

    return out
