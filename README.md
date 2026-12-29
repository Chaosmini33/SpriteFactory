# SpriteFactory

A Python desktop studio and headless CLI that turns code-defined **SpriteScript (`.spx`)** files into crisp pixel art, supersampled high-detail sprites, animated spritesheets, GIFs, and ZIP bundles with `metadata.json`.

Built so both humans and AI assistants can author and tweak animated sprites, multi-direction vehicles, and seamless tiles purely in readable code.

## Features

- **SpriteScript (`.spx`) DSL**: Loops, variables, helper functions, conditionals, `#hex` palettes, named `variant` overrides, `static` / `layer` bases, and `state` delta animations (`from "static"`).
- **Pixel Art & Higher-Detail Sprites**: Crisp `1×` pixel art by default, or `supersample 2..4` with smooth Lanczos downscaling, gradients, and radial glows.
- **Seamless Tiling**: `seamless true` automatically wraps all drawing operations across edges — previewable live in **3×3 Seamless** mode.
- **PySide6 Studio GUI**: Syntax-highlighted code editor with live line numbers & clickable errors, auto-compile preview, playback controls (Play/Pause, FPS, Ping-Pong, Scrubber, All-Rows view), clickable Spritesheet tab, built-in Language Reference, and one-click **Copy AI Prompt**.
- **Headless CLI**: Export directly from `.spx` files for scripts and AI pipelines.

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Launch the Studio GUI
```bash
python main.py
python main.py examples/01_hover_drone.spx
```

### Headless CLI Export
```bash
# Spritesheet PNG
python main.py build examples/01_hover_drone.spx -o output/drone_drive.png --state drive --format sheet

# Animated GIF
python main.py build examples/02_plasma_generator.spx -o output/plasma.gif --state working --format gif --fps 12

# Full ZIP bundle (all variants + metadata.json)
python main.py build examples/01_hover_drone.spx -o output/drone_bundle.zip --format zip --variant all

# Individual frames
python main.py build examples/03_seamless_endland.spx -o output/spore_frames --format frames
```
