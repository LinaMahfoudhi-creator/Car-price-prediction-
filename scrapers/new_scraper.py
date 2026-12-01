
import re
import time
import requests
import pandas as pd

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs
from datetime import datetime


BASE_URL = "https://www.automobile.tn"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9"
}

session = requests.Session()
session.headers.update(HEADERS)


# --------------------------------------------------
# 1. UTILITAIRES
# --------------------------------------------------

def get_soup(url):
    """Télécharge une page et retourne son BeautifulSoup."""

    try:
        response = session.get(url, timeout=20)
        response.raise_for_status()

        return BeautifulSoup(response.text, "lxml")

    except requests.RequestException as e:
        print(f"[ERROR] {url}: {e}")
        return None


def clean_text(element):
    if element is None:
        return None

    value = element.get_text(" ", strip=True)
    return value if value else None


def extract_number(value):
    """
    Extrait un nombre d'une chaîne.
    Exemple: '167 900 DT' -> 167900
    """

    if not value:
        return None

    value = value.replace("\xa0", " ").strip()
    match = re.search(r"[\d\s]+(?:[,.]\d+)?", value)

    if not match:
        return None

    number = match.group().replace(" ", "").replace(",", ".")

    try:
        return float(number)
    except ValueError:
        return None


def extract_price(soup):
    """Extrait le prix affiché sur la fiche."""

    selectors = [
        "#detail_content .version-details .buttons > div span",
        "#detail_content .version-details .price",
        ".version-details .buttons span"
    ]

    for selector in selectors:
        element = soup.select_one(selector)

        if element:
            price = extract_number(clean_text(element))

            if price is not None:
                return price

    return None


# --------------------------------------------------
# 2. SCRAPER DU CATALOGUE
# --------------------------------------------------

def scrape_new_catalogue(catalogue_url):
    """
    Récupère toutes les versions d'un modèle.

    Exemple:
    https://www.automobile.tn/fr/neuf/im-motors/im6
    """

    soup = get_soup(catalogue_url)

    if soup is None:
        return []

    title_element = soup.select_one("h3.page-title")
    model_title = clean_text(title_element)

    brand_element = soup.select_one(".brand-badge img")
    brand = (
        brand_element.get("alt")
        if brand_element else None
    )

    # Les liens de version sont dans le tableau du catalogue.
    rows = soup.select(
        "#detail_content table.versions tbody tr"
    )

    versions = []

    for row in rows:

        version_link = row.select_one("td.version a")

        if not version_link:
            continue

        version_name = clean_text(version_link)

        version_url = urljoin(
            BASE_URL,
            version_link.get("href", "")
        )

        specs_link = row.select_one("td.specs a")
        quote_link = row.select_one("td.quote a")
        price_element = row.select_one("td.price")

        specs_url = (
            urljoin(BASE_URL, specs_link["href"])
            if specs_link and specs_link.get("href")
            else None
        )

        quote_url = (
            urljoin(BASE_URL, quote_link["href"])
            if quote_link and quote_link.get("href")
            else None
        )

        comparer_link = row.select_one("td.comparer a")

        version_id = None

        if comparer_link:
            query = parse_qs(
                urlparse(comparer_link.get("href", "")).query
            )
            version_id = query.get("version", [None])[0]

        versions.append({
            "vehicle_condition": "new",
            "brand": brand,
            "model": model_title,
            "version": version_name,
            "catalogue_url": catalogue_url,
            "version_url": version_url,
            "specs_url": specs_url,
            "quote_url": quote_url,
            "version_id": version_id,
            "catalogue_price_tnd": extract_number(
                clean_text(price_element)
            ),
        })

    print(
        f"[CATALOGUE] {model_title}: "
        f"{len(versions)} versions trouvées"
    )

    return versions


# --------------------------------------------------
# 3. EXTRACTION DE TOUTES LES CARACTÉRISTIQUES
# --------------------------------------------------

def extract_technical_specs(soup):
    """
    Extrait toutes les caractéristiques techniques
    des tableaux de la fiche individuelle.

    Retourne une liste de dictionnaires au format long.
    """

    records = []

    container = soup.select_one(
        ".technical-details#specs"
    )

    if not container:
        return records

    for table in container.select("table"):

        # La catégorie est généralement dans le thead.
        category_element = table.select_one("thead")

        category = clean_text(category_element)

        if not category:
            category = "Non classé"

        for row in table.select("tbody tr"):

            name_element = row.select_one("th")
            value_element = row.select_one("td")

            if not name_element or not value_element:
                continue

            attribute = clean_text(name_element)
            raw_value = clean_text(value_element)

            if not attribute:
                continue

            records.append({
                "category": category,
                "attribute": attribute,
                "raw_value": raw_value
            })

    return records


# --------------------------------------------------
# 4. SCRAPER D'UNE VERSION INDIVIDUELLE
# --------------------------------------------------

def scrape_new_version(version_info):
    """
    Visite la page individuelle d'une version
    et récupère ses informations et caractéristiques.
    """

    url = version_info.get("specs_url") or version_info.get(
        "version_url"
    )

    soup = get_soup(url)

    if soup is None:
        return None, []

    # Informations générales
    title_element = soup.select_one("h3.page-title")

    page_title = clean_text(title_element)

    brand_element = soup.select_one(".brand-badge img")

    brand = (
        brand_element.get("alt")
        if brand_element else version_info.get("brand")
    )

    # Prix
    price = extract_price(soup)

    if price is None:
        price = version_info.get("catalogue_price_tnd")

    # Toutes les caractéristiques
    specs = extract_technical_specs(soup)

    # Informations principales de la version
    car = {
        **version_info,
        "brand": brand,
        "page_title": page_title,
        "price_tnd": price,
        "scraping_date": datetime.now().isoformat(
            timespec="seconds"
        ),
        "specs_count": len(specs)
    }

    # Enregistrement des caractéristiques au format long
    long_records = []

    for spec in specs:

        long_records.append({
            "version_id": version_info.get("version_id"),
            "brand": brand,
            "model": version_info.get("model"),
            "version": version_info.get("version"),
            "source_url": url,
            **spec
        })

    # Créer également des colonnes dynamiques
    # pour le dataset au format large.
    for spec in specs:

        category = spec["category"]
        attribute = spec["attribute"]
        value = spec["raw_value"]

        # Préserver la catégorie pour éviter
        # les collisions entre caractéristiques.
        column = f"{category}_{attribute}"

        column = re.sub(
            r"\W+",
            "_",
            column.lower()
        ).strip("_")

        # Ne pas écraser une valeur déjà trouvée.
        if column not in car:
            car[column] = value

    print(
        f"[VERSION] {version_info.get('version')}: "
        f"{len(specs)} caractéristiques"
    )

    return car, long_records


# --------------------------------------------------
# 5. SCRAPER PRINCIPAL
# --------------------------------------------------

def scrape_new_cars(catalogue_urls, delay=1.5):

    all_cars = []
    all_specs = []

    for catalogue_url in catalogue_urls:

        versions = scrape_new_catalogue(catalogue_url)

        for version in versions:

            time.sleep(delay)

            car, specs = scrape_new_version(version)

            if car is not None:
                all_cars.append(car)

            all_specs.extend(specs)

    # Dataset large: une ligne par version
    cars_df = pd.DataFrame(all_cars)

    # Dataset long: une ligne par caractéristique
    specs_df = pd.DataFrame(all_specs)

    cars_df.to_csv(
        "raw_new_cars.csv",
        index=False,
        encoding="utf-8-sig"
    )

    specs_df.to_csv(
        "raw_new_specs.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nScraping terminé.")
    print("Voitures / versions :", len(cars_df))
    print("Caractéristiques :", len(specs_df))

    return cars_df, specs_df


# --------------------------------------------------
# 6. EXÉCUTION
# --------------------------------------------------

catalogue_urls = [
    "https://www.automobile.tn/fr/neuf/im-motors/im6",

    # Ajouter ici les autres catalogues.
    # "https://www.automobile.tn/fr/neuf/toyota/corolla",
]

new_cars_df, new_specs_df = scrape_new_cars(
    catalogue_urls
)

print(new_cars_df.head())
print(new_specs_df.head())
