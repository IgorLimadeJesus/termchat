import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from termchat import Relay, load_identity, read_json, send_json


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.relay = Relay(str(Path(self.temp.name) / "users.db"))
        self.clients = []

    def connect(self, identity):
        client, server = socket.socketpair()
        client.settimeout(2)
        self.clients.append(client)
        self.addCleanup(client.close)
        threading.Thread(target=self.relay.handle, args=(server,), daemon=True).start()
        stream = client.makefile("rb")
        self.addCleanup(stream.close)
        send_json(client, {"type": "hello", **identity})
        return client, stream, read_json(stream)

    def test_identity_is_persistent(self):
        path = Path(self.temp.name) / "identity.json"
        self.assertEqual(load_identity(path), load_identity(path))

    def test_group_invites_messages_and_leave(self):
        alice = load_identity(Path(self.temp.name) / "alice.json")
        bob = load_identity(Path(self.temp.name) / "bob.json")
        charlie = load_identity(Path(self.temp.name) / "charlie.json")
        client_a, stream_a, ready_a = self.connect(alice)
        client_b, stream_b, ready_b = self.connect(bob)
        client_c, stream_c, ready_c = self.connect(charlie)
        self.assertEqual(ready_a["type"], "ready")
        self.assertEqual(ready_b["type"], "ready")
        self.assertEqual(ready_c["type"], "ready")
        send_json(client_a, {"type": "message", "body": "antes do convite"})
        self.assertEqual(read_json(stream_a)["type"], "error")
        send_json(client_a, {"type": "invite", "to": bob["id"]})
        self.assertEqual(read_json(stream_a)["type"], "invited")
        self.assertEqual(read_json(stream_b), {"type": "invite", "from": alice["id"]})
        send_json(client_b, {"type": "accept", "to": alice["id"]})
        self.assertEqual(set(read_json(stream_a)["members"]), {alice["id"], bob["id"]})
        self.assertEqual(set(read_json(stream_b)["members"]), {alice["id"], bob["id"]})
        send_json(client_a, {"type": "invite", "to": charlie["id"]})
        self.assertEqual(read_json(stream_a)["type"], "invited")
        self.assertEqual(read_json(stream_c), {"type": "invite", "from": alice["id"]})
        send_json(client_c, {"type": "accept", "to": alice["id"]})
        for stream in (stream_a, stream_b, stream_c):
            self.assertEqual(set(read_json(stream)["members"]), {alice["id"], bob["id"], charlie["id"]})
        send_json(client_a, {"type": "message", "body": "olá"})
        self.assertEqual(read_json(stream_b), {"type": "message", "from": alice["id"], "body": "olá"})
        self.assertEqual(read_json(stream_c), {"type": "message", "from": alice["id"], "body": "olá"})
        send_json(client_b, {"type": "leave"})
        self.assertEqual(read_json(stream_b), {"type": "left"})
        self.assertEqual(set(read_json(stream_a)["members"]), {alice["id"], charlie["id"]})
        self.assertEqual(set(read_json(stream_c)["members"]), {alice["id"], charlie["id"]})
        send_json(client_c, {"type": "message", "body": "continuamos"})
        self.assertEqual(read_json(stream_a)["body"], "continuamos")

    def test_invite_can_be_declined(self):
        alice = load_identity(Path(self.temp.name) / "alice.json")
        bob = load_identity(Path(self.temp.name) / "bob.json")
        client_a, stream_a, _ = self.connect(alice)
        client_b, stream_b, _ = self.connect(bob)
        send_json(client_a, {"type": "invite", "to": bob["id"]})
        read_json(stream_a)
        read_json(stream_b)
        send_json(client_b, {"type": "decline", "to": alice["id"]})
        self.assertEqual(read_json(stream_a)["type"], "declined")
        self.assertEqual(read_json(stream_b)["type"], "declined")

    def test_wrong_token_is_rejected(self):
        alice = load_identity(Path(self.temp.name) / "alice.json")
        self.connect(alice)
        attacker = {"id": alice["id"], "token": "0" * 64}
        _, _, result = self.connect(attacker)
        self.assertEqual(result["type"], "error")

    def test_same_identity_replaces_old_session(self):
        alice = load_identity(Path(self.temp.name) / "alice.json")
        bob = load_identity(Path(self.temp.name) / "bob.json")
        client_a, old_stream, first = self.connect(alice)
        client_b, stream_b, _ = self.connect(bob)
        self.assertEqual(first["type"], "ready")
        send_json(client_a, {"type": "invite", "to": bob["id"]})
        read_json(old_stream)
        read_json(stream_b)
        send_json(client_b, {"type": "accept", "to": alice["id"]})
        read_json(old_stream)
        read_json(stream_b)
        _, new_stream, second = self.connect(alice)
        self.assertEqual(second["type"], "ready")
        self.assertEqual(read_json(old_stream), {"type": "replaced"})
        self.assertEqual(set(read_json(new_stream)["members"]), {alice["id"], bob["id"]})

    def test_server_quit_command_stops_process(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, "termchat.py", "server", "--port", str(port),
             "--db", str(Path(self.temp.name) / "server.db")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True,
        )
        try:
            self.assertIn("Servidor em", process.stdout.readline())
            process.stdin.write("/quit\n")
            process.stdin.flush()
            output, errors = process.communicate(timeout=3)
            self.assertEqual(process.returncode, 0, errors)
            self.assertIn("Servidor encerrado", output)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


if __name__ == "__main__":
    unittest.main()
