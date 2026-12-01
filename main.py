import threading

from networking.packet import Packet
from networking.udp_manager import UDPManager
from lobby.seed_manager import SeedManager

VERSION = 1

PORT = int(input("Port: "))
PEER_ID = int(input("Peer ID: "))

SESSION_ID = b"1234567890123456"

udp = UDPManager(PORT)

seed_manager = SeedManager()

received_commitments = {}

seq = 1


def receiver():

    while True:

        data, addr = udp.receive()

        if data is None:
            continue

        packet = Packet.unpack(data)

        print("\n=== RECEIVED ===")

        if packet.msg_type == 0x05:

            print("HELLO received")

            reply = Packet(
                version=1,
                msg_type=0x06,
                flags=0,
                session_id=SESSION_ID,
                sender_peer_id=PEER_ID,
                payload={},
                sequence_number=1
            )

            udp.send(
                addr[0],
                addr[1],
                reply
            )

        elif packet.msg_type == 0x06:

            print("HELLO_ACK received")

        elif packet.msg_type == 0x07:

            received_commitments[
                packet.sender_peer_id
            ] = packet.payload["commitment"]

            print("SEED_COMMIT received")

        elif packet.msg_type == 0x08:

            print("SEED_REVEAL received")

            nonce = packet.payload["nonce"]

            commitment = received_commitments.get(
                packet.sender_peer_id
            )

            valid = seed_manager.verify(
                nonce,
                commitment
            )

            print("VALID:", valid)
            
        elif packet.msg_type == 0x09:

            print("RING_CONFIRM received")

            print(packet.payload)

        else:

            print(packet.payload)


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

    else:

        print("Invalid option")
        continue

    udp.send(
        "127.0.0.1",
        target_port,
        packet
    )

    seq += 1