import argparse
import json
import os
import sys
from pathlib import Path
from typing import Iterable

from llama_parse import LlamaParse
from openai import OpenAI
from pydantic import BaseModel, Field


class MenuItem(BaseModel):
    category: str = Field(
        description="Section header in UPPERCASE (e.g. 'BURGERS', 'LEADING OFF')."
    )
    dish_name: str = Field(description="Dish name in UPPERCASE.")
    price: str | None = Field(
        description=(
            "Price as a string like '$17' or '$8.50'. Use '$X' if the source uses a "
            "placeholder. Use null when the section lists items without prices."
        )
    )
    description: str | None = Field(
        description="Dish description with multi-line text merged into one line; null if none."
    )


class MenuItems(BaseModel):
    items: list[MenuItem]


SYSTEM_PROMPT = """\
You extract menu items from a restaurant menu that has been converted from PDF to Markdown text.
Pages are typically laid out in two columns under uppercase section headers
(e.g. LEADING OFF, SLIDER TOWERS, BURGERS, SIGNATURE SAUCES, ENERGY).

Rules:
- `category` = the active section header in UPPERCASE.
- `dish_name` = the dish name in UPPERCASE.
- `price`:
    * Use the price string exactly as printed, prefixed with '$' (e.g. "$17", "$8.50").
    * If the source uses a placeholder like "$X", keep "$X".
    * If a section declares one shared price (e.g. "ENERGY $X"), apply it to each item
      in that section that has no individual price.
    * Use null only when neither the item nor its section provides a price.
- `description`:
    * Merge multi-line descriptions into one line, normalizing whitespace.
    * Use null when there is no description text.
- Preserve the order in which items appear.
- Skip page titles ("DRINK MENU"), addresses, footers, disclaimers, allergen notes,
  and any decorative or navigational text.
"""


def parse_pdf_with_llama(pdf_path: Path) -> str:
    api_key = os.environ.get("LLAMA_CLOUD_API_KEY")
    if not api_key:
        sys.exit("LLAMA_CLOUD_API_KEY is not set.")
    parser = LlamaParse(api_key=api_key, result_type="markdown")
    documents = parser.load_data(str(pdf_path))
    return "\n\n".join(doc.text for doc in documents)


def extract_items_with_openai(menu_text: str, model: str) -> list[MenuItem]:
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set.")
    client = OpenAI()
    completion = client.beta.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": menu_text},
        ],
        response_format=MenuItems,
    )
    parsed = completion.choices[0].message.parsed
    if parsed is None:
        refusal = completion.choices[0].message.refusal
        sys.exit(f"OpenAI refused to parse: {refusal}")
    return parsed.items


def to_records(items: list[MenuItem]) -> list[dict[str, str | None]]:
    return [
        {
            "dish_id": f"{i:03d}",
            "category": item.category,
            "dish_name": item.dish_name,
            "price": item.price,
            "description": item.description,
        }
        for i, item in enumerate(items, start=1)
    ]


def write_json(items: Iterable[dict[str, str | None]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(list(items), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract menu items from a PDF using LlamaParse + OpenAI structured output."
    )
    parser.add_argument("pdf", type=Path, help="Path to the menu PDF.")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("output/menu_items_ai.json"),
        help="Output JSON path. Default: output/menu_items_ai.json",
    )
    parser.add_argument(
        "--model",
        default="gpt-4o-mini",
        help="OpenAI model with structured-output support. Default: gpt-4o-mini",
    )
    parser.add_argument(
        "--save-text",
        type=Path,
        default=None,
        help="Optional path to also save the LlamaParse markdown output for debugging.",
    )
    args = parser.parse_args()

    text = parse_pdf_with_llama(args.pdf)
    if args.save_text:
        args.save_text.parent.mkdir(parents=True, exist_ok=True)
        args.save_text.write_text(text, encoding="utf-8")

    items = extract_items_with_openai(text, model=args.model)
    records = to_records(items)
    write_json(records, args.output)
    print(f"Extracted {len(records)} menu items -> {args.output}")


if __name__ == "__main__":
    main()
