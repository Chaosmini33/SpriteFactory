# SpriteScript (`.spx`) Specification

SpriteScript is a compact, sandboxed procedural sprite language built for **SpriteFactory**. It lets both humans and AI assistants write clean, editable code to generate pixel art, higher-detail supersampled sprites, multi-direction animations, and seamless tiles.

---

## 1. Header Directives

Can appear inside a `sprite "name" { ... }` block or at the top level:

```spx
sprite "my_sprite" {
    size 64, 64       // width, height in output pixels
    fps 10            // default playback FPS
    seamless false    // true wraps all drawing across canvas edges
    supersample 1     // 1 = crisp pixel art; 2..4 = anti-aliased Lanczos downscale
    layout "auto"     // "auto" | "horizontal" | "vertical" | "grid"
}
```

---

## 2. Comments, Literals & Colors

- Comments: `// line comment` or `# line comment` (note: `#rgb`, `#rgba`, `#rrggbb`, `#rrggbbaa` are parsed as color literals, not comments).
- Numbers: integers (`42`) and floats (`3.14`).
- Booleans: `true`, `false`.
- Strings: `"hello"` or `'hello'`.
- Lists: `[1, 2, 3]`, nested lists `[[x1, y1], [x2, y2], [x3, y3]]`, indexing `list[i]`.

---

## 3. Palettes & Variants

```spx
palette {
    out    = #0b0912
    hull   = #2f3354
    accent = #38e5f5
    glow   = #38e5f580
}

// Variants override palette values without duplicating drawing code
variant "plasma" {
    accent = #f547bc
    glow   = #f547bc80
}
```

Single top-level color definitions also work: `color bg = #112233`.

---

## 4. Layers, `static`, and Delta Animation States

Define reusable base layers with `static { ... }` or `layer "name" { ... }`.
Then define animations with `state "name" { ... }` (alias: `anim "name" { ... }`):

```spx
static {
    rect(16, 20, 32, 24, hull)
    outline(out)
}

state "working" {
    from "static"        // starts each frame with an untouched copy of `static`
    frames 12
    fps 12
    // Built-in loop variables:
    //   f, frame   : 0 .. frames - 1
    //   frames     : total frames in this state
    //   t          : 0.0 .. (frames - 1) / frames
    //   phase      : t * 2 * PI (radians, perfect for seamless loops)
    //   row, rows  : row index & count
    //   dir        : current row_names[row] string
    //   W, width   : sprite width
    //   H, height  : sprite height
    //   PI, TAU    : math constants

    let pulse = sin(phase) * 0.5 + 0.5
    circle(32, 32, 4 + pulse * 2, accent)

    // Frame-specific delta sugar:
    on frame 0..2 { hline(24, 18, 16, #fff) }
    on frame 6    { pixel(32, 16, #ff0) }
}
```

Multi-row (e.g., 4 directions):

```spx
state "drive" {
    from "drone_east"
    frames 6
    rows 4
    row_names ["east", "west", "south", "north"]
    if row == 1 { flip_x() }
}
```

---

## 5. Control Flow & Functions

- Variables: `let x = 10`, reassignment: `x = x + 1`
- Conditionals: `if cond { ... } elif other { ... } else { ... }`
- Ternary: `cond ? a : b`
- Range loops: `for x in 0..16 { ... }` (exclusive), `for x in 0..=15 { ... }` (inclusive), optional `step 2`
- List loops: `for item in [10, 20, 30] { ... }`
- Functions: `fn draw_eye(cx, cy, c) { circle(cx, cy, 2, c) }` with optional `return expr`
- Operators: `+`, `-`, `*`, `/`, `%`, `==`, `!=`, `<`, `<=`, `>`, `>=`, `and`, `or`, `not`

---

## 6. Built-in Functions

### Drawing
| Function | Description |
|---|---|
| `pixel(x, y, c)` / `set(x, y, c)` | Draw a single pixel (alpha-blended) |
| `clear([c])` | Clear canvas (default transparent) |
| `clear_rect(x, y, w, h)` | Erase a rectangle back to transparent |
| `rect(x, y, w, h, c)` | Filled rectangle |
| `rect_outline(x, y, w, h, c)` | 1px rectangle outline |
| `hline(x, y, len, c)` / `vline(x, y, len, c)` | Horizontal / vertical line |
| `line(x0, y0, x1, y1, c[, thickness])` | Bresenham line |
| `circle(cx, cy, r, c)` / `circle_outline(cx, cy, r, c)` | Filled / outlined circle |
| `ellipse(cx, cy, rx, ry, c)` / `ellipse_outline(...)` | Filled / outlined ellipse |
| `poly([[x, y], ...], c)` | Filled polygon |
| `gradient_rect(x, y, w, h, c1, c2, "v"\|"h")` | Linear gradient rectangle |
| `radial_glow(cx, cy, r, c)` | Smooth quadratic radial alpha glow |
| `outline(c)` | 4-neighbor pixel outline around non-transparent pixels |
| `shadow(dx, dy[, c])` | Casts silhouette behind existing pixels |
| `shift(dx, dy)` | Shift buffer (wraps if `seamless true`) |
| `flip_x()` / `flip_y()` | Mirror buffer horizontally / vertically |
| `replace_color(old_c, new_c)` | Swap matching color across buffer |
| `blit("layer_or_state"[, dx, dy])` | Composite another layer/state onto canvas |

### Color
`rgb(r, g, b)`, `rgba(r, g, b, a)`, `alpha(c, a)`, `mix(c1, c2, t)`, `darken(c[, t])`, `lighten(c[, t])`

### Math & Procedural
`sin`, `cos`, `tan`, `sqrt`, `abs`, `floor`, `ceil`, `round`, `min`, `max`, `clamp(v, lo, hi)`, `lerp(a, b, t)`, `hypot(dx, dy)`, `hash2(x, y[, seed])`, `noise2(x, y[, seed])`, `len(x)`, `int(x)`, `float(x)`

---

## 7. AI Prompt Template

> Create a SpriteScript (`.spx`) file for SpriteFactory.
> Use a `sprite "name" { size W, H  fps 10  seamless false  supersample 1 }` header, a `palette { ... }` block (plus `variant` blocks if requested), a `static { ... }` or named `layer "..." { ... }` base, and `state "..." { from "static"  frames N ... }` delta animation blocks using loop vars `f`, `frames`, `t`, `phase`, `row`, `rows`, `dir`, `W`, `H`, `PI`, `TAU`.
> Use only built-ins from the SpriteScript spec (`pixel`, `rect`, `circle`, `ellipse`, `poly`, `line`, `gradient_rect`, `radial_glow`, `outline`, `shadow`, `shift`, `flip_x`, `clear_rect`, `replace_color`, `blit`, `mix`, `alpha`, `hash2`, `noise2`, math helpers).
> Output ONLY valid `.spx` code.
