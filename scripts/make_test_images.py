from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def make_text_image(path, text):
    img = Image.new("RGB", (600, 300), color="white")
    draw = ImageDraw.Draw(img)

    # Use default PIL font
    draw.text((30, 120), text, fill="black")

    img.save(path)
    print(f"Created: {path}")


def make_color_image(path):
    img = Image.new("RGB", (600, 300), color=(50, 120, 200))
    img.save(path)
    print(f"Created: {path}")


def make_shapes_image(path):
    img = Image.new("RGB", (600, 300), color="white")
    d = ImageDraw.Draw(img)
    d.rectangle((50, 50, 550, 250), outline="black", width=5)
    d.ellipse((200, 75, 400, 225), fill=(255, 150, 0))
    img.save(path)
    print(f"Created: {path}")


def main():
    test_dir = Path("test_images")
    test_dir.mkdir(exist_ok=True)

    make_text_image(test_dir / "hello_world.png", "Hello world from OCR")
    make_text_image(test_dir / "famous_quote.png", "A journey of a thousand miles")

    make_color_image(test_dir / "blue_block.png")
    make_shapes_image(test_dir / "orange_circle.png")


if __name__ == "__main__":
    main()
