import hashlib
import secrets


class SeedManager:

    def __init__(self):

        self.nonce = None

        self.commitment = None

    def generate_commit(self):

        self.nonce = secrets.token_hex(32)

        self.commitment = hashlib.sha256(
            self.nonce.encode()
        ).hexdigest()

        return self.commitment

    def verify(
        self,
        nonce,
        commitment
    ):

        return (
            hashlib.sha256(
                nonce.encode()
            ).hexdigest()
            == commitment
        )