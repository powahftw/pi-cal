import PIL


DISPLAY_PALETTE = [
    255,
    255,
    255,
    0,
    0,
    0,
    220,
    0,
    0,
] + [0, 0, 0] * 253


def new_palette_image(size, background=0):
    image = PIL.Image.new("P", size, background)
    apply_display_palette(image)
    return image


def apply_display_palette(image):
    if image.mode == "P":
        image.putpalette(DISPLAY_PALETTE)
    return image
