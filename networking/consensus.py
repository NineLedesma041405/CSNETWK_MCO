import secrets
import time

MIN_PLAYERS = 3
T_RESOURCE_TIMEOUT = 5.0 

VALID_ERROR_CODES = {
    "COMMITMENT_MISMATCH",
    "RING_MISMATCH",
    "AGE_MISMATCH",
    "SCORE_MISMATCH",
    "MALFORMED_MESSAGE",
    "OUT_OF_PHASE",
    "TIMEOUT",
}


class ConsensusManager:
    def __init__(self, local_peer_id: int, ring_order: list[int]):
        self.local_peer_id = local_peer_id
        self.ring_order = list(ring_order)        
        self.live_peers = set(ring_order)         
        self.disconnected_peers = set()           
        self.session_aborted = False
        self.abort_reason = None

        # Tracks consecutive missed turns
        self.missed_turns = {pid: 0 for pid in ring_order}

        # Tracks active private resource-timeout incidents 
        self.incidents = {}

        # Queue of outgoing messages: main.py to UDP
        self.outbox = []

    def get_live_neighbors(self, peer_id: int = None) -> tuple[int | None, int | None]:
        """Returns (left_peer_id, right_peer_id) skipping any disconnected peers."""
        if peer_id is None:
            peer_id = self.local_peer_id

        active_ring = [pid for pid in self.ring_order if pid in self.live_peers]
        if peer_id not in active_ring or len(active_ring) < 2:
            return None, None

        idx = active_ring.index(peer_id)
        left_peer = active_ring[(idx - 1) % len(active_ring)]
        right_peer = active_ring[(idx + 1) % len(active_ring)]
        return left_peer, right_peer

    def broadcast_error(self, code: str, offending_peer: int, detail: str, incident_id: str = None):
        """Queues a 0x14 ERROR broadcast packet."""
        if code not in VALID_ERROR_CODES:
            code = "MALFORMED_MESSAGE"

        payload = {
            "code": code,
            "offending_peer": offending_peer,
            "detail": detail,
        }
        if incident_id is not None:
            payload["incident_id"] = incident_id

        self.outbox.append({"type": "ERROR", "target": None, "payload": payload})

    # Handle error
    def handle_received_error(self, sender_peer_id: int, payload: dict):
        """Processes an incoming 0x14 ERROR packet without crashing."""
        code = payload.get("code")
        offending_peer = payload.get("offending_peer")
        incident_id = payload.get("incident_id")

        # If private RESOURCE_TIMEOUT = run PING/PONG check
        if code == "TIMEOUT" and incident_id and offending_peer in self.live_peers:
            self._handle_timeout_incident_report(sender_peer_id, offending_peer, incident_id)

    # Disconnections
    def record_turn_commit_status(self, received_commit_peers: set[int]):
        """
        Call at the end of each Draft Turn's COMMIT barrier (T_TURN_TIMEOUT).
        2 consecutive missed turns disconnects a peer globally.
        """
        for pid in list(self.live_peers):
            if pid == self.local_peer_id:
                continue

            if pid in received_commit_peers:
                self.missed_turns[pid] = 0
            else:
                self.missed_turns[pid] += 1
                if self.missed_turns[pid] >= 2:
                    self.mark_peer_disconnected(pid, "TIMEOUT")

    def report_broadcast_barrier_failure(self, offending_peer: int, reason: str = "PROTOCOL_VIOLATION"):
        """
        Single-miss disconnection for broadcast-observable failures (Section 11.3):
        - SEED_REVEAL mismatch or timeout
        - RING_CONFIRM / AGE_END / SCORE_REPORT mismatch or timeout
        - Exhausted RETRY_MAX on all channels
        """
        self.mark_peer_disconnected(offending_peer, reason)

    def mark_peer_disconnected(self, peer_id: int, reason: str):
        """Marks a peer DISCONNECTED, broadcasts 0x17 DISCONNECT, and checks min_players."""
        if peer_id not in self.live_peers:
            return

        self.live_peers.remove(peer_id)
        self.disconnected_peers.add(peer_id)

        self.outbox.append({
            "type": "DISCONNECT",
            "target": None,
            "payload": {
                "peer_id": peer_id,
                "reason": reason,
            },
        })

        # Abort if less than 3 live peers remain
        if len(self.live_peers) < MIN_PLAYERS:
            self.session_aborted = True
            self.abort_reason = "QUORUM_LOST"
            self.outbox.append({
                "type": "DISCONNECT",
                "target": None,
                "payload": {
                    "peer_id": self.local_peer_id,
                    "reason": "QUORUM_LOST",
                },
            })

    def handle_received_disconnect(self, payload: dict):
        """Updates local state when another peer broadcasts 0x17 DISCONNECT."""
        peer_id = payload.get("peer_id")
        reason = payload.get("reason", "TIMEOUT")
        if peer_id in self.live_peers:
            self.live_peers.remove(peer_id)
            self.disconnected_peers.add(peer_id)

        if len(self.live_peers) < MIN_PLAYERS and not self.session_aborted:
            self.session_aborted = True
            self.abort_reason = reason

    # Resource-Timeout Consensus
    def report_local_resource_timeout(self, offending_peer: int) -> str:
        """
        Called when a neighbor fails to answer RESOURCE_QUERY after 1 retry.
        Generates a 64-bit hex incident_id (16 chars) and broadcasts ERROR {code: TIMEOUT}.
        """
        incident_id = secrets.token_hex(8)
        self.incidents[incident_id] = {
            "offending_peer": offending_peer,
            "corroborators": {self.local_peer_id},
            "ping_sent_at": None,
            "ping_retries": 0,
            "confirmed_dead": True,  
        }
        self.broadcast_error(
            code="TIMEOUT",
            offending_peer=offending_peer,
            detail="RESOURCE_QUERY timed out after retry",
            incident_id=incident_id,
        )
        self._check_incident_consensus(incident_id)
        return incident_id

    def _handle_timeout_incident_report(self, sender_peer_id: int, offending_peer: int, incident_id: str):
        """
        When another peer reports a private resource timeout, test our own channel
        to offending_peer with PING before corroborating.
        """
        if incident_id not in self.incidents:
            self.incidents[incident_id] = {
                "offending_peer": offending_peer,
                "corroborators": set(),
                "ping_sent_at": None,
                "ping_retries": 0,
                "confirmed_dead": False,
            }

        inc = self.incidents[incident_id]
        inc["corroborators"].add(sender_peer_id)

        # No test + not suspect = send PING
        if (
            self.local_peer_id != offending_peer
            and not inc["confirmed_dead"]
            and inc["ping_sent_at"] is None
        ):
            self._send_probe_ping(offending_peer, incident_id)

        self._check_incident_consensus(incident_id)

    def _send_probe_ping(self, target_peer: int, incident_id: str):
        inc = self.incidents[incident_id]
        inc["ping_sent_at"] = time.time()
        self.outbox.append({
            "type": "PING",
            "target": target_peer,
            "payload": {"incident_id": incident_id},
        })

    def handle_pong(self, sender_peer_id: int):
        """If offending_peer answers our PING, cancel our corroboration for that suspect."""
        for incident_id, inc in list(self.incidents.items()):
            if inc["offending_peer"] == sender_peer_id and not inc["confirmed_dead"]:
                # Suspect is alive = no check
                del self.incidents[incident_id]

    def tick_incidents(self):
        """
        Call periodically in main loop. Retries probe PING once after T_RESOURCE_TIMEOUT (5s),
        and broadcasts corroborating ERROR if the second PING also times out.
        """
        now = time.time()
        for incident_id, inc in list(self.incidents.items()):
            offending = inc["offending_peer"]
            if offending not in self.live_peers or inc["confirmed_dead"]:
                continue

            if inc["ping_sent_at"] is not None and (now - inc["ping_sent_at"]) >= T_RESOURCE_TIMEOUT:
                if inc["ping_retries"] == 0:
                    inc["ping_retries"] = 1
                    self._send_probe_ping(offending, incident_id)
                else:
                    inc["confirmed_dead"] = True
                    inc["corroborators"].add(self.local_peer_id)
                    self.broadcast_error(
                        code="TIMEOUT",
                        offending_peer=offending,
                        detail="Corroborated peer timeout via PING/PONG",
                        incident_id=incident_id,
                    )
                    self._check_incident_consensus(incident_id)

    def _check_incident_consensus(self, incident_id: str):
        """Marks offending_peer DISCONNECTED once every other live peer corroborates."""
        inc = self.incidents.get(incident_id)
        if not inc:
            return

        offending = inc["offending_peer"]
        required_peers = self.live_peers - {offending}

        if required_peers.issubset(inc["corroborators"]):
            del self.incidents[incident_id]
            self.mark_peer_disconnected(offending, "TIMEOUT")