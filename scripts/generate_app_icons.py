"""Generate and validate OnePortfolio brand icon derivatives.

``portfolio_app/static/icons/favicon.svg`` is the single geometric source.
The master contains the O and its separate upper-right allocation segment.
This script derives light/dark SVG variants, ICO frames, and installed-app
compositions from that same vector source. A small
standard-library scanline renderer keeps generation independent of a browser
or third-party image package.
"""

from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import math
import re
import struct
import tempfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
ICONS_DIR = ROOT / "portfolio_app" / "static" / "icons"
MASTER_SVG = ICONS_DIR / "favicon.svg"
# sRGB equivalents of the wordmark foreground and accent in each theme.
LIGHT_COLORS = ("#011B16", "#16745C")
DARK_COLORS = ("#F0EFE6", "#CDF46E")
APP_BACKGROUND = "#F9F8F4"
# Tab chrome can differ from the reported color scheme. Keep each mark on a
# contrasting surface even when a browser reuses a cached icon.
TAB_BACKGROUNDS = {LIGHT_COLORS: "#FFFFFF", DARK_COLORS: "#333333"}
TAB_VIEWBOX = "-4 -4 72 72"
SVG_VARIANTS = {
    ICONS_DIR / "favicon-light.svg": LIGHT_COLORS,
    ICONS_DIR / "favicon-dark.svg": DARK_COLORS,
}
TARGET_SURFACES = {
    MASTER_SVG: ("#FFFFFF", APP_BACKGROUND),
    ICONS_DIR / "favicon-light.svg": ("#FFFFFF", APP_BACKGROUND),
    ICONS_DIR / "favicon-dark.svg": ("#333333", "#383D3B", "#071611"),
}
APP_PNGS = {
    "apple-touch-icon.png": 180,
    "android-chrome-192x192.png": 192,
    "android-chrome-512x512.png": 512,
}
ICO_SIZES = (16, 32, 48)
REFERENCE_SIZES = (16, 18, 20, 24, 32, 48, 180, 192, 512)
MARK_PARTS = ("oneportfolio-o", "allocation")
SUPERSAMPLE = 4


class IconValidationError(RuntimeError):
    pass


def inspect_svg(svg_path: Path) -> dict[str, object]:
    """Validate the deliberately small master/variant SVG contract."""
    source = svg_path.read_text(encoding="utf-8")
    return inspect_svg_text(source, svg_path.name)


def inspect_svg_text(source: str, source_name: str) -> dict[str, object]:
    """Validate an SVG source string against the brand geometry contract."""
    if "base64" in source.lower() or re.search(r"<\s*image\b", source, re.I):
        raise IconValidationError(f"{source_name} embeds raster content")
    root = ET.fromstring(source)
    view_box = root.attrib.get("viewBox", "")
    backing = None
    if view_box == TAB_VIEWBOX and len(root) and root[0].tag.endswith("}rect"):
        backing = root[0]
        root.remove(backing)
    elif view_box != "0 0 64 64":
        raise IconValidationError(f"{source_name} has an unexpected viewBox")

    if (len(root) != 2 or any(not part.tag.endswith("}path") or len(part)
                              for part in root)
            or tuple(part.get("data-brand-mark") for part in root) != MARK_PARTS):
        raise IconValidationError(f"{source_name} must contain only the O and allocation paths")
    if any(key in element.attrib for element in root.iter()
           for key in ("transform", "mask", "clip-path", "filter", "style", "stroke", "opacity")):
        raise IconValidationError(f"{source_name} must use plain filled paths")

    colors = tuple(part.get("fill", "") for part in root)
    if colors not in (LIGHT_COLORS, DARK_COLORS):
        raise IconValidationError(f"{source_name} has incorrect wordmark colors")

    if backing is not None and (len(backing) or backing.attrib != {
        "x": "-4", "y": "-4", "width": "72", "height": "72", "rx": "18",
        "fill": TAB_BACKGROUNDS[colors],
    }):
        raise IconValidationError(f"{source_name} has an incorrect tab background")

    paths = tuple(part.get("d", "") for part in root)
    # Preserve the four-unit breaks in the master artwork.
    for data, bounds, ends in zip(paths, ((2, 1, 62, 63), (34, 1, 62, 28)),
                                  (((30, 1), (30, 7), (62, 32), (46, 32)),
                                   ((34, 1), (34, 7), (62, 28), (46, 28)))):
        if not data.endswith("Z") or len(data) > 500:
            raise IconValidationError(f"{source_name} has invalid path data")
        contours = _path_contours(data)
        if len(contours) != 1 or not all(point in contours[0] for point in ends):
            raise IconValidationError(f"{source_name} has incorrect segment breaks")
        xs, ys = zip(*contours[0])
        if (min(xs), min(ys), max(xs), max(ys)) != bounds:
            raise IconValidationError(f"{source_name} has incorrect segment bounds")
    return {"viewBox": view_box, "colors": colors, "paths": paths}


def svg_variant(svg_text: str, colors: tuple[str, str]) -> str:
    """Keep the approved master geometry identical for both browser themes."""
    info = inspect_svg_text(svg_text, "master")
    for original, target in zip(info["colors"], colors):
        svg_text = svg_text.replace(f'fill="{original}"', f'fill="{target}"')
    backing = (f'<rect x="-4" y="-4" width="72" height="72" rx="18" '
               f'fill="{TAB_BACKGROUNDS[colors]}"/>')
    return (svg_text.replace('viewBox="0 0 64 64"', f'viewBox="{TAB_VIEWBOX}"')
            .replace('<path ', backing + '\n  <path ', 1))


def generate_svg_variants() -> None:
    master_text = MASTER_SVG.read_text(encoding="utf-8")
    for svg_path, colors in SVG_VARIANTS.items():
        svg_path.write_text(
            svg_variant(master_text, colors),
            encoding="utf-8",
        )


def _hex_rgb(color: str) -> tuple[int, int, int]:
    value = color[1:] if color.startswith("#") else color
    if len(value) != 6:
        raise IconValidationError(f"Expected a six-digit hex color: {color!r}")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def _relative_luminance(color: str) -> float:
    channels = []
    for value in _hex_rgb(color):
        normalized = value / 255
        channels.append(
            normalized / 12.92
            if normalized <= 0.04045
            else ((normalized + 0.055) / 1.055) ** 2.4
        )
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(first: str, second: str) -> float:
    lighter, darker = sorted(
        (_relative_luminance(first), _relative_luminance(second)),
        reverse=True,
    )
    return (lighter + 0.05) / (darker + 0.05)


def _path_contours(path_data: str) -> list[list[tuple[float, float]]]:
    """Flatten the master path's absolute SVG commands to scanline contours."""
    commands = {"M", "L", "H", "V", "Q", "C", "A", "Z"}
    tokens = re.findall(r"[MLHVQCAZ]|-?(?:\d+(?:\.\d*)?|\.\d+)", path_data)
    index = 0
    command = None
    current = (0.0, 0.0)
    start = (0.0, 0.0)
    contour: list[tuple[float, float]] = []
    contours: list[list[tuple[float, float]]] = []

    def number() -> float:
        nonlocal index
        if index >= len(tokens) or tokens[index] in commands:
            raise IconValidationError("Malformed master SVG path")
        value = float(tokens[index])
        index += 1
        return value

    while index < len(tokens):
        if tokens[index] in commands:
            command = tokens[index]
            index += 1
        if command == "M":
            if contour:
                contours.append(contour)
            current = (number(), number())
            start = current
            contour = [current]
            command = "L"
        elif command == "L":
            current = (number(), number())
            contour.append(current)
        elif command == "H":
            current = (number(), current[1])
            contour.append(current)
        elif command == "V":
            current = (current[0], number())
            contour.append(current)
        elif command == "Q":
            p0 = current
            control = (number(), number())
            end = (number(), number())
            for step in range(1, 17):
                t = step / 16
                mt = 1 - t
                contour.append((
                    mt**2 * p0[0] + 2 * mt * t * control[0] + t**2 * end[0],
                    mt**2 * p0[1] + 2 * mt * t * control[1] + t**2 * end[1],
                ))
            current = end
        elif command == "C":
            p0 = current
            p1 = (number(), number())
            p2 = (number(), number())
            p3 = (number(), number())
            for step in range(1, 33):
                t = step / 32
                mt = 1 - t
                contour.append((
                    mt**3 * p0[0]
                    + 3 * mt**2 * t * p1[0]
                    + 3 * mt * t**2 * p2[0]
                    + t**3 * p3[0],
                    mt**3 * p0[1]
                    + 3 * mt**2 * t * p1[1]
                    + 3 * mt * t**2 * p2[1]
                    + t**3 * p3[1],
                ))
            current = p3
        elif command == "A":
            rx = abs(number())
            ry = abs(number())
            rotation = math.radians(number() % 360)
            large_arc = int(number())
            sweep = int(number())
            end = (number(), number())
            if not rx or not ry or large_arc not in (0, 1) or sweep not in (0, 1):
                raise IconValidationError("Master SVG path has an invalid arc")

            cosine = math.cos(rotation)
            sine = math.sin(rotation)
            dx = (current[0] - end[0]) / 2
            dy = (current[1] - end[1]) / 2
            x_prime = cosine * dx + sine * dy
            y_prime = -sine * dx + cosine * dy
            radius_scale = x_prime**2 / rx**2 + y_prime**2 / ry**2
            if radius_scale > 1:
                scale = math.sqrt(radius_scale)
                rx *= scale
                ry *= scale

            numerator = max(
                0,
                rx**2 * ry**2 - rx**2 * y_prime**2 - ry**2 * x_prime**2,
            )
            denominator = rx**2 * y_prime**2 + ry**2 * x_prime**2
            coefficient = 0 if denominator == 0 else math.sqrt(numerator / denominator)
            if large_arc == sweep:
                coefficient = -coefficient
            center_prime_x = coefficient * (rx * y_prime / ry)
            center_prime_y = coefficient * (-ry * x_prime / rx)
            center_x = (
                cosine * center_prime_x
                - sine * center_prime_y
                + (current[0] + end[0]) / 2
            )
            center_y = (
                sine * center_prime_x
                + cosine * center_prime_y
                + (current[1] + end[1]) / 2
            )

            def vector_angle(first: tuple[float, float], second: tuple[float, float]) -> float:
                dot = first[0] * second[0] + first[1] * second[1]
                determinant = first[0] * second[1] - first[1] * second[0]
                return math.atan2(determinant, dot)

            start_vector = (
                (x_prime - center_prime_x) / rx,
                (y_prime - center_prime_y) / ry,
            )
            end_vector = (
                (-x_prime - center_prime_x) / rx,
                (-y_prime - center_prime_y) / ry,
            )
            start_angle = vector_angle((1, 0), start_vector)
            sweep_angle = vector_angle(start_vector, end_vector)
            if not sweep and sweep_angle > 0:
                sweep_angle -= 2 * math.pi
            elif sweep and sweep_angle < 0:
                sweep_angle += 2 * math.pi
            steps = max(8, math.ceil(abs(sweep_angle) / (math.pi / 64)))
            for step in range(1, steps + 1):
                angle = start_angle + sweep_angle * step / steps
                x = rx * math.cos(angle)
                y = ry * math.sin(angle)
                contour.append((
                    cosine * x - sine * y + center_x,
                    sine * x + cosine * y + center_y,
                ))
            current = end
        elif command == "Z":
            if not contour:
                raise IconValidationError("Master SVG path closes an empty contour")
            if contour[-1] != start:
                contour.append(start)
            contours.append(contour)
            contour = []
            current = start
            command = None
        else:
            raise IconValidationError("Master SVG path uses an unsupported command")
    if contour:
        raise IconValidationError("Master SVG path must be closed")
    if not contours:
        raise IconValidationError("Master SVG path has no contours")
    return contours


def _render_alpha(path_data: str, size: int, inset: int = 0) -> list[int]:
    high_size = size * SUPERSAMPLE
    scale = high_size / (64 + 2 * inset)
    contours = [
        [((x + inset) * scale, (y + inset) * scale) for x, y in contour]
        for contour in _path_contours(path_data)
    ]
    mask = bytearray(high_size * high_size)
    for y in range(high_size):
        scan_y = y + 0.5
        crossings: list[float] = []
        for contour in contours:
            for first, second in zip(contour, contour[1:]):
                x1, y1 = first
                x2, y2 = second
                if (y1 > scan_y) == (y2 > scan_y):
                    continue
                crossings.append(x1 + (scan_y - y1) * (x2 - x1) / (y2 - y1))
        crossings.sort()
        if len(crossings) % 2:
            raise IconValidationError("Master SVG path has an invalid fill contour")
        for left, right in zip(crossings[::2], crossings[1::2]):
            start_x = max(0, math.ceil(left - 0.5))
            end_x = min(high_size - 1, math.floor(right - 0.5))
            if end_x >= start_x:
                offset = y * high_size + start_x
                mask[offset:offset + end_x - start_x + 1] = b"\xff" * (
                    end_x - start_x + 1
                )

    alpha: list[int] = []
    sample_count = SUPERSAMPLE * SUPERSAMPLE
    for out_y in range(size):
        for out_x in range(size):
            coverage = 0
            for sample_y in range(SUPERSAMPLE):
                row = (out_y * SUPERSAMPLE + sample_y) * high_size
                start = row + out_x * SUPERSAMPLE
                coverage += sum(mask[start:start + SUPERSAMPLE]) // 255
            alpha.append(round(coverage * 255 / sample_count))
    return alpha


def _render_rounded_rect_alpha(
    size: int,
    *,
    x: float,
    y: float,
    width: float,
    height: float,
    radius: float,
) -> list[int]:
    """Supersample the generated icon's one neutral rounded background."""
    scale = size / 64
    x *= scale
    y *= scale
    width *= scale
    height *= scale
    radius *= scale
    result = []
    for pixel_y in range(size):
        for pixel_x in range(size):
            inside = 0
            for sample_y in range(SUPERSAMPLE):
                point_y = pixel_y + (sample_y + 0.5) / SUPERSAMPLE
                for sample_x in range(SUPERSAMPLE):
                    point_x = pixel_x + (sample_x + 0.5) / SUPERSAMPLE
                    if not (x <= point_x <= x + width and y <= point_y <= y + height):
                        continue
                    clamped_x = min(max(point_x, x + radius), x + width - radius)
                    clamped_y = min(max(point_y, y + radius), y + height - radius)
                    if (point_x - clamped_x) ** 2 + (point_y - clamped_y) ** 2 <= radius**2:
                        inside += 1
            result.append(round(inside * 255 / (SUPERSAMPLE * SUPERSAMPLE)))
    return result


def _rgba_to_png(
    width: int,
    height: int,
    pixels: list[tuple[int, int, int, int]],
) -> bytes:
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            rows.extend(pixels[y * width + x])
    compressed = zlib.compress(bytes(rows), 9)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", binascii.crc32(kind + payload) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )


def _mark_pixels(svg_path: Path, size: int) -> list[tuple[int, int, int, int]]:
    info = inspect_svg(svg_path)
    inset = 4 if info["viewBox"] == TAB_VIEWBOX else 0
    pixels = [(0, 0, 0, 0)] * (size * size)
    for data, color in zip(info["paths"], info["colors"]):
        rgb = _hex_rgb(color)
        for index, alpha in enumerate(_render_alpha(data, size, inset)):
            if alpha:
                if pixels[index][3]:
                    raise IconValidationError(f"{svg_path.name} has overlapping segments")
                pixels[index] = (*rgb, alpha)
    return pixels


def render_png_bytes(svg_path: Path, size: int) -> bytes:
    info = inspect_svg(svg_path)
    if info["viewBox"] != TAB_VIEWBOX:
        raise IconValidationError("Browser icon is missing its contrasting surface")
    background = _hex_rgb(TAB_BACKGROUNDS[info["colors"]])
    tile = _render_rounded_rect_alpha(size, x=0, y=0, width=64, height=64, radius=16)
    pixels = [(*background, alpha) for alpha in tile]
    _paint_mark(pixels, svg_path, size, 0, background)
    return _rgba_to_png(size, size, pixels)


def render_app_icon_png_bytes(size: int, *, opaque: bool = False) -> bytes:
    """Inset the O on ivory. Apple uses an opaque square, Android rounded corners."""
    padding = size // 8
    background = _hex_rgb(APP_BACKGROUND)
    if opaque:
        pixels = [(*background, 255)] * (size * size)
    else:
        tile = _render_rounded_rect_alpha(size, x=2, y=2, width=60, height=60, radius=14)
        pixels = [(*background, alpha) for alpha in tile]
    _paint_mark(pixels, MASTER_SVG, size, padding, background)
    return _rgba_to_png(size, size, pixels)


def _paint_mark(
    pixels: list[tuple[int, int, int, int]], source: Path,
    size: int, padding: int, background: tuple[int, int, int],
) -> None:
    side = size - 2 * padding
    for index, pixel in enumerate(_mark_pixels(source, side)):
        alpha = pixel[3]
        if alpha:
            y, x = divmod(index, side)
            rgb = tuple(round((pixel[c] * alpha + background[c] * (255 - alpha)) / 255)
                        for c in range(3))
            pixels[(padding + y) * size + padding + x] = (*rgb, 255)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png(path: Path) -> tuple[int, int, str, list[tuple[int, int, int, int]]]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise IconValidationError(f"{path.name} is not a PNG")
    pos = 8
    width = height = color_type = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        chunk_type = data[pos + 4:pos + 8]
        chunk_data = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _, _, _ = struct.unpack(
                ">IIBBBBB", chunk_data,
            )
            if bit_depth != 8 or color_type not in (2, 6):
                raise IconValidationError(
                    f"{path.name} uses unsupported PNG format: "
                    f"bit_depth={bit_depth}, color_type={color_type}"
                )
        elif chunk_type == b"IDAT":
            idat.extend(chunk_data)
        elif chunk_type == b"IEND":
            break
    if width is None or height is None or color_type is None:
        raise IconValidationError(f"{path.name} is missing PNG metadata")
    channels = 4 if color_type == 6 else 3
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows: list[bytearray] = []
    offset = 0
    previous = bytearray(stride)
    for _ in range(height):
        filter_type = raw[offset]
        offset += 1
        row = bytearray(raw[offset:offset + stride])
        offset += stride
        for index in range(stride):
            left = row[index - channels] if index >= channels else 0
            up = previous[index]
            up_left = previous[index - channels] if index >= channels else 0
            if filter_type == 1:
                row[index] = (row[index] + left) & 0xFF
            elif filter_type == 2:
                row[index] = (row[index] + up) & 0xFF
            elif filter_type == 3:
                row[index] = (row[index] + ((left + up) // 2)) & 0xFF
            elif filter_type == 4:
                row[index] = (row[index] + _paeth(left, up, up_left)) & 0xFF
            elif filter_type != 0:
                raise IconValidationError(f"{path.name} has bad PNG filter {filter_type}")
        rows.append(row)
        previous = row
    pixels: list[tuple[int, int, int, int]] = []
    mode = "RGBA" if channels == 4 else "RGB"
    for row in rows:
        for index in range(0, len(row), channels):
            if channels == 4:
                pixels.append(tuple(row[index:index + 4]))
            else:
                pixels.append((row[index], row[index + 1], row[index + 2], 255))
    return width, height, mode, pixels


def validate_png(
    path: Path,
    expected_size: int,
    *,
    colors: tuple[str, str] = LIGHT_COLORS,
    installed: bool = False,
    opaque: bool = False,
) -> dict[str, object]:
    """Probe both colors, the open center and both breaks at actual size."""
    width, height, mode, pixels = decode_png(path)
    if (width, height, mode) != (expected_size, expected_size, "RGBA"):
        raise IconValidationError(f"{path.name} has unexpected dimensions or format")
    corners = (0, width - 1, (height - 1) * width, width * height - 1)
    backing = (*_hex_rgb(APP_BACKGROUND if installed else TAB_BACKGROUNDS[colors]), 255)
    if opaque:
        if any(pixel[3] != 255 for pixel in pixels):
            raise IconValidationError(f"{path.name} must be opaque")
        if any(pixels[index] != backing for index in corners):
            raise IconValidationError(f"{path.name} must have ivory exterior backing")
    elif any(pixels[index][3] != 0 for index in corners):
        raise IconValidationError(f"{path.name} must have transparent exterior corners")

    padding = width // 8 if installed else 0
    side = width - 2 * padding

    def probe(x, y):
        if installed:
            return pixels[(padding + y * side // 64) * width + padding + x * side // 64]
        return pixels[((y + 4) * width // 72) * width + (x + 4) * width // 72]

    for x, y, color in ((10, 32, colors[0]), (53, 40, colors[0]), (51, 18, colors[1])):
        if probe(x, y) != (*_hex_rgb(color), 255):
            raise IconValidationError(f"{path.name} loses color at {(x, y)}")
    for x, y in ((32, 32), (32, 4), (54, 30), (56, 30)):
        pixel = probe(x, y)
        # Small breaks can straddle two pixels. Require some backing to show
        # through even when the edge is antialiased.
        tolerance = 128 if side < 32 and y == 4 else 0
        if max(abs(a - b) for a, b in zip(pixel, backing)) > tolerance:
            raise IconValidationError(f"{path.name} loses opening at {(x, y)}")
    return {
        "file": path.name, "size": f"{width}x{height}", "mode": mode,
        "opaque": opaque, "segment_and_gap_probes": "passed",
        "transparent_pixels": sum(pixel[3] == 0 for pixel in pixels),
    }


def bilinear_resize(
    width: int,
    height: int,
    pixels: list[tuple[int, int, int, int]],
    out_size: int,
) -> list[tuple[int, int, int, int]]:
    result = []
    scale_x = width / out_size
    scale_y = height / out_size
    for y in range(out_size):
        source_y = (y + 0.5) * scale_y - 0.5
        y0 = max(0, min(height - 1, int(math.floor(source_y))))
        y1 = max(0, min(height - 1, y0 + 1))
        fy = source_y - y0
        for x in range(out_size):
            source_x = (x + 0.5) * scale_x - 0.5
            x0 = max(0, min(width - 1, int(math.floor(source_x))))
            x1 = max(0, min(width - 1, x0 + 1))
            fx = source_x - x0
            samples = (
                (pixels[y0 * width + x0], (1 - fx) * (1 - fy)),
                (pixels[y0 * width + x1], fx * (1 - fy)),
                (pixels[y1 * width + x0], (1 - fx) * fy),
                (pixels[y1 * width + x1], fx * fy),
            )
            result.append(tuple(
                max(0, min(255, round(sum(pixel[channel] * weight for pixel, weight in samples))))
                for channel in range(4)
            ))
    return result


def validate_cross_size() -> float:
    width, height, _, pixels_512 = decode_png(ICONS_DIR / "android-chrome-512x512.png")
    _, _, _, pixels_192 = decode_png(ICONS_DIR / "android-chrome-192x192.png")
    resized = bilinear_resize(width, height, pixels_512, 192)
    difference = sum(
        sum(abs(first[channel] - second[channel]) for channel in range(4)) / 4
        for first, second in zip(resized, pixels_192)
    ) / len(pixels_192)
    if difference > 10:
        raise IconValidationError(
            f"192px icon differs from resized 512px icon: mean={difference:.3f}"
        )
    return round(difference, 3)


def write_ico(entries: dict[int, Path], ico_path: Path) -> None:
    images = [(size, entries[size].read_bytes()) for size in ICO_SIZES]
    offset = 6 + 16 * len(images)
    with ico_path.open("wb") as file:
        file.write(struct.pack("<HHH", 0, 1, len(images)))
        for size, data in images:
            file.write(struct.pack(
                "<BBBBHHII", size, size, 0, 0, 1, 32, len(data), offset,
            ))
            offset += len(data)
        for _, data in images:
            file.write(data)


def extract_ico_pngs(ico_path: Path, out_dir: Path) -> dict[int, Path]:
    data = ico_path.read_bytes()
    count = struct.unpack("<H", data[4:6])[0]
    result = {}
    for index in range(count):
        width, _, _, _, _, _, size, offset = struct.unpack(
            "<BBBBHHII", data[6 + index * 16:22 + index * 16],
        )
        entry_size = width or 256
        output = out_dir / f"favicon-ico-{entry_size}.png"
        output.write_bytes(data[offset:offset + size])
        result[entry_size] = output
    return result


def inspect_ico(ico_path: Path) -> list[dict[str, object]]:
    data = ico_path.read_bytes()
    reserved, icon_type, count = struct.unpack("<HHH", data[:6])
    if reserved != 0 or icon_type != 1:
        raise IconValidationError("favicon.ico is not an ICO image")
    entries = []
    for index in range(count):
        raw = data[6 + index * 16:22 + index * 16]
        width, height, _, _, planes, bpp, size, offset = struct.unpack(
            "<BBBBHHII", raw,
        )
        png_data = data[offset:offset + size]
        if not png_data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise IconValidationError("ICO entry is not PNG encoded")
        with tempfile.TemporaryDirectory(prefix="oneportfolio-ico-check-") as directory:
            entry_path = Path(directory) / f"favicon-{width}x{height}.png"
            entry_path.write_bytes(png_data)
            validation = validate_png(entry_path, width or 256)
        entries.append({
            "width": width or 256,
            "height": height or 256,
            "planes": planes,
            "bpp": bpp,
            "bytes": size,
            "offset": offset,
            "validation": validation,
        })
    return entries


def generate_rasters() -> None:
    for name, size in APP_PNGS.items():
        (ICONS_DIR / name).write_bytes(render_app_icon_png_bytes(
            size, opaque=name == "apple-touch-icon.png"))
    with tempfile.TemporaryDirectory(prefix="oneportfolio-icons-") as directory:
        generated = {}
        for size in ICO_SIZES:
            output = Path(directory) / f"favicon-{size}.png"
            output.write_bytes(render_png_bytes(
                ICONS_DIR / "favicon-light.svg",
                size,
            ))
            generated[size] = output
        write_ico(generated, ICONS_DIR / "favicon.ico")


def manifest_icons() -> list[dict[str, str]]:
    revision = hashlib.sha256(MASTER_SVG.read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:12]
    return [
        {"src": f"/static/icons/{name}?v={revision}", "sizes": f"{size}x{size}",
         "type": "image/png", "purpose": "any"}
        for name, size in APP_PNGS.items() if name.startswith("android-")
    ]


def generate_manifest() -> None:
    path = ICONS_DIR / "site.webmanifest"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["icons"] = manifest_icons()
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def generate() -> None:
    generate_svg_variants()
    generate_rasters()
    generate_manifest()


def validate() -> None:
    master_text = MASTER_SVG.read_text(encoding="utf-8")
    for svg_path, colors in {MASTER_SVG: LIGHT_COLORS, **SVG_VARIANTS}.items():
        info = inspect_svg(svg_path)
        if svg_path == MASTER_SVG and info["viewBox"] != "0 0 64 64":
            raise IconValidationError("The master must contain only the transparent O")
        if info["colors"] != colors:
            raise IconValidationError(f"{svg_path.name} has incorrect colors")
        expected = master_text if svg_path == MASTER_SVG else svg_variant(master_text, colors)
        if svg_path.read_text(encoding="utf-8") != expected:
            raise IconValidationError(f"{svg_path.name} differs from master geometry")
        contrasts = [contrast_ratio(color, surface)
                     for color in colors for surface in TARGET_SURFACES[svg_path]]
        if min(contrasts) < 4.5:
            raise IconValidationError(f"{svg_path.name} has insufficient contrast")
        print(f"SVG ({svg_path.name}) minimum contrast: {min(contrasts):.2f}")

    for name, size in APP_PNGS.items():
        path = ICONS_DIR / name
        if path.read_bytes() != render_app_icon_png_bytes(size, opaque=name == "apple-touch-icon.png"):
            raise IconValidationError(
                f"{name} is not the deterministic render of the master SVG"
            )
        print("PNG:", validate_png(path, size, installed=True, opaque=name == "apple-touch-icon.png"))
    print("Cross-size mean difference:", validate_cross_size())

    ico_entries = inspect_ico(ICONS_DIR / "favicon.ico")
    if [entry["width"] for entry in ico_entries] != list(ICO_SIZES):
        raise IconValidationError(f"Unexpected ICO sizes: {ico_entries}")
    with tempfile.TemporaryDirectory(prefix="oneportfolio-ico-source-") as directory:
        extracted = extract_ico_pngs(ICONS_DIR / "favicon.ico", Path(directory))
        for size, path in extracted.items():
            if path.read_bytes() != render_png_bytes(
                ICONS_DIR / "favicon-light.svg",
                size,
            ):
                raise IconValidationError(
                    f"favicon.ico {size}px frame does not match the master SVG"
                )
    print("ICO:", ico_entries)

    with tempfile.TemporaryDirectory(prefix="oneportfolio-size-check-") as directory:
        for svg_path, colors in SVG_VARIANTS.items():
            for size in REFERENCE_SIZES:
                rendered = Path(directory) / f"{svg_path.stem}-{size}.png"
                rendered.write_bytes(render_png_bytes(svg_path, size))
                print("Reference:", validate_png(rendered, size, colors=colors))

    manifest_path = ICONS_DIR / "site.webmanifest"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["icons"] != manifest_icons():
        raise IconValidationError("Manifest entries do not match the generated assets")
    for icon in manifest["icons"]:
        if not (ICONS_DIR / icon["src"].split("?")[0].rsplit("/", 1)[-1]).is_file():
            raise IconValidationError(f"Missing manifest asset: {icon['src']}")
    print("Manifest: valid")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate OnePortfolio app icons from "
            "portfolio_app/static/icons/favicon.svg and validate the outputs."
        ),
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="validate existing PNG/ICO/manifest outputs without regenerating files",
    )
    args = parser.parse_args()
    if not args.validate_only:
        generate()
    validate()


if __name__ == "__main__":
    main()
