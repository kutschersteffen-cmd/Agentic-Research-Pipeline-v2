"""Draws a logo for every company with an ISIN, as a folder that `arp db logos load` reads (spec company-logos).

    python scripts/draw_logos.py <folder>

For trying and measuring ARP with logos: real ones are trademarks and stay out of this repository."""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from zlib import crc32

from PIL import Image, ImageDraw
from sqlalchemy import func, select

from arp.config import get_settings
from arp.db.company_merge import not_merged_away
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub.logos import COLUMNS, SIZE


def draw(name: str) -> Image.Image:
    """The first letter of the name on a disc in a colour of its own."""
    colour = crc32(name.encode())
    image = Image.new("RGB", SIZE, "white")
    pen = ImageDraw.Draw(image)
    pen.ellipse((4, 4, 52, 52), fill=(colour & 127, colour >> 8 & 127, colour >> 16 & 127))
    pen.text((28, 28), name[:1].upper(), fill="white", anchor="mm", font_size=30)
    return image


def main(folder: Path) -> None:
    (folder / "logos").mkdir(parents=True, exist_ok=True)
    i = CompanyIdentifier
    with transaction(require_dsn(get_settings())) as session:
        companies = session.execute(
            select(Company.name, func.min(i.value)).join(i, i.company_id == Company.id)
            .where(i.scheme == str(IdScheme.ISIN), i.valid_to.is_(None), not_merged_away()).group_by(Company.id)).all()
    with (folder / "logos.csv").open("w", encoding="utf-8", newline="") as file:
        lines = csv.writer(file)
        lines.writerow(COLUMNS)
        for name, isin in companies:
            draw(name).save(folder / "logos" / f"{isin.lower()}.webp")
            lines.writerow([f"{isin.lower()}.webp", name, isin, "", "", "false", "drawn by draw_logos.py", "2026-12-30"])
    print(f"{len(companies)} logos in {folder}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/draw_logos.py <folder>")
    main(Path(sys.argv[1]))
