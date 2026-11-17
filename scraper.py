import csv
import json
import re
from pathlib import Path
from typing import Dict, Iterable, Optional
from unicodedata import combining, normalize as unicode_normalize
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


URLS = [
    (
        "used",
        "https://www.automobile.tn/fr/occasion/mercedes-benz/cla/131852",
    ),
    (
        "new",
        "https://www.automobile.tn/fr/neuf/audi/q3/tfsi-s-tronic-advanced-line",
    ),
]

OUTPUT_FILE = Path("data/prototype_annonces.csv")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; TunisiaCarPriceResearch/1.0; "
        "+https://github.com/LinaMahfoudhi-creator/"
        "prediction-prix-voitures-tunisie)"
    )
}
EXCLUDED_SELECTORS = (
    "#comments",
    ".comments",
    "[id*='comment']",
    "[class*='comment']",
    "#description",
    ".description",
    "[id*='description']",
    "[class*='description']",
)


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def normalize_key(value: str) -> str:
    value = unicode_normalize("NFKD", value)
    value = "".join(char for char in value if not combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def remove_excluded_content(soup: BeautifulSoup) -> None:
    for element in soup.select(", ".join(EXCLUDED_SELECTORS)):
        element.decompose()


def first_text(soup: BeautifulSoup, selectors: Iterable[str]) -> Optional[str]:
    for selector in selectors:
        element = soup.select_one(selector)
        if element:
            if element.name == "meta":
                text = normalize_text(element.get("content", ""))
            else:
                text = normalize_text(element.get_text(" ", strip=True))
            if text:
                return text
    return None


def extract_price(text: str) -> Optional[float]:
    explicit_price = re.search(
        r"(?:prix(?:\s+(?:demand[ée]|de l'annonce))?)\s*:?\s*"
        r"(\d[\d\s.]*)\s*DT",
        text,
        flags=re.IGNORECASE,
    )
    if explicit_price:
        return int(re.sub(r"[^\d]", "", explicit_price.group(1)))

    match = re.search(
        r"(?:a partir de|prix(?:\s+de)?|co[uû]te?)\s*"
        r"(\d[\d\s.]*)\s*DT",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        match = re.search(r"(\d[\d\s.]*)\s*DT", text, flags=re.IGNORECASE)
    if not match:
        return None
    return int(re.sub(r"[^\d]", "", match.group(1)))


def extract_table_fields(soup: BeautifulSoup) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for row in soup.select("tr"):
        cells = row.select("th, td")
        if len(cells) >= 2:
            key = normalize_text(cells[0].get_text(" ", strip=True))
            value = normalize_text(cells[1].get_text(" ", strip=True))
            if key and value:
                fields[key] = value
    for definition in soup.select("dl"):
        terms = definition.select("dt")
        values = definition.select("dd")
        for term, value in zip(terms, values):
            key = normalize_text(term.get_text(" ", strip=True))
            field_value = normalize_text(value.get_text(" ", strip=True))
            if key and field_value:
                fields[key] = field_value
    return fields


DOM_FIELD_LABELS = (
    "Kilométrage",
    "Mise en circulation",
    "Énergie",
    "Energie",
    "Boite vitesse",
    "Boîte vitesse",
    "Puissance fiscale",
    "Transmission",
    "Carrosserie",
    "Cylindrée",
    "Garantie",
)


def extract_dom_labeled_fields(soup: BeautifulSoup) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    normalized_labels: Dict[str, str] = {}
    for label in DOM_FIELD_LABELS:
        normalized_labels.setdefault(normalize_key(label), label)
    for text_node in soup.find_all(string=True):
        label = normalize_key(str(text_node))
        if label not in normalized_labels:
            continue

        element = text_node.parent
        candidates = [
            child.get_text(" ", strip=True)
            for child in element.find_all(recursive=False)
            if normalize_key(child.get_text(" ", strip=True)) != label
        ]
        if not candidates:
            candidates = [
                sibling.get_text(" ", strip=True)
                if hasattr(sibling, "get_text")
                else normalize_text(str(sibling))
                for sibling in element.next_siblings
                if normalize_text(
                    sibling.get_text(" ", strip=True)
                    if hasattr(sibling, "get_text")
                    else str(sibling)
                )
            ]
        if not candidates:
            container_text = normalize_text(element.get_text(" ", strip=True))
            value = re.sub(
                rf"^{re.escape(str(text_node).strip())}\s*:?\s*",
                "",
                container_text,
                flags=re.IGNORECASE,
            ).strip()
            if value:
                candidates = [value]
        if candidates:
            fields[normalized_labels[label]] = normalize_text(candidates[0])
    return fields


def get_field(fields: Dict[str, str], *names: str) -> Optional[str]:
    normalized_fields = {normalize_key(key): value for key, value in fields.items()}
    for name in names:
        value = normalized_fields.get(normalize_key(name))
        if value:
            return value
    return None


def extract_vehicle_identity(url: str) -> tuple[Optional[str], Optional[str]]:
    parts = [part for part in urlparse(url).path.split("/") if part]
    try:
        category_index = next(
            index for index, part in enumerate(parts) if part in {"neuf", "occasion"}
        )
        brand_slug = parts[category_index + 1]
        brand = (
            "Mercedes-Benz"
            if brand_slug == "mercedes-benz"
            else brand_slug.replace("-", " ").title()
        )
        model = parts[category_index + 2].replace("-", " ").upper()
        return brand, model
    except (StopIteration, IndexError):
        return None, None


def extract_structured_price(soup: BeautifulSoup) -> Optional[float]:
    element = soup.select_one("[itemprop='price'], meta[property='product:price:amount']")
    if element:
        value = element.get("content") or element.get_text(strip=True)
        if value:
            return float(value.replace(",", "."))

    for script in soup.select("script[type='application/ld+json']"):
        try:
            data = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            offers = candidate.get("offers")
            if isinstance(offers, dict) and offers.get("price") is not None:
                return float(str(offers["price"]).replace(",", "."))
    return None


def scrape_listing(condition: str, url: str) -> Dict[str, object]:
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    remove_excluded_content(soup)
    fields = extract_table_fields(soup)
    fields.update(extract_dom_labeled_fields(soup))

    title = first_text(
        soup,
        ["meta[property='og:title']", "meta[name='twitter:title']", "title"],
    )
    if not title:
        title = first_text(soup, ["h1"])

    price = extract_structured_price(soup)
    if not price:
        price = extract_price(title or "")

    brand, model = extract_vehicle_identity(url)
    return {
        "source_url": url,
        "vehicle_condition": condition,
        "brand": brand,
        "model": model,
        "title": title,
        "price_tnd": price,
        "mileage_km": get_field(fields, "Kilométrage"),
        "registration_date": get_field(fields, "Mise en circulation"),
        "fuel": get_field(fields, "Énergie", "Energie"),
        "gearbox": get_field(fields, "Boîte", "Boite vitesse"),
        "fiscal_power": get_field(fields, "Puissance fiscale"),
        "power": get_field(fields, "Puissance", "Puissance (ch.din)"),
        "transmission": get_field(fields, "Transmission"),
        "body": get_field(fields, "Carrosserie"),
        "engine_displacement": get_field(fields, "Cylindrée"),
        "warranty": get_field(fields, "Garantie"),
    }


def main() -> None:
    records = []
    for condition, url in URLS:
        try:
            records.append(scrape_listing(condition, url))
            print(f"OK: {url}")
        except requests.RequestException as error:
            print(f"ERREUR réseau pour {url}: {error}")
        except Exception as error:
            print(f"ERREUR extraction pour {url}: {error}")

    if not records:
        raise RuntimeError("Aucune annonce n'a pu être collectée.")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    print(f"{len(records)} annonce(s) enregistrée(s) dans {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
