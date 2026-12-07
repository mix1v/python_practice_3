"""Файловый конвертер JPEG в GIF из практической работы № 2."""

from pathlib import Path

from PIL import Image, ImageOps

GIF_COLORS = 256


def convert(source, destination):
    """Проверить JPEG, учесть EXIF и записать однокадровый GIF."""
    source = Path(source)
    destination = Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Input and output must be different files")
    with Image.open(source) as image:
        if image.format != "JPEG":
            raise ValueError("Input must be a JPEG image")
        oriented = ImageOps.exif_transpose(image).convert("RGB")
        palette = oriented.quantize(colors=GIF_COLORS)
        destination.parent.mkdir(parents=True, exist_ok=True)
        palette.save(destination, format="GIF")
