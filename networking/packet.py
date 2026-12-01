import struct
import json


HEADER_FORMAT = "!BBBB16sHHII"

HEADER_SIZE = 32


class Packet:

    def __init__(
        self,
        version,
        msg_type,
        flags,
        session_id,
        sender_peer_id,
        payload,
        sequence_number=0,
        ack_number=0,
    ):

        self.version = version
        self.msg_type = msg_type
        self.flags = flags

        self.session_id = session_id

        self.sender_peer_id = sender_peer_id

        self.sequence_number = sequence_number
        self.ack_number = ack_number

        self.payload = payload

    def pack(self):

        payload_bytes = json.dumps(
            self.payload
        ).encode("utf-8")

        header = struct.pack(
            HEADER_FORMAT,
            self.version,
            self.msg_type,
            self.flags,
            0,
            self.session_id,
            self.sender_peer_id,
            len(payload_bytes),
            self.sequence_number,
            self.ack_number
        )

        return header + payload_bytes

    @classmethod
    def unpack(cls, raw):

        header = raw[:HEADER_SIZE]

        (
            version,
            msg_type,
            flags,
            _reserved,
            session_id,
            sender_peer_id,
            payload_length,
            sequence_number,
            ack_number
        ) = struct.unpack(
            HEADER_FORMAT,
            header
        )

        payload_bytes = raw[
            HEADER_SIZE:
            HEADER_SIZE + payload_length
        ]

        payload = json.loads(
            payload_bytes.decode("utf-8")
        )

        return cls(
            version,
            msg_type,
            flags,
            session_id,
            sender_peer_id,
            payload,
            sequence_number,
            ack_number
        )
