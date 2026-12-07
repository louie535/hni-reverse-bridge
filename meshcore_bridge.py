#!/usr/bin/env python3
"""Persistent MeshCore USB owner and reverse HNI chat listener."""
import argparse
import asyncio
import fcntl
import hashlib
import json
import queue
import socket
import sqlite3
import threading
import time

import config
from shared_utils import MAX_BYTES, packets, clean, log
from hni_bridge import AUTOMATION, blocked_name

SOCKET = config.DATA / "meshcore_bridge.sock"
ENABLE = config.DATA / "bridge_reverse.enabled"
MAX_QUEUE = 20

def eligible_chat(payload):
    """MeshCore channel text includes the sender name before ': '."""
    if payload.get("channel_idx") != config.CHANNEL:
        return None
    if payload.get("txt_type", 0) not in (0, 2):
        return None
    text = payload.get("text")
    stamp = payload.get("sender_timestamp")
    if not isinstance(text, str) or not isinstance(stamp, int):
        return None
    sender, separator, body = text.partition(":")
    sender, body = clean(sender), clean(body)
    if not separator or not sender or not body or blocked_name(sender) or AUTOMATION.search(body):
        return None
    if len(sender) > 40:
        return None
    # Channel packets expose the display name, not a verified public key.
    key = hashlib.sha256(json.dumps([sender, stamp, body], ensure_ascii=False).encode()).hexdigest()
    name = sender.replace("[", "").replace("]", "")[:24]
    return key, f"[MC:{name}] {body}"

def client(message=None):
    request = {"op": "ping"} if message is None else {"op": "send", "text": message}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(38)
        sock.connect(str(SOCKET))
        sock.sendall((json.dumps(request, ensure_ascii=False)+"\n").encode())
        with sock.makefile("rb") as stream:
            response = json.loads(stream.readline(4096))
    if not response.get("ok"):
        raise RuntimeError(response.get("error", "MeshCore local request failed"))
    log("MeshCore configured channel verified" if message is None else
        "MeshCore radio accepted packet (not RF delivery confirmation)")

def forward_worker(inbox, stop):
    from sender import radio_send
    with sqlite3.connect(config.DATA / "bridge_reverse_seen.sqlite3") as db:
        db.execute("CREATE TABLE IF NOT EXISTS seen (digest TEXT PRIMARY KEY, stamp REAL)")
        db.commit()
        while not stop.is_set():
            try:
                digest, message = inbox.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if not ENABLE.exists():
                    continue
                db.execute("DELETE FROM seen WHERE stamp < ?", (time.time()-86400,))
                result = db.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (digest,time.time()))
                db.commit()
                if not result.rowcount:
                    continue
                for part in packets(message):
                    if stop.is_set() or not ENABLE.exists():
                        break
                    if not radio_send("meshtastic", part, config.CHANNEL):
                        log("Reverse bridge submission failed; not retried to avoid duplicates")
                        break
            except Exception as exc:
                log(f"Reverse bridge worker error: {type(exc).__name__}")

async def run_listener():
    from meshcore import MeshCore
    mc = await asyncio.wait_for(MeshCore.create_serial(config.MESHCORE_PORT), timeout=35)
    if mc is None:
        raise RuntimeError("MeshCore connection failed")
    stop = threading.Event()
    inbox = queue.Queue(MAX_QUEUE)
    command_lock = asyncio.Lock()
    server = None
    worker = None

    async def handle(reader, writer):
        response = {"ok": False}
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=5)
            if len(line) > 4096:
                raise ValueError("Request too large")
            request = json.loads(line)
            if request["op"] == "ping":
                response = {"ok": True}
            elif request["op"] == "send":
                text = request["text"]
                if not isinstance(text, str) or not text or len(text.encode()) > MAX_BYTES:
                    raise ValueError("Invalid MeshCore text")
                async with command_lock:
                    result = await asyncio.wait_for(mc.commands.send_chan_msg(config.CHANNEL, text), timeout=20)
                if result is None or result.type.name not in ("MSG_OK", "OK", "MSG_SENT"):
                    raise RuntimeError("MeshCore did not accept packet")
                response = {"ok": True}
            else:
                raise ValueError("Unknown operation")
        except Exception as exc:
            response = {"ok": False, "error": type(exc).__name__}
            log(f"MeshCore local request failed: {type(exc).__name__}")
        finally:
            try:
                writer.write((json.dumps(response)+"\n").encode())
                await writer.drain()
            except OSError:
                pass
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    try:
        ch = await asyncio.wait_for(mc.commands.get_channel(config.CHANNEL), timeout=20)
        if not ch or ch.type.name != "CHANNEL_INFO" or ch.payload.get("channel_name") != config.CHANNEL_NAME:
            raise RuntimeError("MeshCore configured channel verification failed")
        SOCKET.unlink(missing_ok=True)
        server = await asyncio.start_unix_server(handle, str(SOCKET), limit=4096)
        SOCKET.chmod(0o600)
        worker = threading.Thread(target=forward_worker, args=(inbox, stop), daemon=True)
        worker.start()
        log(f"MeshCore HNI listener ready; reverse forwarding {'enabled' if ENABLE.exists() else 'preview only'}")
        errors = 0
        while True:
            if not worker.is_alive():
                raise RuntimeError("Reverse worker stopped")
            try:
                # Explicit polling keeps every command serialized, without an independent
                # auto-fetch task racing the existing EAS/weather transmit requests.
                async with command_lock:
                    event = await asyncio.wait_for(mc.commands.get_msg(timeout=3), timeout=5)
                kind = event.type.name if event is not None else "ERROR"
                if kind not in ("CHANNEL_MSG_RECV", "CONTACT_MSG_RECV", "NO_MORE_MSGS"):
                    raise RuntimeError("Unexpected MeshCore receive result")
                errors = 0
            except Exception as exc:
                errors += 1
                log(f"MeshCore receive error {errors}/3: {type(exc).__name__}")
                if errors >= 3:
                    raise
                await asyncio.sleep(2)
                continue
            if kind == "CHANNEL_MSG_RECV":
                item = eligible_chat(event.payload or {})
                if item:
                    if not ENABLE.exists():
                        log(f"Reverse bridge preview (not forwarded): {item[1]}")
                    else:
                        try:
                            inbox.put_nowait(item)
                        except queue.Full:
                            log("Reverse bridge queue full; new chat dropped")
            # Contact/direct messages and other channels are never forwarded or logged.
            await asyncio.sleep(1 if kind == "NO_MORE_MSGS" else 0.15)
    finally:
        stop.set()
        if server is not None:
            server.close()
            await server.wait_closed()
        SOCKET.unlink(missing_ok=True)
        await mc.disconnect()

def serve():
    with (config.DATA / "meshcore_bridge_owner.lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        asyncio.run(run_listener())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--serve", action="store_true")
    group.add_argument("--ping", action="store_true")
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        client()
