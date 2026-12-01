import hashlib
import random
import secrets
from game.card_database import WONDERS, get_guild_names, build_age_deck

class SeedManager:
    def __init__(self, local_peer_id: int = 1, both_sides: bool = True):
        self.local_peer_id = local_peer_id
        self.both_sides = both_sides

        self.nonce = None
        self.commitment = None
        self.commits = {}          
        self.reveals = {}          
        self.shared_seed = None    

        self.ring_order = []       
        self.peer_to_seat = {}     
        self.seat_to_wonder = {}   
        self.selected_guilds = []  
        self.age_decks = {}

    def generate_commit(self)-> str::
        raw_bytes = secrets.token_bytes(32)
        self.nonce = raw_bytes.hex()
        self.commitment = hashlib.sha256(raw_bytes).hexdigest()
        self.commits[self.local_peer_id] = self.commitment
        return self.commitment

    def record_commit(self, peer_id: int, commitment: str):
        self.commits[peer_id] = commitment.lower()

    def verify(self, nonce: str, commitment: str) -> bool:
        if not nonce or not commitment or len(nonce) != 64:
            return False
        raw_bytes = bytes.fromhex(nonce)
        return hashlib.sha256(raw_bytes).hexdigest() == commitment.lower()

    def verify_and_record_reveal(self, peer_id: int, nonce: str) -> bool:
        expected = self.commits.get(peer_id)
        if not self.verify(nonce, expected):
            return False
        self.reveals[peer_id] = nonce.lower()
        return True

    def derive_game_setup(self, live_peer_ids: list[int]):
        sorted_peers = sorted(live_peer_ids)
        num_players = len(sorted_peers)

        # 1. Combine all nonces in ascending peer_id order -> shared_seed
        combined = b""
        for pid in sorted_peers:
            combined += bytes.fromhex(self.reveals[pid])
        self.shared_seed = hashlib.sha256(combined).digest()

        # 2. Seating order (Ring)
        seats = []
        for pid in sorted_peers:
            h = hashlib.sha256(self.shared_seed + bytes([pid])).digest()
            seats.append((h, pid))
        seats.sort()

        self.ring_order = []
        self.peer_to_seat = {}
        for seat_num, (h, pid) in enumerate(seats):
            self.ring_order.append(pid)
            self.peer_to_seat[pid] = seat_num

        # 3. Wonder boards
        boards = []
        for name in WONDERS.keys():
            h = hashlib.sha256(self.shared_seed + name.encode()).digest()
            boards.append((h, name))
        boards.sort()

        for seat_num in range(num_players):
            _, board_name = boards[seat_num]
            side = "A"
            if self.both_sides:
                side_h = hashlib.sha256(self.shared_seed + board_name.encode() + b"side").digest()
                if side_h[-1] % 2 == 1:
                    side = "B"
            self.seat_to_wonder[seat_num] = (board_name, side)

        # 4. Guild cards (pick k + 2)
        guilds = []
        for name in get_guild_names():
            h = hashlib.sha256(self.shared_seed + name.encode()).digest()
            guilds.append((h, name))
        guilds.sort()

        self.selected_guilds = [name for _, name in guilds[: num_players + 2]]

        # 5. Shuffle decks for Ages 1, 2, and 3
        for age in [1, 2, 3]:
            deck = build_age_deck(age, num_players, self.selected_guilds if age == 3 else None)
            age_seed = hashlib.sha256(self.shared_seed + f"AGE_{age}".encode()).digest()
            random.Random(age_seed).shuffle(deck)
            self.age_decks[age] = deck

    def get_ring_confirm_payload(self) -> dict:
        my_seat = self.peer_to_seat[self.local_peer_id]
        board, side = self.seat_to_wonder[my_seat]
        return {"seat": my_seat, "wonder_board": board, "wonder_side": side}

    def verify_ring_confirm(self, sender_peer_id: int, payload: dict) -> bool:
        expected_seat = self.peer_to_seat.get(sender_peer_id)
        if expected_seat is None:
            return False
        expected_board, expected_side = self.seat_to_wonder[expected_seat]
        return (
            payload.get("seat") == expected_seat
            and payload.get("wonder_board") == expected_board
            and payload.get("wonder_side") == expected_side
        )
