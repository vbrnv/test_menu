# Menu Block Extraction and Structuring

Small Python 3.12+ prototype for extracting restaurant menu items from a two-column PDF into JSON.

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python extractor.py "input/espn.pdf" -o output/menu_items.json
```

The script prints the number of extracted items and writes normalized JSON.

## Output schema

Each extracted item uses this shape:

```json
{
  "dish_id": "001",
  "category": "BURGERS",
  "dish_name": "ALL AMERICAN BURGER",
  "price": "$17",
  "description": "7 oz. steakburger, choice of cheese, lettuce, tomato, onion, pickles, brioche bun"
}
```

`price` is:

- a string such as `"$17"` for normal prices;
- `"$X"` when the source PDF uses a placeholder;
- `null` when the menu section lists items without individual prices.

## Exractor AI:
Use LLama for pdf parser, and chatgpt api (with structured outputs) for information extraction


## Assumptions and known gaps

- The prototype is tuned for designed, two-column restaurant menus with uppercase section headers.
- A curated section list is used to avoid mistaking uppercase dish names for headers.
- Category-level placeholder prices, such as `ENERGY $X`, are propagated to unpriced items in that category.
- The script handles multi-line descriptions when they are in the same text block as the item.
- It does not use OCR. If a future PDF is scanned/image-only, OCR or visual parsing would be needed.
