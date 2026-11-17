# Prédiction des prix des voitures en Tunisie

Prototype initial de collecte des annonces neuves et d'occasion publiées
sur [automobile.tn](https://www.automobile.tn).

## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Lancer le prototype

```bash
python scraper.py
```

Le résultat est enregistré dans `data/prototype_annonces.csv`. Le CSV est
volontairement limité aux variables utiles pour la modélisation afin de
rester lisible.

Le prototype utilise deux annonces de référence :

- une Mercedes-Benz CLA d'occasion ;
- une Audi Q3 neuve.

Les sélecteurs et les règles d'extraction seront affinés après inspection
des fichiers HTML réellement récupérés.
Scraping et prédiction des prix des voitures neuves et d'occasion en Tunisie
