import hashlib
import json
import os
import socket
import time

from messages import message_types as MT
from networking.packet import Packet

LOBBY_PORT = 7777
T_ANNOUNCE = 2.0
T_STALE = 6.0
T_QUIET = 3.0
T_TIMEOUT = 120.0
MIN_PLAYERS = 3


class LobbyManager:

  def __init__(self, display_name: str, room_code: str, game_port: int, verbose: bool = False):
    self.display_name = display_name
    self.room_code = room_code
    self.game_port = game_port
    self.verbose = verbose

    self.session_id = hashlib.sha256(room_code.encode("utf-8")).digest()[:16]
    self.my_lobby_peer_id = os.urandom(16).hex()
    self.lobby_port = LOBBY_PORT + max(0, game_port - 8001)

    self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
      self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    self.sock.bind(("127.0.0.1", self.lobby_port))
    self.sock.setblocking(False)

    self.roster = {}
    self.acks_received = set()
    self.proposed_hash = None
    self.last_change = time.time()
    self.last_announce = 0.0
    self.start_time = time.time()

  def _log(self, direction: str, pkt: Packet):
    if self.verbose:
      print(f"[{direction} LOBBY] type={hex(pkt.msg_type)} payload={pkt.payload}")

  def _target_lobby_ports(self) -> set[int]:
    ports = {LOBBY_PORT + i for i in range(6)}
    for info in self.roster.values():
      gport = info.get("port")
      if isinstance(gport, int):
        ports.add(LOBBY_PORT + max(0, gport - 8001))
    return ports

  def _broadcast(self, msg_type: int, payload: dict):
    pkt = Packet(1, msg_type, 0, self.session_id, 0xFFFF, payload)
    raw = pkt.pack()
    for port in self._target_lobby_ports():
      try:
        self.sock.sendto(raw, ("127.0.0.1", port))
      except OSError:
        pass
    self._log("SEND", pkt)

  def run(self):
    """Blocks until lobby forms a session, then returns (session_id, my_peer_id, manifest)."""
    print(f"[LOBBY] Searching under room '{self.room_code}' on lobby port {self.lobby_port}...")
    try:
      while True:
        now = time.time()

        if now - self.last_announce >= T_ANNOUNCE:
          presence = {
              "lobby_peer_id": self.my_lobby_peer_id,
              "display_name": self.display_name,
              "host": "127.0.0.1",
              "port": self.game_port,
          }
          self._broadcast(MT.LOBBY_PRESENCE, presence)
          self.roster[self.my_lobby_peer_id] = {**presence, "last_seen": now}
          self.last_announce = now

        while True:
          try:
            raw, addr = self.sock.recvfrom(4096)
          except BlockingIOError:
            break
          except ConnectionResetError:
            continue
          pkt = Packet.unpack(raw)
          if pkt.session_id != self.session_id:
            continue
          self._log("RECV", pkt)

          if pkt.msg_type == MT.LOBBY_PRESENCE:
            pid = pkt.payload["lobby_peer_id"]
            if pid not in self.roster:
              self.last_change = now
              self.acks_received.clear()
              self.proposed_hash = None
            self.roster[pid] = {**pkt.payload, "last_seen": now}

          elif pkt.msg_type == MT.LOBBY_LEAVE:
            pid = pkt.payload["lobby_peer_id"]
            if pid in self.roster:
              del self.roster[pid]
              self.last_change = now
              self.acks_received.clear()
              self.proposed_hash = None

          elif pkt.msg_type == MT.LOBBY_START_VOTE:
            sorted_ids = sorted(self.roster.keys())
            if pkt.payload.get("participants") == sorted_ids:
              p_hash = hashlib.sha256(json.dumps(sorted_ids).encode()).hexdigest()
              self.proposed_hash = p_hash
              self.acks_received.add(self.my_lobby_peer_id)
              self._broadcast(
                  MT.LOBBY_START_ACK,
                  {
                      "lobby_peer_id": self.my_lobby_peer_id,
                      "participants_hash": p_hash,
                  },
              )

          elif pkt.msg_type == MT.LOBBY_START_ACK:
            ack_pid = pkt.payload.get("lobby_peer_id")
            if (
                self.proposed_hash
                and ack_pid in self.roster
                and pkt.payload.get("participants_hash") == self.proposed_hash
            ):
              self.acks_received.add(ack_pid)

        stale = [
            pid
            for pid, info in self.roster.items()
            if pid != self.my_lobby_peer_id and (now - info["last_seen"] > T_STALE)
        ]
        for pid in stale:
          del self.roster[pid]
          self.last_change = now
          self.acks_received.clear()
          self.proposed_hash = None

        timed_out = (now - self.start_time) >= T_TIMEOUT
        if len(self.roster) >= MIN_PLAYERS and ((now - self.last_change) >= T_QUIET or timed_out):
          sorted_ids = sorted(self.roster.keys())
          p_hash = hashlib.sha256(json.dumps(sorted_ids).encode()).hexdigest()
          if self.proposed_hash != p_hash:
            self.proposed_hash = p_hash
            self.acks_received.clear()
            self.acks_received.add(self.my_lobby_peer_id)
            self._broadcast(MT.LOBBY_START_VOTE, {"participants": sorted_ids})
            self._broadcast(
                MT.LOBBY_START_ACK,
                {
                    "lobby_peer_id": self.my_lobby_peer_id,
                    "participants_hash": p_hash,
                },
            )

        roster_ids = set(self.roster.keys())
        if (
            self.proposed_hash
            and len(roster_ids) >= MIN_PLAYERS
            and roster_ids.issubset(self.acks_received)
        ):
          manifest = {}
          my_peer_id = None
          for idx, lpid in enumerate(sorted(roster_ids), start=1):
            info = self.roster[lpid]
            manifest[idx] = {
                "display_name": info["display_name"],
                "host": info["host"],
                "port": info["port"],
            }
            if lpid == self.my_lobby_peer_id:
              my_peer_id = idx
          return self.session_id, my_peer_id, manifest

        if timed_out and len(self.roster) < MIN_PLAYERS:
          self._broadcast(MT.LOBBY_LEAVE, {"lobby_peer_id": self.my_lobby_peer_id})
          raise RuntimeError("Lobby timed out: fewer than 3 players found.")

        time.sleep(0.05)
    finally:
      self.sock.close()