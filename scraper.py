import csv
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


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def normalize_key(value: str) -> str:
    value = unicode_normalize("NFKD", value)
    value = "".join(char for char in value if not combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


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
    return fields


def get_field(fields: Dict[str, str], *names: str) -> Optional[str]:
    normalized_fields = {normalize_key(key): value for key, value in fields.items()}
    for name in names:
        value = normalized_fields.get(normalize_key(name))
        if value:
            return value
    return None


TEXT_FIELD_LABELS = (
    "Mise en circulation",
    "Puissance fiscale",
    "Kilométrage",
    "Transmission",
    "Carrosserie",
    "État général",
    "Anciens propriétaires",
    "Date de l'annonce",
    "Gouvernorat",
    "Véhicule",
    "Énergie",
    "Energie",
    "Boite vitesse",
    "Boîte vitesse",
)


def extract_text_fields(text: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    labels = sorted(set(TEXT_FIELD_LABELS), key=len, reverse=True)
    stop_labels = "|".join(re.escape(label) for label in labels)
    for label in labels:
        match = re.search(
            rf"{re.escape(label)}\s*:?\s*(.*?)"
            rf"(?=\s+(?:{stop_labels})\b|$)",
            text,
            flags=re.IGNORECASE,
        )
        if match:
            value = normalize_text(match.group(1)).strip(" :-")
            if value:
                fields[label] = value
    return fields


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


def scrape_listing(condition: str, url: str) -> Dict[str, object]:
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    page_text = normalize_text(soup.get_text(" ", strip=True))
    fields = extract_table_fields(soup)
    if not fields:
        fields = extract_text_fields(page_text)

    title = first_text(
        soup,
        ["meta[property='og:title']", "meta[name='twitter:title']", "title"],
    )
    if not title:
        title = first_text(soup, ["h1"])

    price = extract_price(title or "")
    if not price:
        price = extract_price(page_text)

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
