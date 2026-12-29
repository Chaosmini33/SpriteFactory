"""Core SpriteScript engine (canvas, lexer, parser, evaluator, exporter)."""

from .canvas import PixelBuffer, hash2, noise2, parse_hex_color, mix_color, darken_color, lighten_color, with_alpha
from .lexer import SpriteSyntaxError
from .evaluator import CompiledProject, CompiledState, SpriteRuntimeError, compile_script
from .exporter import build_spritesheet, export_png, export_gif, export_frames, export_bundle_zip

__all__ = [
    "PixelBuffer",
    "hash2",
    "noise2",
    "parse_hex_color",
    "mix_color",
    "darken_color",
    "lighten_color",
    "with_alpha",
    "SpriteSyntaxError",
    "SpriteRuntimeError",
    "CompiledProject",
    "CompiledState",
    "compile_script",
    "build_spritesheet",
    "export_png",
    "export_gif",
    "export_frames",
    "export_bundle_zip",
]
