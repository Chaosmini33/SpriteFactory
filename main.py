"""SpriteFactory entry point: launches PySide6 Studio GUI or runs headless CLI build."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from spritefactory.engine.evaluator import SpriteRuntimeError, compile_script
from spritefactory.engine.exporter import (
    build_spritesheet,
    export_bundle_zip,
    export_frames,
    export_gif,
    export_png,
)
from spritefactory.engine.lexer import SpriteSyntaxError


def run_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="spritefactory build",
        description="Compile a SpriteScript (.spx) file headlessly to PNG, spritesheet, GIF, frames, or ZIP.",
    )
    parser.add_argument("input", help="Input .spx file")
    parser.add_argument("-o", "--output", required=True, help="Output file or directory path")
    parser.add_argument(
        "--format",
        choices=["sheet", "png", "gif", "frames", "zip"],
        default="sheet",
        help="Output format (default: sheet)",
    )
    parser.add_argument("--state", default=None, help="State name to export (default: first state)")
    parser.add_argument("--variant", default="default", help="Variant name or 'all' (for zip)")
    parser.add_argument(
        "--layout",
        choices=["auto", "horizontal", "vertical", "grid"],
        default="auto",
        help="Spritesheet layout",
    )
    parser.add_argument("--cols", type=int, default=None, help="Column count when --layout grid")
    parser.add_argument("--row", type=int, default=0, help="Row index for png/gif export")
    parser.add_argument("--frame", type=int, default=0, help="Frame index for png export")
    parser.add_argument("--fps", type=int, default=None, help="Override FPS for GIF export")
    args = parser.parse_args(argv)

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"Error: input file not found: {in_path}", file=sys.stderr)
        return 1

    source = in_path.read_text(encoding="utf-8")
    try:
        if args.format == "zip":
            all_vars = args.variant == "all"
            active_var = "default" if all_vars else args.variant
            out = export_bundle_zip(
                source,
                args.output,
                all_variants=all_vars,
                layout=args.layout,
                active_variant=active_var,
                grid_cols=args.cols,
            )
            print(f"ZIP exported: {out}")
            return 0

        proj = compile_script(source, variant=args.variant)
        if args.state:
            if args.state not in proj.states:
                print(
                    f"Error: state {args.state!r} not found. Available: {', '.join(proj.states.keys())}",
                    file=sys.stderr,
                )
                return 1
            st = proj.states[args.state]
        else:
            st = next(iter(proj.states.values()))

        if args.format == "sheet":
            sheet = build_spritesheet(st, layout=args.layout, grid_cols=args.cols)
            out = export_png(sheet, args.output)
            print(f"Spritesheet exported ({sheet.width}x{sheet.height}): {out}")
        elif args.format == "png":
            r = max(0, min(args.row, st.rows - 1))
            f = max(0, min(args.frame, st.frames - 1))
            img = st.grid[r][f].to_pil_image()
            out = export_png(img, args.output)
            print(f"PNG exported ({img.width}x{img.height}): {out}")
        elif args.format == "gif":
            out = export_gif(st, args.output, row=args.row, fps=args.fps)
            print(f"GIF exported ({st.frames} frames): {out}")
        elif args.format == "frames":
            written = export_frames(st, args.output, prefix=f"{proj.name}_{st.name}")
            print(f"Exported {len(written)} frame PNGs to {args.output}")
        return 0
    except (SpriteSyntaxError, SpriteRuntimeError) as exc:
        print(f"Compile error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1


def run_gui(initial_file: str | None = None) -> int:
    from PySide6.QtWidgets import QApplication
    from spritefactory.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("SpriteFactory")
    window = MainWindow(initial_file=initial_file)
    window.show()
    return app.exec()


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "build":
        return run_cli(args[1:])
    if args and args[0] in ("-h", "--help"):
        print("Usage:")
        print("  python main.py [file.spx]                      Launch SpriteFactory Studio GUI")
        print("  python main.py build <file.spx> -o <out> ...   Headless CLI export")
        return 0
    initial = args[0] if args else None
    return run_gui(initial)


if __name__ == "__main__":
    raise SystemExit(main())
