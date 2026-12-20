"""Minimal read-only developer API v1 client (websockets >=16)."""
import argparse
import asyncio
import json
import time

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

TOPICS = ("screen", "select", "play", "result")
STALE = 5.0


class View:
    def __init__(self):
        self.session = None
        self.sequences = {}
        self.confirmations = set()
        self.active = None
        self.play_id = self.finalized = None

    def clear_display(self):
        self.active = self.play_id = self.finalized = None

    def expire(self):
        if self.active and time.monotonic() >= self.active[1]:
            self.active = None
            print("Live judgement expired.", flush=True)

    def update(self, message, seen):
        topic = message["type"]
        if message["version"] != 1 or topic not in TOPICS:
            return
        if message["session_id"] != self.session:
            self.session = message["session_id"]
            self.sequences.clear()
            self.confirmations.clear()
            self.clear_display()
            seen.clear()

        previous = self.sequences.get(topic, 0)
        sequence = message["sequence"]
        if sequence <= previous and topic in seen:
            return
        # A first snapshot after reconnect can restore an unchanged value.
        # A confirmed snapshot must not be counted as a new result again.
        self.sequences[topic] = max(previous, sequence)
        seen.add(topic)
        data, play_id = message["data"], message["play_id"]
        if topic == "screen":
            if not data["capture_ready"]:
                self.active = None
            print("screen", data, flush=True)
        elif topic == "select":
            print("select", data["music"], flush=True)
        elif topic == "play":
            self.play_id = play_id
            if data["active"] and data["valid"] and self.finalized != play_id:
                age = max(0., time.time() - data["observed_at_ms"] / 1000)
                self.active = (data["ex_score"], time.monotonic() + STALE - age) if age < STALE else None
            else:
                self.active = None
            print("play", play_id, "live EX:", self.active[0] if self.active else None, flush=True)
        elif data["status"] == "confirmed":
            if play_id is not None and play_id == self.play_id:
                self.active = None
                self.finalized = play_id
            # Display sequences increase after a screen flicker. Use the
            # original confirmation sequence to count each save only once.
            confirmation = data.get("confirmation_sequence") or sequence
            repeated = confirmation in self.confirmations
            self.confirmations.add(confirmation)
            print("confirmed snapshot" if repeated else "confirmed",
                  play_id, "final EX:", data["ex_score"], "chart:", data["music"], flush=True)
        else:
            print("result", play_id, data["status"], flush=True)


async def receive(port, topics):
    uri = f"ws://127.0.0.1:{port}/api/v1?topics={','.join(dict.fromkeys(topics))}"
    view = View()
    while True:
        try:
            async with connect(uri, proxy=None, open_timeout=3) as ws:
                seen = set()
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1)
                    except TimeoutError:
                        view.expire()
                        continue
                    view.expire()
                    view.update(json.loads(raw), seen)
        except (OSError, TimeoutError, WebSocketException) as exc:
            view.clear_display()
            print(f"{type(exc).__name__}: cleared display; waiting to reconnect.", flush=True)
            await asyncio.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--topics", nargs="+", choices=TOPICS, default=TOPICS)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        asyncio.run(receive(args.port, args.topics))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
