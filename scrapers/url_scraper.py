#!/usr/bin/env python3
"""
Récupère tous les liens des annonces de voitures d'occasion sur automobile.tn
et les enregistre dans liens_voitures.txt et liens_voitures.csv.

Installation :  pip install requests beautifulsoup4
Utilisation  :  python scrape_automobile_tn.py
"""
import csv
import re
import time

import requests
from bs4 import BeautifulSoup

BASE = "https://www.automobile.tn"
LIST_URL = BASE + "/fr/occasion/{page}"
DELAY = 1.0          # secondes entre deux pages (soyez poli avec le serveur)
MAX_PAGES = 500      # sécurité

# Lien d'une annonce : /fr/occasion/<marque>/<modele>/<id>
AD_RE = re.compile(r"^/fr/occasion/([^/]+)/([^/]+)/(\d+)/?$")

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9",
})


def get_page_links(page: int) -> dict:
    """Retourne {id: url} pour les annonces d'une page."""
    for attempt in range(3):
        try:
            r = session.get(LIST_URL.format(page=page), timeout=20)
            if r.status_code == 404:
                return {}
            r.raise_for_status()
            break
        except requests.RequestException as e:
            print(f"  erreur page {page} (essai {attempt + 1}/3) : {e}")
            time.sleep(3)
    else:
        return {}

    soup = BeautifulSoup(r.text, "html.parser")
    found = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?")[0].split("#")[0]
        if href.startswith(BASE):
            href = href[len(BASE):]
        m = AD_RE.match(href)
        if m:
            found[m.group(3)] = BASE + href.rstrip("/")
    return found


def main():
    all_links = {}
    for page in range(1, MAX_PAGES + 1):
        links = get_page_links(page)
        new = {i: u for i, u in links.items() if i not in all_links}
        print(f"Page {page}: {len(links)} annonces, {len(new)} nouvelles "
              f"(total {len(all_links) + len(new)})")
        if not new:          # plus rien de nouveau => dernière page
            break
        all_links.update(new)
        time.sleep(DELAY)

    urls = sorted(all_links.values(), key=lambda u: int(u.rsplit("/", 1)[1]), reverse=True)

    with open("liens_voitures.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(urls))

    with open("liens_voitures.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "marque", "modele", "url"])
        for u in urls:
            m = AD_RE.match(u[len(BASE):])
            w.writerow([m.group(3), m.group(1), m.group(2), u])

    print(f"\n{len(urls)} liens enregistrés dans liens_voitures.txt et liens_voitures.csv")


if __name__ == "__main__":
    main()