# bleach_cards

Download Bleach episode title cards from the `Card` column on the Fandom
episodes page.

## Install

```bash
python3 -m pip install -r requirements.txt
```

## Run

```bash
python3 download_bleach_cards.py
```

Images are saved in `bleach_cards/` as `ep_001.png`, `ep_002.png`, etc. The
script uses Fandom's MediaWiki API because the normal wiki page can return a
Cloudflare challenge to direct scrapers.

Useful options:

```bash
python3 download_bleach_cards.py -o my_cards
python3 download_bleach_cards.py --limit 10
python3 download_bleach_cards.py --overwrite
```
