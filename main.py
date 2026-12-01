import threading
import hashlib
import secrets

from networking.packet import Packet
from networking.udp_manager import UDPManager
from lobby.seed_manager import SeedManager
from lobby.lobby_manager import LobbyManager

VERSION = 1

NAME = input("Display Name: ")
ROOM = input("Room Code: ")
PORT = int(input("Game Port (e.g. 8001): "))
VERBOSE = input("Verbose mode? (y/n): ").lower() == "y"

lobby = LobbyManager(display_name=NAME, room_code=ROOM, game_port=PORT, verbose=VERBOSE)
SESSION_ID, PEER_ID, MANIFEST = lobby.run()

udp = UDPManager(PORT)
seed_manager = SeedManager()

received_commitments = {}

card_nonce = None
card_commitment = None

received_card_commitments = {}

seq = 1

def log(msg):

    if VERBOSE:
        print(msg)

def receiver():

    while True:

        data, addr = udp.receive()

        if data is None:
            continue

        packet = Packet.unpack(data)

        if VERBOSE:
            print("\n=== RECEIVED ===")

        log(
            f"[RECV] "
            f"type={hex(packet.msg_type)} "
            f"seq={packet.sequence_number} "
            f"payload={packet.payload}"
        )

        if packet.msg_type == 0x05:

            log("HELLO received")

            reply = Packet(
                version=1,
                msg_type=0x06,
                flags=0,
                session_id=SESSION_ID,
                sender_peer_id=PEER_ID,
                payload={},
                sequence_number=1
            )
            
            log(
                f"[SEND] "
                f"type={hex(reply.msg_type)} "
                f"seq={reply.sequence_number} "
                f"payload={reply.payload}"
            )
            
            udp.send(
                addr[0],
                addr[1],
                reply
            )

        elif packet.msg_type == 0x06:

            log("HELLO_ACK received")

        elif packet.msg_type == 0x07:

            received_commitments[
                packet.sender_peer_id
            ] = packet.payload["commitment"]

            log("SEED_COMMIT received")

        elif packet.msg_type == 0x08:

            log("SEED_REVEAL received")

            nonce = packet.payload["nonce"]

            commitment = received_commitments.get(
                packet.sender_peer_id
            )

            valid = seed_manager.verify(
                nonce,
                commitment
            )

            log(f"VALID: {valid}")
            
        elif packet.msg_type == 0x09:

            log("RING_CONFIRM received")

            log(packet.payload)
            
        elif packet.msg_type == 0x0A:

            received_card_commitments[
                packet.sender_peer_id
            ] = packet.payload["commitment"]

            log("CARD_COMMIT received")
            
        elif packet.msg_type == 0x0B:

            log("CARD_REVEAL received")

            card = packet.payload["card"]
            action = packet.payload["action"]
            nonce = packet.payload["nonce"]

            commitment = received_card_commitments.get(
                packet.sender_peer_id
            )

            calculated = hashlib.sha256(
                (
                    card +
                    action +
                    nonce
                ).encode()
            ).hexdigest()

            log(
                f"CARD VALID: "
                f"{calculated == commitment}"
            )
            
        elif packet.msg_type == 0x0C:

            log("ACTION_ANNOUNCE received")
            log(packet.payload)
            
        elif packet.msg_type == 0x0D:

            log("HAND_PASS received")
            log(packet.payload)

        else:

            log(packet.payload)


threading.Thread(
    target=receiver,
    daemon=True
).start()


while True:

    print("\n=== MENU ===")
    print("1. HELLO")
    print("2. CHAT")
    print("3. SEED_COMMIT")
    print("4. SEED_REVEAL")
    print("5. RING_CONFIRM")
    print("6. CARD_COMMIT")
    print("7. CARD_REVEAL")
    print("8. ACTION_ANNOUNCE")
    print("9. HAND_PASS")
    print("0. EXIT")            # always last

    choice = input("> ")

    if choice == "0":
        break

    target_port = int(
        input("Target Port: ")
    )

    if choice == "1":

        packet = Packet(
            VERSION,
            0x05,
            0,
            SESSION_ID,
            PEER_ID,
            {},
            seq
        )

    elif choice == "2":

        message = input("Message: ")

        packet = Packet(
            VERSION,
            0x18,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "text": message
            },
            seq
        )

    elif choice == "3":

        commitment = seed_manager.generate_commit()

        packet = Packet(
            VERSION,
            0x07,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "commitment": commitment
            },
            seq
        )

    elif choice == "4":

        if seed_manager.nonce is None:
            print("Run SEED_COMMIT first!")
            continue

        packet = Packet(
            VERSION,
            0x08,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "nonce": seed_manager.nonce
            },
            seq
        )
        
    elif choice == "5":

        packet = Packet(
            VERSION,
            0x09,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "seat": PEER_ID - 1,
                "wonder_board": "Alexandria",
                "wonder_side": "A"
            },
            seq
        )
        
    elif choice == "6":

        card = input("Card: ")
        action = input("Action: ")

        card_nonce = secrets.token_hex(32)

        card_commitment = hashlib.sha256(
            (
                card +
                action +
                card_nonce
            ).encode()
        ).hexdigest()

        packet = Packet(
            VERSION,
            0x0A,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "commitment": card_commitment
            },
            seq
        )
        
    elif choice == "7":

        if card_nonce is None:
            print("Run CARD_COMMIT first!")
            continue

        card = input("Card: ")
        action = input("Action: ")

        packet = Packet(
            VERSION,
            0x0B,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "card": card,
                "action": action,
                "nonce": card_nonce
            },
            seq
        )
        
    elif choice == "8":

        action = input("Action: ")

        packet = Packet(
            VERSION,
            0x0C,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "action": action
            },
            seq
        )
    
    elif choice == "9":

        packet = Packet(
            VERSION,
            0x0D,
            0,
            SESSION_ID,
            PEER_ID,
            {
                "direction": "left"
            },
            seq
        )

    else:

        print("Invalid option")
        continue

    log(
        f"[SEND] "
        f"type={hex(packet.msg_type)} "
        f"seq={packet.sequence_number} "
        f"payload={packet.payload}"
    )

    udp.send(
        "127.0.0.1",
        target_port,
        packet
    )

    seq += 1