# game/card_database.py
import json
from pathlib import Path

RAW_MATERIALS = {"WOOD", "ORE", "CLAY", "STONE"}
MANUFACTURED_GOODS = {"GLASS", "PAPYRUS", "TEXTILE"}

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Load both JSON files once when the program starts
with open(DATA_DIR / "cards.json", "r", encoding="utf-8") as f:
    RAW_CARDS = json.load(f)["age_cards"]

with open(DATA_DIR / "wonders.json", "r", encoding="utf-8") as f:
    WONDERS = json.load(f)


def get_cards_by_age(age: int) -> list[dict]:
    """Returns all card dictionaries for Age 1, 2, or 3."""
    return RAW_CARDS.get(str(age), [])


def get_card_by_name(card_name: str, age: int = None) -> dict | None:
    """Finds a card by its exact name (case-insensitive)."""
    target = card_name.lower()

    if age is not None:
        for card in get_cards_by_age(age):
            if card["name"].lower() == target:
                return card
        return None

    for card_list in RAW_CARDS.values():
        for card in card_list:
            if card["name"].lower() == target:
                return card
    return None


def get_cards_by_color(color: str, age: int) -> list[dict]:
    """Returns all cards of a given color in a given Age."""
    return [
        card for card in get_cards_by_age(age)
        if card["color"].upper() == color.upper()
    ]


def get_guild_names() -> list[str]:
    """Returns the names of all 10 Guild cards."""
    return [card["name"] for card in get_cards_by_color("PURPLE", 3)]


def build_age_deck(age: int, num_players: int, selected_guilds: list[str] = None) -> list[str]:
    """Builds the list of card names for a given Age and player count (3 to 7)."""
    count_index = num_players - 3  # 3 players -> index 0, 4 -> index 1, etc.
    deck = []

    for card in get_cards_by_age(age):
        if card["color"] == "PURPLE":
            continue  # Guilds are added separately below
        copies = card["counts"][count_index]
        deck.extend([card["name"]] * copies)

    if age == 3 and selected_guilds:
        deck.extend(selected_guilds)

    return deck