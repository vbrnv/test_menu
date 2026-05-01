import argparse
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import fitz

PRICE_RE = re.compile(r"^\$(?:\d+(?:\.\d{2})?|X)$", re.IGNORECASE)
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
SPACE_RE = re.compile(r"\s+")


MENU_SECTIONS = {
    "LEADING OFF",
    "SLIDER TOWERS",
    "AIN'T NO THING BUT A CHICKEN...",
    "AIN’T NO THING BUT A CHICKEN…",
    "SIGNATURE SAUCES",
    "SIGNATURE RUBS",
    "FLIGHTS",
    "SALADS & SOUP",
    "HANDHELDS",
    "BURGERS",
    "MAIN EVENT",
    "SIDES",
    "OVERTIME",
    "SIGNATURE COCKTAILS",
    "ZERO PROOF",
    "DRAFT BEER",
    "BOTTLES & CANS",
    "WINES",
    "ENERGY",
}

PAGE_TITLES = {"DRINK MENU"}

IGNORED_LINES = {
    "served with choice of side",
    "gluten-free bread available upon request",
    "sub beyond burger +$2, gluten-free bread available upon request",
    "served with sidewinder fries",
    "JUMBO CHICKEN WINGS",
    "BREADED CHICKEN TENDERS",
}

UNPRICED_ITEM_SECTIONS = {"SIGNATURE SAUCES", "SIGNATURE RUBS", "ENERGY"}


@dataclass(frozen=True)
class TextBlock:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = value.replace("\u00a0", " ")
    value = value.replace("\u2011", "-")
    value = value.replace("\u2013", "-")
    value = CONTROL_CHARS_RE.sub(" ", value)
    return SPACE_RE.sub(" ", value).strip()


def normalize_section_name(value: str) -> str:
    value = normalize_text(value).upper()
    value = value.replace("’", "'").replace("…", "...")
    return value


def is_price(value: str) -> bool:
    return bool(PRICE_RE.match(normalize_text(value)))


def is_section(value: str) -> bool:
    return normalize_section_name(value) in {normalize_section_name(s) for s in MENU_SECTIONS}


def canonical_section(value: str) -> str:
    normalized = normalize_section_name(value)
    for section in MENU_SECTIONS:
        if normalize_section_name(section) == normalized:
            return normalized
    return normalized


def extract_blocks(pdf_path: Path) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    with fitz.open(pdf_path) as doc:
        for page_index, page in enumerate(doc, start=1):
            for raw_block in page.get_text("blocks", sort=False):
                x0, y0, x1, y1, text = raw_block[:5]
                if not normalize_text(text):
                    continue
                blocks.append(TextBlock(page_index, x0, y0, x1, y1, text))

    def sort_key(block: TextBlock) -> tuple[int, int, float, float]:
        broad_col = 0 if block.x0 < 396 else 1
        return block.page, broad_col, block.y0, block.x0

    return sorted(blocks, key=sort_key)


INLINE_PRICE_RE = re.compile(r"^(.+?)\s+(\$(?:\d+(?:\.\d{2})?|X))$", re.IGNORECASE)


def block_to_lines(block: TextBlock) -> list[str]:
    lines = [line for line in (normalize_text(line) for line in block.text.splitlines()) if line]
    expanded: list[str] = []
    for line in lines:
        inline_price_match = INLINE_PRICE_RE.match(line)
        if inline_price_match and not is_price(line):
            expanded.extend([inline_price_match.group(1), inline_price_match.group(2)])
        else:
            expanded.append(line)
    return expanded


def add_item(
    items: list[dict[str, str | None]],
    category: str | None,
    name: str,
    price: str | None,
    description: str | None = None,
) -> None:
    cleaned_name = normalize_text(name).upper()
    if not cleaned_name or cleaned_name in PAGE_TITLES:
        return
    if normalize_text(cleaned_name).lower() in IGNORED_LINES:
        return

    cleaned_description = normalize_text(description or "") or None
    items.append(
        {
            "dish_id": f"{len(items) + 1:03d}",
            "category": category or "UNCATEGORIZED",
            "dish_name": cleaned_name,
            "price": normalize_text(price) if price else None,
            "description": cleaned_description,
        }
    )


def parse_lines(
    lines: list[str],
    items: list[dict[str, str | None]],
    state: dict[str, str | None],
) -> None:
    i = 0
    while i < len(lines):
        line = lines[i]
        line_lower = normalize_text(line).lower()

        if line in PAGE_TITLES or line_lower in IGNORED_LINES:
            i += 1
            continue
        if is_section(line):
            state["category"] = canonical_section(line)
            state["category_default_price"] = None
            if i + 1 < len(lines) and is_price(lines[i + 1]):
                state["category_default_price"] = normalize_text(lines[i + 1])
                i += 2
            else:
                i += 1
            continue

        if i + 1 < len(lines) and is_price(lines[i + 1]):
            name = line
            price = lines[i + 1]
            i += 2
            description_lines: list[str] = []

            while i < len(lines):
                next_line = lines[i]
                if is_section(next_line):
                    break
                if i + 1 < len(lines) and is_price(lines[i + 1]):
                    break
                if is_price(next_line):
                    break
                if normalize_text(next_line).lower() not in IGNORED_LINES:
                    description_lines.append(next_line)
                i += 1

            add_item(items, state.get("category"), name, price, " ".join(description_lines))
            continue

        current_category = state.get("category")
        if current_category in UNPRICED_ITEM_SECTIONS:
            add_item(
                items,
                current_category,
                line,
                state.get("category_default_price"),
                None,
            )

        i += 1


def extract_menu_items(pdf_path: Path) -> list[dict[str, str | None]]:
    items: list[dict[str, str | None]] = []
    state: dict[str, str | None] = {"category": None, "category_default_price": None}

    for block in extract_blocks(pdf_path):
        text = normalize_text(block.text)
        if text.startswith("*") or "WHAT A PLAY" in text or "555 East" in text:
            continue
        parse_lines(block_to_lines(block), items, state)

    return items


def write_json(items: Iterable[dict[str, str | None]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(list(items), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract menu items from a PDF into JSON.")
    parser.add_argument("pdf", type=Path, help="Path to the menu PDF")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("output/menu_items.json"),
        help="Output JSON path. Default: output/menu_items.json",
    )
    args = parser.parse_args()

    items = extract_menu_items(args.pdf)
    write_json(items, args.output)
    print(f"Extracted {len(items)} menu items -> {args.output}")


if __name__ == "__main__":
    main()
