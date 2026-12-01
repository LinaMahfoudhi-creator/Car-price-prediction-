import requests
import json
import re
import time
import pandas as pd

from bs4 import BeautifulSoup
from datetime import datetime
from urllib.parse import urljoin


BASE_URL = "https://www.automobile.tn"

# Price rating scale:
# 1 = Prix très élevé ... 5 = Très bon prix. Empty = Aucune évaluation.
PRICE_RATING_SCORES = {
    "far_above_market": 1,  # Prix très élevé
    "above_market": 2,      # Prix élevé
    "fair": 3,              # Prix équitable
    "good": 4,              # Bon prix
    "very_good": 5,         # Très bon prix
    # "unavailable" -> None (Aucune évaluation)
}


def clean_text(value):
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value if value else None


def extract_number(value):
    """Extract a number from text such as '110 000 km' or '163 ch dyn'."""
    if not value:
        return None

    match = re.search(r"[\d\s.,]+", str(value))
    if not match:
        return None

    number = match.group().replace(" ", "").replace(",", ".")
    try:
        return float(number) if "." in number else int(number)
    except ValueError:
        return None


def get_jsonld_car(soup):
    """Retrieve the JSON-LD object describing the car."""
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text())

            if isinstance(data, list):
                objects = data
            else:
                objects = [data]

            for obj in objects:
                if isinstance(obj, dict) and obj.get("@type") == "Car":
                    return obj

        except (json.JSONDecodeError, TypeError):
            continue

    return {}


def extract_summary_fields(main):
    """Extract the main listing information from the summary section."""
    fields = {}

    labels = {
        "Kilométrage": "mileage_km",
        "Mise en circulation": "registration_date",
        "Énergie": "fuel",
        "Boite vitesse": "gearbox",
        "Boîte vitesse": "gearbox",
        "Puissance fiscale": "fiscal_power",
        "Transmission": "transmission",
        "Carrosserie": "body_type",
        "État général": "general_condition",
        "Anciens propriétaires": "previous_owners",
        "Date de l'annonce": "listing_date",
        "Gouvernorat": "governorate",
    }

    for li in main.select("li"):
        text = clean_text(li.get_text(" ", strip=True))

        if not text:
            continue

        for label, field in labels.items():
            if text.startswith(label):
                value = clean_text(text[len(label):])
                if value:
                    fields[field] = value
                break

    return fields


def extract_technical_specs(main):
    """Extract the detailed specifications from the divided-specs section."""
    fields = {}

    labels = {
        "Marque": "brand",
        "Modèle": "model",
        "Génération": "generation",
        "Carrosserie": "body_type",
        "Couleur extérieure": "exterior_color",
        "Couleur intérieure": "interior_color",
        "Sellerie": "upholstery",
        "Nombre de places": "seats",
        "Nombre de portes": "doors",
        "Moteur": "engine",
        "Puissance": "power",
        "Énergie": "fuel",
        "Boite vitesse": "gearbox",
        "Boîte vitesse": "gearbox",
        "Puissance fiscale": "fiscal_power",
        "Transmission": "transmission",
        "Cylindrée": "engine_displacement",
    }

    for li in main.select(".divided-specs li"):
        name = li.select_one(".spec-name")
        value = li.select_one(".spec-value")

        if not name or not value:
            continue

        label = clean_text(name.get_text(" ", strip=True))
        content = clean_text(value.get_text(" ", strip=True))

        if label in labels and content:
            fields[labels[label]] = content

    return fields


def extract_equipment_fields(main):
    """
    Extract all vehicle equipment, organized by category.
    New equipment names are automatically preserved.
    """

    equipment = {
        "securite": [],
        "interieurs": [],
        "exterieurs": [],
        "fonctionnels": []
    }

    category_mapping = {
        "Sécurité": "securite",
        "Intérieurs": "interieurs",
        "Extérieurs": "exterieurs",
        "Fonctionnels": "fonctionnels"
    }

    wrapper = main.select_one(".equipments-wrapper")

    if wrapper is None:
        return equipment

    for box in wrapper.select(".box"):

        title = box.select_one(".box-inner-title")

        if title is None:
            continue

        category_name = clean_text(title.get_text(" ", strip=True))
        category = category_mapping.get(category_name)

        if category is None:
            continue

        for item in box.select(".checked-specs .spec-value"):

            feature = clean_text(item.get_text(" ", strip=True))

            if feature and feature not in equipment[category]:
                equipment[category].append(feature)

    return equipment


def extract_price_rating(main):
    """
    Return (score 1-5 or None, label) for the listing's own price rating.
    The page also contains ratings of similar listings further down,
    so only the first one inside the price box is used.
    """
    box = main.select_one(".price-box") or main
    cote = box.select_one(".cote")

    if cote is None:
        return None, None

    score = PRICE_RATING_SCORES.get(cote.get("data-cote"))

    wrapper = cote.find_parent(class_="cote-wrapper")
    label_el = wrapper.select_one(".cote-appreciation") if wrapper else None
    label = clean_text(label_el.get_text(" ", strip=True)) if label_el else None

    return score, label


def scrape_used_car(url):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }

    response = requests.get(url, headers=headers, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    main = soup.select_one(".occasion-details-v2")

    if main is None:
        print(f"Could not find listing details: {url}")
        return None

    car = get_jsonld_car(soup)

    # Structured data
    brand = (car.get("brand") or {}).get("name")
    model = car.get("model")

    offers = car.get("offers") or {}
    price = offers.get("price")

    mileage = (car.get("mileageFromOdometer") or {}).get("value")

    # HTML summary and technical specifications
    summary = extract_summary_fields(main)
    specs = extract_technical_specs(main)
    equipment = extract_equipment_fields(main)

    # Merge data, prioritizing structured data when available
    data = {
        **summary,
        **specs,
        **equipment,
    }

    # Basic information
    data["vehicle_condition"] = "used"
    data["source_url"] = url
    data["brand"] = data.get("brand") or brand
    data["model"] = data.get("model") or model

    # Price
    if price is not None:
        data["price_tnd"] = extract_number(price)
    else:
        price_element = main.select_one(".price")
        data["price_tnd"] = (
            extract_number(price_element.get_text(" ", strip=True))
            if price_element else None
        )

    # Price rating (1 = Prix très élevé ... 5 = Très bon prix)
    data["price_rating"], data["price_rating_label"] = extract_price_rating(main)

    # Mileage
    if mileage is not None:
        data["mileage_km"] = extract_number(mileage)
    else:
        data["mileage_km"] = extract_number(data.get("mileage_km"))

    # Registration date
    registration_date = car.get("dateVehicleFirstRegistered")

    if registration_date:
        data["registration_date"] = registration_date
        data["registration_year"] = registration_date[:4]
    else:
        date_text = data.get("registration_date")
        match = re.search(r"(19|20)\d{2}", date_text or "")
        data["registration_year"] = match.group(0) if match else None

    # Technical numerical fields
    data["power_hp"] = extract_number(data.get("power"))
    data["engine_displacement_cc"] = extract_number(
        data.get("engine_displacement")
    )
    data["fiscal_power"] = extract_number(data.get("fiscal_power"))
    data["seats"] = extract_number(data.get("seats"))
    data["doors"] = extract_number(data.get("doors"))

    # Fuel fallback
    data["fuel"] = data.get("fuel") or car.get("fuelType")

    # Other JSON-LD fallbacks
    data["body_type"] = data.get("body_type") or car.get("bodyType")
    data["transmission"] = (
        data.get("transmission") or car.get("vehicleTransmission")
    )

    # Listing title
    title = main.select_one("h1.occasion-title")
    data["title"] = clean_text(title.get_text(" ", strip=True)) if title else None

    return data


if __name__ == "__main__":

    URLS_FILE =  "scrapers/liens_voitures.txt"   # one URL per line
    OUTPUT_FILE = "scrapers/used_cars.csv"
    DELAY = 1.0                        # seconds between requests

    with open(URLS_FILE, encoding="utf-8") as f:
        urls = [line.strip() for line in f if line.strip()]

    # Remove duplicates while keeping the original order
    urls = list(dict.fromkeys(urls))
    print(f"{len(urls)} URLs loaded from {URLS_FILE}")

    cars = []

    for index, url in enumerate(urls, start=1):
        try:
            car = scrape_used_car(url)

            if car:
                cars.append(car)
                print(f"[{index}/{len(urls)}] Scraped: {url}")

        except requests.RequestException as error:
            print(f"[{index}/{len(urls)}] Request error for {url}: {error}")

        time.sleep(DELAY)

    if cars:
        df = pd.DataFrame(cars)

        equipment_columns = [
            "securite",
            "interieurs",
            "exterieurs",
            "fonctionnels"
        ]

        for column in equipment_columns:
            df[column] = df[column].apply(
                lambda x: json.dumps(x, ensure_ascii=False)
                if isinstance(x, list) else "[]"
            )

        df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
        print(f"{len(cars)} cars saved to {OUTPUT_FILE}")
    else:
        print("No cars were scraped.")