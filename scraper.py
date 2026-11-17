import csv
import re
from pathlib import Path
from typing import Dict, Iterable, Optional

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
    match = re.search(r"(\d[\d\s.]*)\s*DT", text, flags=re.IGNORECASE)
    if not match:
        return None
    return float(re.sub(r"[^\d]", "", match.group(1)))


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


def scrape_listing(condition: str, url: str) -> Dict[str, object]:
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    page_text = normalize_text(soup.get_text(" ", strip=True))
    fields = extract_table_fields(soup)

    title = first_text(soup, ["h1", "meta[property='og:title']"])
    if not title:
        title = soup.title.get_text(strip=True) if soup.title else None

    if title and title.startswith("Content for "):
        title = None

    price = extract_price(page_text)
    if not price:
        price = extract_price(title or "")

    return {
        "source_url": url,
        "vehicle_condition": condition,
        "brand": first_text(soup, [".brand", "[class*='brand']"]),
        "model": first_text(soup, [".model", "[class*='model']"]),
        "title": title,
        "price_tnd": price,
        "mileage_km": fields.get("Kilométrage"),
        "registration_date": fields.get("Mise en circulation"),
        "fuel": fields.get("Énergie"),
        "gearbox": fields.get("Boite vitesse"),
        "fiscal_power": fields.get("Puissance fiscale"),
        "power": fields.get("Puissance"),
        "transmission": fields.get("Transmission"),
        "body": fields.get("Carrosserie"),
        "engine_displacement": fields.get("Cylindrée"),
        "warranty": fields.get("Garantie"),
        "raw_fields": " | ".join(f"{key}={value}" for key, value in fields.items()),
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
