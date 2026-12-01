from game.card_database import (
    RAW_MATERIALS,
    MANUFACTURED_GOODS,
    WONDERS,
    get_card_by_name,
)

def get_player_production_slots(
    built_cards: list[str],
    wonder_board: str,
    wonder_side: str,
    stages_built: int,
    for_neighbor_trade: bool = False,
) -> list[set[str]]:
    """
    Returns a list of production slots. Each slot is a set of resources it can produce.
    Example: [{"CLAY"}, {"ORE", "CLAY"}] means 1 Clay + 1 choice of Ore or Clay.
    """
    DEFAULT_WONDER_STARTS = {
        "Alexandria": "GLASS",
        "Babylon": "CLAY",
        "Ephesos": "PAPYRUS",
        "Gizah": "STONE",
        "Halikarnassus": "TEXTILE",
        "Olympia": "WOOD",
        "Rhodos": "ORE",
    }

    wonder = WONDERS[wonder_board][wonder_side]
    start_res = wonder.get("starting_resource") or wonder.get("start_resource") or DEFAULT_WONDER_STARTS[wonder_board]
    slots = [{start_res}]

    # 1. Check built cards
    for card_name in built_cards:
        card = get_card_by_name(card_name)
        if not card:
            continue
        # Yellow cards (Caravansery, Forum) cannot be sold to neighbors
        if for_neighbor_trade and card["color"] == "YELLOW":
            continue

        prod = card.get("production")
        if not prod:
            continue

        if "fixed" in prod:
            for res, qty in prod["fixed"].items():
                for _ in range(qty):
                    slots.append({res})
        elif "choices" in prod:
            choice_set = {item[0] for item in prod["choices"]}
            slots.append(choice_set)

    # 2. Check Wonder stage production (Alexandria stages cannot be sold to neighbors)
    if not for_neighbor_trade:
        for i in range(stages_built):
            reward = wonder["stages"][i].get("reward", {})
            special = reward.get("special")
            if special == "flexible_raw_production":
                slots.append(set(RAW_MATERIALS))
            elif special == "flexible_manufactured_production":
                slots.append(set(MANUFACTURED_GOODS))

    return slots

def _can_fill_needed(needed_list: list[str], slots: list[set[str]], idx: int = 0) -> bool:
    """Simple recursive check to see if available slots can cover every needed resource."""
    if idx == len(needed_list):
        return True

    target = needed_list[idx]
    for i in range(len(slots)):
        if target in slots[i]:
            remaining = slots[:i] + slots[i + 1 :]
            if _can_fill_needed(needed_list, remaining, idx + 1):
                return True
    return False


def get_trade_price_per_unit(
    buyer_built_cards: list[str],
    buyer_wonder_board: str,
    buyer_wonder_side: str,
    buyer_stages_built: int,
    resource: str,
    direction: str, 
) -> int:
    """Returns 1 if the buyer has a matching discount card/wonder, otherwise 2."""
    is_raw = resource in RAW_MATERIALS
    is_mfg = resource in MANUFACTURED_GOODS

    if is_raw and direction == "LEFT" and "West Trading Post" in buyer_built_cards:
        return 1
    if is_raw and direction == "RIGHT" and "East Trading Post" in buyer_built_cards:
        return 1
    if is_mfg and "Marketplace" in buyer_built_cards:
        return 1
    if (
        is_raw
        and buyer_wonder_board == "Olympia"
        and buyer_wonder_side == "B"
        and buyer_stages_built >= 1
    ):
        return 1

    return 2


def can_afford_build(
    player_state: dict,
    left_state: dict,
    right_state: dict,
    card_name: str = None,
    stage_index: int = None,
    free_via_olympia: bool = False,
) -> tuple[bool, int, list[dict]]:
    """
    Checks if a player can build a card or Wonder stage BEFORE CARD_COMMIT.
    Returns: (can_afford, total_coins_needed, cheapest_trade_plan)
    """
    # 1. Determine resource & coin cost
    if card_name is not None:
        card = get_card_by_name(card_name)
        if card_name in player_state["built_cards"]:
            return False, 0, []  # Cannot build duplicate structure

        # Free build via chain_from or Olympia A Stage 2
        for prereq in card.get("chain_from", []):
            if prereq in player_state["built_cards"]:
                return True, 0, []
        if free_via_olympia:
            return True, 0, []

        coin_cost = card["cost"].get("coins", 0)
        res_cost = card["cost"].get("resources", {})
    else:
        wonder = WONDERS[player_state["wonder_board"]][player_state["wonder_side"]]
        coin_cost = 0
        res_cost = wonder["stages"][stage_index]["cost"]

    if player_state["coins"] < coin_cost:
        return False, 0, []

    # Expand {"STONE": 2, "WOOD": 1} into ["STONE", "STONE", "WOOD"]
    needed = []
    for res, qty in res_cost.items():
        for _ in range(qty):
            needed.append(res)

    own_slots = get_player_production_slots(
        player_state["built_cards"],
        player_state["wonder_board"],
        player_state["wonder_side"],
        player_state["stages_built"],
        for_neighbor_trade=False,
    )

    # Check: can we build using only our own resources?
    if _can_fill_needed(needed, own_slots):
        return True, coin_cost, []

    # Build list of tradable slots from Left and Right neighbors with unit price
    left_slots = get_player_production_slots(
        left_state["built_cards"],
        left_state["wonder_board"],
        left_state["wonder_side"],
        left_state["stages_built"],
        for_neighbor_trade=True,
    )
    right_slots = get_player_production_slots(
        right_state["built_cards"],
        right_state["wonder_board"],
        right_state["wonder_side"],
        right_state["stages_built"],
        for_neighbor_trade=True,
    )

    tradable = []
    for slot in left_slots:
        tradable.append(("LEFT", left_state["seat"], slot))
    for slot in right_slots:
        tradable.append(("RIGHT", right_state["seat"], slot))

    best_cost = None
    best_plan = []

    def search(idx: int, rem_own: list, rem_trade: list, spent: int, plan: list):
        nonlocal best_cost, best_plan
        if best_cost is not None and spent >= best_cost:
            return
        if idx == len(needed):
            best_cost = spent
            best_plan = list(plan)
            return

        res = needed[idx]

        # Option A: Use one of our own production slots (0 coins)
        for i in range(len(rem_own)):
            if res in rem_own[i]:
                search(idx + 1, rem_own[:i] + rem_own[i + 1 :], rem_trade, spent, plan)

        # Option B: Buy from Left or Right neighbor
        for i in range(len(rem_trade)):
            direction, seat, slot = rem_trade[i]
            if res in slot:
                unit_price = get_trade_price_per_unit(
                    player_state["built_cards"],
                    player_state["wonder_board"],
                    player_state["wonder_side"],
                    player_state["stages_built"],
                    res,
                    direction,
                )
                if spent + unit_price <= player_state["coins"]:
                    plan.append({"from_seat": seat, "resource": res, "coins": unit_price})
                    search(
                        idx + 1,
                        rem_own,
                        rem_trade[:i] + rem_trade[i + 1 :],
                        spent + unit_price,
                        plan,
                    )
                    plan.pop()

    search(0, own_slots, tradable, coin_cost, [])

    if best_cost is None:
        return False, 0, []

    # Group single-unit purchases into {"from_seat", "resource", "qty", "coins"}
    grouped = {}
    for item in best_plan:
        key = (item["from_seat"], item["resource"])
        if key not in grouped:
            grouped[key] = {"from_seat": item["from_seat"], "resource": item["resource"], "qty": 0, "coins": 0}
        grouped[key]["qty"] += 1
        grouped[key]["coins"] += item["coins"]

    return True, best_cost, list(grouped.values())


# Wire Payload Builders (from Section 8.3)

def make_resource_query(resource: str, qty: int) -> dict:
    return {"resource": resource, "qty": qty}

def make_resource_offer(
    seller_state: dict,
    buyer_state: dict,
    buyer_direction_from_seller: str,
    resource: str,
) -> dict:
    """Builds 0x0F RESOURCE_OFFER when a neighbor queries us."""
    slots = get_player_production_slots(
        seller_state["built_cards"],
        seller_state["wonder_board"],
        seller_state["wonder_side"],
        seller_state["stages_built"],
        for_neighbor_trade=True,
    )
    qty_available = sum(1 for s in slots if resource in s)

    # Direction from buyer's perspective is opposite of seller's perspective
    buyer_dir = "RIGHT" if buyer_direction_from_seller == "LEFT" else "LEFT"
    price = get_trade_price_per_unit(
        buyer_state["built_cards"],
        buyer_state["wonder_board"],
        buyer_state["wonder_side"],
        buyer_state["stages_built"],
        resource,
        buyer_dir,
    )
    return {
        "resource": resource,
        "qty_available": qty_available,
        "price_per_unit": price,
    }

def make_resource_buy(resource: str, qty: int, price_per_unit: int) -> dict:
    return {"resource": resource, "qty": qty, "coins": qty * price_per_unit}