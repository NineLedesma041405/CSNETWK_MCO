import socket


class UDPManager:

    def __init__(self, port):

        self.socket = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM
        )

        self.socket.bind(
            ("0.0.0.0", port)
        )

    def send(
        self,
        host,
        port,
        packet
    ):

        self.socket.sendto(
            packet.pack(),
            (host, port)
        )

    def receive(self):

        data, addr = self.socket.recvfrom(
            4096
        )

        return data, addr