# game/scoring.py
from game.card_database import WONDERS, get_card_by_name

AGE_WIN_POINTS = {1: 1, 2: 3, 3: 5}

CARD_VP = {
    "Altar": 2, "Baths": 3, "Pawnshop": 3, "Theater": 2,
    "Aqueduct": 5, "Courthouse": 4, "Statue": 4, "Temple": 3,
    "Gardens": 5, "Palace": 8, "Pantheon": 7, "Senate": 6, "Town Hall": 6,
}

CARD_SHIELDS = {
    "Barracks": 1, "Guard Tower": 1, "Stockade": 1,
    "Archery Range": 2, "Stables": 2, "Training Ground": 2, "Walls": 2,
    "Arsenal": 3, "Circus": 3, "Fortifications": 3, "Siege Workshop": 3,
}

CARD_SCIENCE = {
    "Apothecary": "COMPASS", "Dispensary": "COMPASS", "Academy": "COMPASS", "Lodge": "COMPASS",
    "Scriptorium": "TABLET", "Library": "TABLET", "School": "TABLET", "University": "TABLET",
    "Workshop": "GEAR", "Laboratory": "GEAR", "Observatory": "GEAR", "Study": "GEAR",
    "Scientists Guild": "WILDCARD",
}


def count_shields(player_state: dict) -> int:
    """Counts total military shields from Red cards and built Wonder stages."""
    total = 0
    for card_name in player_state["built_cards"]:
        total += CARD_SHIELDS.get(card_name, 0)

    wonder = WONDERS[player_state["wonder_board"]][player_state["wonder_side"]]
    for i in range(player_state["stages_built"]):
        total += wonder["stages"][i].get("reward", {}).get("shields", 0)
    return total


def resolve_age_military(age: int, player_state: dict, left_state: dict, right_state: dict) -> dict:
    """Computes Age-end military victory/defeat tokens against Left and Right neighbors."""
    my_shields = count_shields(player_state)
    left_shields = count_shields(left_state)
    right_shields = count_shields(right_state)
    win_pts = AGE_WIN_POINTS[age]

    delta = 0
    defeats_added = 0

    for opp_shields in (left_shields, right_shields):
        if my_shields > opp_shields:
            delta += win_pts
        elif my_shields < opp_shields:
            delta -= 1
            defeats_added += 1

    return {
        "shields": my_shields,
        "military_vp_delta": delta,
        "defeats_added": defeats_added,
    }


def _count_color(built_cards: list[str], color: str) -> int:
    count = 0
    for name in built_cards:
        card = get_card_by_name(name)
        if card and card["color"] == color:
            count += 1
    return count


def _score_science(symbols: list[str], wildcards: int) -> int:
    """Maximizes science VP = a^2 + b^2 + c^2 + 7 * min(a, b, c) over wildcards."""
    c_base = symbols.count("COMPASS")
    t_base = symbols.count("TABLET")
    g_base = symbols.count("GEAR")

    best = 0
    for add_c in range(wildcards + 1):
        for add_t in range(wildcards - add_c + 1):
            add_g = wildcards - add_c - add_t
            c = c_base + add_c
            t = t_base + add_t
            g = g_base + add_g
            pts = (c * c) + (t * t) + (g * g) + (7 * min(c, t, g))
            if pts > best:
                best = pts
    return best


def compute_final_score_report(
    player_state: dict,
    left_state: dict,
    right_state: dict,
    copied_guild: str = None,
) -> dict:
    """
    Computes all 7 scoring categories in RFC Section 7.11 order and returns
    the exact JSON payload for 0x12 SCORE_REPORT.
    """
    built = player_state["built_cards"]
    wonder = WONDERS[player_state["wonder_board"]][player_state["wonder_side"]]
    stages_built = player_state["stages_built"]

    # 1. Military
    military = player_state.get("military_vp", 0)

    # 2. Treasury (1 VP per 3 coins)
    treasury = player_state.get("coins", 0) // 3

    # 3. Wonder stages
    wonder_vp = 0
    for i in range(stages_built):
        wonder_vp += wonder["stages"][i].get("reward", {}).get("vp", 0)

    # 4. Civilian (Blue cards)
    civilian = sum(CARD_VP.get(name, 0) for name in built)

    # 5. Commercial (Age III Yellow cards)
    commercial = 0
    if "Haven" in built:
        commercial += _count_color(built, "BROWN")
    if "Lighthouse" in built:
        commercial += _count_color(built, "YELLOW")
    if "Chamber of Commerce" in built:
        commercial += 2 * _count_color(built, "GREY")
    if "Arena" in built:
        commercial += stages_built

    # 6. Guilds (Purple cards + Olympia B Stage 3 copied guild)
    guilds = 0
    active_guilds = [name for name in built if get_card_by_name(name)["color"] == "PURPLE"]
    if (
        player_state["wonder_board"] == "Olympia"
        and player_state["wonder_side"] == "B"
        and stages_built >= 3
        and copied_guild
    ):
        active_guilds.append(copied_guild)

    for g in active_guilds:
        if g == "Workers Guild":
            guilds += _count_color(left_state["built_cards"], "BROWN") + _count_color(right_state["built_cards"], "BROWN")
        elif g == "Craftsmens Guild":
            guilds += 2 * (_count_color(left_state["built_cards"], "GREY") + _count_color(right_state["built_cards"], "GREY"))
        elif g == "Traders Guild":
            guilds += _count_color(left_state["built_cards"], "YELLOW") + _count_color(right_state["built_cards"], "YELLOW")
        elif g == "Philosophers Guild":
            guilds += _count_color(left_state["built_cards"], "GREEN") + _count_color(right_state["built_cards"], "GREEN")
        elif g == "Spies Guild":
            guilds += _count_color(left_state["built_cards"], "RED") + _count_color(right_state["built_cards"], "RED")
        elif g == "Magistrates Guild":
            guilds += _count_color(left_state["built_cards"], "BLUE") + _count_color(right_state["built_cards"], "BLUE")
        elif g == "Shipowners Guild":
            guilds += (
                _count_color(built, "BROWN")
                + _count_color(built, "GREY")
                + _count_color(built, "PURPLE")
            )
        elif g == "Strategists Guild":
            guilds += left_state.get("defeat_tokens", 0) + right_state.get("defeat_tokens", 0)
        elif g == "Builders Guild":
            guilds += (
                left_state["stages_built"]
                + stages_built
                + right_state["stages_built"]
            )

    # 7. Science (Green cards + Scientists Guild + Babylon science stages)
    symbols = []
    wildcards = 0
    for name in built:
        sym = CARD_SCIENCE.get(name)
        if sym == "WILDCARD":
            wildcards += 1
        elif sym:
            symbols.append(sym)

    for i in range(stages_built):
        if wonder["stages"][i].get("reward", {}).get("special") == "science_choice":
            wildcards += 1

    science = _score_science(symbols, wildcards)

    total = military + treasury + wonder_vp + civilian + commercial + guilds + science
    return {
        "scores": {
            "military": military,
            "treasury": treasury,
            "wonder": wonder_vp,
            "civilian": civilian,
            "commercial": commercial,
            "guilds": guilds,
            "science": science,
        },
        "total": total,
    }


def determine_game_end_payload(all_reports: dict[int, dict], coins_by_peer: dict[int, int]) -> dict:
    """Builds 0x13 GAME_END sorted by total VP descending (tie-breaker: coins)."""
    standings = []
    for pid, report in all_reports.items():
        standings.append({
            "peer_id": pid,
            "total": report["total"],
            "coins": coins_by_peer.get(pid, 0),
        })

    standings.sort(key=lambda item: (item["total"], item["coins"]), reverse=True)
    return {
        "winner_peer_id": standings[0]["peer_id"],
        "standings": [{"peer_id": s["peer_id"], "total": s["total"]} for s in standings],
    }