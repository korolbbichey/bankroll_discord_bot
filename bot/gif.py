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
    colors = colors[:255 * 3]
    image = Image.new("P", (1, 1))
    # the free indices, CLEAR among them, repeat the first colour: a pixel that lands on CLEAR is moved to index 0
    # (see _indexed), which looks the same. A made-up colour there would show up in dithered photos.
    image.putpalette(colors + colors[:3] * (256 - len(colors) // 3))
    return image


Box = tuple[int, int, int, int]


def _indexed(frame: Image.Image, shared: Image.Image, dithered: list[Box]) -> Image.Image:
    image = frame.convert("RGB")
    indexed = image.quantize(palette=shared, dither=Image.Dither.NONE)
    for box in dithered:  # soft light and photos get dithered there, or they fall into steps; elsewhere it costs bytes
        indexed.paste(image.crop(box).quantize(palette=shared, dither=Image.Dither.FLOYDSTEINBERG), box[:2])
    data = indexed.tobytes()
    if bytes([CLEAR]) in data:  # CLEAR means "see-through" in the later frames: use index 0, the same colour
        fixed = Image.frombytes("P", indexed.size, data.replace(bytes([CLEAR]), b"\x00"))
        fixed.putpalette(indexed.getpalette())
        indexed = fixed
    return indexed


def encode(frames: list[Image.Image], durations: list[int], shared: Image.Image, loop: bool,
           dithered: Box | list[Box] | None = None) -> bytes:
    """
    frames are RGB images of one size; loop=False plays once and stays on the last frame. dithered is a box
    (left, top, right, bottom), or a list of them, holding soft gradients or photos. A dithered box that is the
    same in every frame stays the same, so it costs nothing after the first frame.
    """
    boxes = [] if dithered is None else [dithered] if isinstance(dithered[0], int) else list(dithered)
    indexed = [_indexed(frame, shared, boxes) for frame in frames]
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
