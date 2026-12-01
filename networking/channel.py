class PeerChannel:

    def __init__(self):

        self.send_seq = 1

        self.recv_seq = 0

        self.pending = {}

    def next_sequence(self):

        seq = self.send_seq

        self.send_seq += 1

        return seq