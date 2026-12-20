"""Génère les icônes PNG (256x256) et ICO multi-tailles de Rogueh24 Compagnon."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

RACINE = Path(__file__).resolve().parent.parent
ASSETS = RACINE / "assets"


def charger_police(taille: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidat in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
    ):
        p = Path(candidat)
        if p.is_file():
            return ImageFont.truetype(str(p), taille)
    return ImageFont.load_default()


def generer_icone() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    # Rendu en 512x512 puis réduction LANCZOS pour des contours très nets
    s = 512
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Ombre franche façon kit Rogueh24
    draw.rounded_rectangle([38, 44, 490, 496], radius=104, fill=(23, 21, 19, 255))
    # Badge principal rouge Rogueh24 avec bordure encre épaisse
    draw.rounded_rectangle(
        [22, 22, 474, 474],
        radius=104,
        fill=(201, 58, 50, 255),
        outline=(23, 21, 19, 255),
        width=22,
    )
    # Reflet discret en haut (alpha-composite propre)
    reflet = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    rd = ImageDraw.Draw(reflet)
    rd.rounded_rectangle(
        [44, 44, 452, 175],
        radius=72,
        fill=(255, 255, 255, 42),
    )
    img = Image.alpha_composite(img, reflet)
    draw = ImageDraw.Draw(img)

    police = charger_police(206)
    texte = "R24"
    bbox = draw.textbbox((0, 0), texte, font=police)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = (496 - tw) / 2 - bbox[0]
    ty = (496 - th) / 2 - bbox[1] - 4
    draw.text((tx + 6, ty + 8), texte, font=police, fill=(23, 21, 19, 140))
    draw.text((tx, ty), texte, font=police, fill=(255, 255, 255, 255))

    png_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    png_path = ASSETS / "icon.png"
    ico_path = ASSETS / "icon.ico"
    png_256.save(png_path, "PNG")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"OK {png_path} ({png_path.stat().st_size} bytes)")
    print(f"OK {ico_path} ({ico_path.stat().st_size} bytes)")


if __name__ == "__main__":
    generer_icone()
