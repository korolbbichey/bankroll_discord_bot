"""
Small animated GIFs from Pillow frames. All frames share one palette, and every frame after the first keeps only
the pixels that changed (the rest is see-through, so the frame below shows): a card with a little snow falling on
it costs a few hundred KB instead of megabytes.
"""

import io

from PIL import Image, ImageChops

CLEAR = 255  # the see-through colour index


def palette(parts: list[tuple[Image.Image, int]]) -> Image.Image:
    """
    One palette from several parts of the picture, each with its share of the 255 colours: a soft background needs
    many shades of its own or it shows rings, and small bright things would otherwise get none.
    """
    colors = []
    for part, count in parts:
        quantized = part.convert("RGB").quantize(colors=count, method=Image.Quantize.MEDIANCUT,
                                                 dither=Image.Dither.NONE)
        colors += quantized.getpalette()[:count * 3]
    image = Image.new("P", (1, 1))
    # the free indices get a colour no pixel is near, so nothing turns see-through by being closest to it
    image.putpalette(colors + [255, 0, 255] * (256 - len(colors) // 3))
    return image


def _indexed(frame: Image.Image, shared: Image.Image, dithered: tuple[int, int, int, int] | None) -> Image.Image:
    image = frame.convert("RGB")
    indexed = image.quantize(palette=shared, dither=Image.Dither.NONE)
    if dithered:  # soft light gets dithered there, or it falls into steps; elsewhere it would only cost bytes
        indexed.paste(image.crop(dithered).quantize(palette=shared, dither=Image.Dither.FLOYDSTEINBERG), dithered[:2])
    return indexed


def encode(frames: list[Image.Image], durations: list[int], shared: Image.Image, loop: bool,
           dithered: tuple[int, int, int, int] | None = None) -> bytes:
    """
    frames are RGB images of one size; loop=False plays once and stays on the last frame. dithered is a box
    (left, top, right, bottom) where soft gradients move.
    """
    indexed = [_indexed(frame, shared, dithered) for frame in frames]
    sparse = [indexed[0]]
    for before, now in zip(indexed, indexed[1:]):
        numbers = [Image.frombytes("L", now.size, image.tobytes()) for image in (before, now)]  # colour indices
        changed = ImageChops.difference(*numbers).point(lambda v: 255 if v else 0)
        frame = Image.new("P", now.size, CLEAR)
        frame.putpalette(now.getpalette())
        frame.paste(now, mask=changed)
        sparse.append(frame)
    out = io.BytesIO()
    extra = {"loop": 0} if loop else {}
    sparse[0].save(out, format="GIF", save_all=True, append_images=sparse[1:], duration=durations, optimize=False,
                   disposal=1, transparency=CLEAR, **extra)
    return out.getvalue()
