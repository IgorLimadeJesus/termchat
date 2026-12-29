"""Small terminal-only chat with a central TLS relay."""

import argparse
from contextlib import closing
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import threading
from pathlib import Path


MAX_LINE = 8192
ID_PATTERN = re.compile(r"^[a-f0-9]{16}$")


def send_json(sock, value):
    sock.sendall((json.dumps(value, ensure_ascii=False) + "\n").encode("utf-8"))


def read_json(stream):
    raw = stream.readline(MAX_LINE + 1)
    if not raw:
        raise EOFError
    if len(raw) > MAX_LINE or not raw.endswith(b"\n"):
        raise ValueError("pacote grande demais")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("pacote inválido")
    return value


def load_identity(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        identity = {"id": secrets.token_hex(8), "token": secrets.token_hex(32)}
        try:
            with path.open("x", encoding="utf-8") as file:
                json.dump(identity, file)
            if os.name == "posix":
                path.chmod(0o600)
        except FileExistsError:
            pass
    identity = json.loads(path.read_text(encoding="utf-8"))
    if not ID_PATTERN.fullmatch(identity.get("id", "")) or not re.fullmatch(
        r"[a-f0-9]{64}", identity.get("token", "")
    ):
        raise ValueError("arquivo de identidade inválido")
    return identity


class Relay:
    def __init__(self, database):
        self.database = database
        self.lock = threading.Lock()
        self.online = {}
        self.pending = set()
        self.active = {}
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, token_hash TEXT NOT NULL)")

    def authenticate(self, user_id, token):
        if not isinstance(user_id, str) or not ID_PATTERN.fullmatch(user_id):
            return False
        if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token):
            return False
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        with self.lock, closing(sqlite3.connect(self.database)) as db, db:
            row = db.execute("SELECT token_hash FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                db.execute("INSERT INTO users VALUES (?, ?)", (user_id, digest))
                return True
            return hmac.compare_digest(row[0], digest)

    def emit(self, user_id, event):
        with self.lock:
            recipient = self.online.get(user_id)
        if recipient is None:
            return
        try:
            with recipient[1]:
                send_json(recipient[0], event)
        except OSError:
            pass

    def process(self, user_id, item):
        kind = item.get("type")
        target = item.get("to")
        error = lambda message: [(user_id, {"type": "error", "message": message})]
        with self.lock:
            if kind == "invite":
                if not isinstance(target, str) or not ID_PATTERN.fullmatch(target) or target == user_id:
                    return error("ID de contato inválido")
                if target not in self.online:
                    return error("contato desconectado")
                if user_id in self.active or target in self.active:
                    return error("uma das pessoas já está em uma conversa")
                if (user_id, target) in self.pending:
                    return error("convite já enviado")
                self.pending.add((user_id, target))
                return [
                    (user_id, {"type": "invited", "to": target}),
                    (target, {"type": "invite", "from": user_id}),
                ]
            if kind == "accept":
                if (target, user_id) not in self.pending:
                    return error("convite não encontrado")
                if target not in self.online or user_id in self.active or target in self.active:
                    self.pending.discard((target, user_id))
                    return error("convite indisponível")
                self.pending = {pair for pair in self.pending if user_id not in pair and target not in pair}
                self.active[user_id] = target
                self.active[target] = user_id
                return [
                    (user_id, {"type": "connected", "peer": target}),
                    (target, {"type": "connected", "peer": user_id}),
                ]
            if kind == "decline":
                if (target, user_id) not in self.pending:
                    return error("convite não encontrado")
                self.pending.remove((target, user_id))
                return [
                    (user_id, {"type": "declined", "peer": target}),
                    (target, {"type": "declined", "peer": user_id}),
                ]
            if kind == "leave":
                peer = self.active.pop(user_id, None)
                if peer is None:
                    return error("nenhuma conversa ativa")
                self.active.pop(peer, None)
                return [
                    (user_id, {"type": "left", "peer": peer}),
                    (peer, {"type": "left", "peer": user_id}),
                ]
            if kind == "message":
                body = item.get("body")
                if not isinstance(body, str) or not body.strip() or len(body.encode("utf-8")) > 4000:
                    return error("mensagem inválida (máximo 4000 bytes)")
                peer = self.active.get(user_id)
                if peer is None or peer not in self.online:
                    return error("nenhuma conversa ativa")
                return [(peer, {"type": "message", "from": user_id, "body": body})]
            return error("comando inválido")

    def handle(self, conn):
        user_id = None
        send_lock = threading.Lock()

        def reply(event):
            with send_lock:
                send_json(conn, event)

        try:
            with conn, conn.makefile("rb") as stream:
                hello = read_json(stream)
                user_id = hello.get("id")
                if hello.get("type") != "hello" or not self.authenticate(user_id, hello.get("token")):
                    reply({"type": "error", "message": "identidade recusada"})
                    return
                with self.lock:
                    if user_id in self.online:
                        reply({"type": "error", "message": "ID já conectado"})
                        return
                    self.online[user_id] = (conn, send_lock)
                reply({"type": "ready", "id": user_id})
                while True:
                    item = read_json(stream)
                    for recipient_id, event in self.process(user_id, item):
                        self.emit(recipient_id, event)
        except (EOFError, OSError, ValueError, json.JSONDecodeError):
            pass
        finally:
            peer = None
            with self.lock:
                if user_id in self.online and self.online[user_id][0] is conn:
                    del self.online[user_id]
                    self.pending = {pair for pair in self.pending if user_id not in pair}
                    peer = self.active.pop(user_id, None)
                    if peer is not None:
                        self.active.pop(peer, None)
            if peer is not None:
                self.emit(peer, {"type": "left", "peer": user_id})


def serve(args):
    if args.host not in ("127.0.0.1", "::1", "localhost") and not (args.cert and args.key):
        raise ValueError("conexões externas exigem --cert e --key (TLS)")
    if bool(args.cert) != bool(args.key):
        raise ValueError("informe --cert e --key juntos")
    context = None
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.cert, args.key)
    relay = Relay(args.db)
    stop = threading.Event()

    def read_commands():
        for line in sys.stdin:
            if line.strip() == "/quit":
                stop.set()
                break

    with socket.create_server((args.host, args.port), reuse_port=False) as listener:
        listener.settimeout(0.5)
        print(f"Servidor em {args.host}:{args.port}. Digite /quit para encerrar.", flush=True)
        threading.Thread(target=read_commands, daemon=True).start()
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                continue
            try:
                if context:
                    conn.settimeout(5)
                    conn = context.wrap_socket(conn, server_side=True)
                    conn.settimeout(None)
                threading.Thread(target=relay.handle, args=(conn,), daemon=True).start()
            except (ssl.SSLError, OSError):
                conn.close()
    print("Servidor encerrado.")


def receive(sock, state, state_lock):
    try:
        with sock.makefile("rb") as stream:
            while True:
                event = read_json(stream)
                kind = event.get("type")
                if kind == "message":
                    print(f"\n{event['from']}: {event['body']}", flush=True)
                elif kind == "invite":
                    sender = event["from"]
                    with state_lock:
                        state["pending"].add(sender)
                    print(f"\nConvite de {sender}. Use /aceitar {sender} ou /recusar {sender}.", flush=True)
                elif kind == "invited":
                    print(f"\nConvite enviado para {event['to']}. Aguardando resposta.", flush=True)
                elif kind == "connected":
                    with state_lock:
                        state["peer"] = event["peer"]
                        state["pending"].clear()
                    print(f"\nConectado com {event['peer']}. Agora é só digitar sua mensagem. /sair encerra a conversa.", flush=True)
                elif kind == "declined":
                    with state_lock:
                        state["pending"].discard(event["peer"])
                    print(f"\nConvite recusado por {event['peer']}.", flush=True)
                elif kind == "left":
                    with state_lock:
                        state["peer"] = None
                    print(f"\nConversa com {event['peer']} encerrada.", flush=True)
                elif kind == "error":
                    print(f"\nErro: {event.get('message')}", flush=True)
    except (EOFError, OSError, ValueError, json.JSONDecodeError):
        with state_lock:
            state["closed"] = True
            state["peer"] = None
        print("\nConexão encerrada.", flush=True)


def chat(args):
    identity = load_identity(Path(args.identity).expanduser())
    print(f"Seu ID: {identity['id']}")
    raw = socket.create_connection((args.host, args.port), timeout=10)
    if args.insecure_local:
        if args.host not in ("127.0.0.1", "::1", "localhost"):
            raw.close()
            raise ValueError("--insecure-local só funciona com localhost")
        conn = raw
    else:
        context = ssl.create_default_context(cafile=args.ca_file)
        conn = context.wrap_socket(raw, server_hostname=args.host)
    with conn:
        conn.settimeout(None)
        send_json(conn, {"type": "hello", **identity})
        with conn.makefile("rb") as stream:
            greeting = read_json(stream)
        if greeting.get("type") != "ready":
            raise ValueError(greeting.get("message", "conexão recusada"))
        print("Comandos: /conectar ID | /aceitar ID | /recusar ID | /sair | /id | /quit")
        state = {"peer": None, "pending": set(), "closed": False}
        state_lock = threading.Lock()
        threading.Thread(target=receive, args=(conn, state, state_lock), daemon=True).start()
        while True:
            try:
                line = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if line == "/quit":
                break
            with state_lock:
                peer = state["peer"]
                pending = state["pending"].copy()
                closed = state["closed"]
            if closed:
                break
            if line == "/id":
                print(identity["id"])
            elif line.startswith("/conectar "):
                send_json(conn, {"type": "invite", "to": line.split(" ", 1)[1].strip()})
            elif line == "/aceitar" or line.startswith("/aceitar "):
                target = line.split(" ", 1)[1].strip() if " " in line else next(iter(pending), None) if len(pending) == 1 else None
                if target:
                    send_json(conn, {"type": "accept", "to": target})
                else:
                    print("Uso: /aceitar ID (ou /aceitar quando houver um convite)")
            elif line == "/recusar" or line.startswith("/recusar "):
                target = line.split(" ", 1)[1].strip() if " " in line else next(iter(pending), None) if len(pending) == 1 else None
                if target:
                    send_json(conn, {"type": "decline", "to": target})
                else:
                    print("Uso: /recusar ID (ou /recusar quando houver um convite)")
            elif line == "/sair":
                send_json(conn, {"type": "leave"})
            elif line == "/ajuda":
                print("/conectar ID | /aceitar ID | /recusar ID | /sair | /id | /quit")
            elif line.startswith("/"):
                print("Comando desconhecido. Use /ajuda.")
            elif line:
                if peer:
                    send_json(conn, {"type": "message", "body": line})
                else:
                    print("Nenhuma conversa ativa. Use /conectar ID ou aceite um convite.")


def main():
    parser = argparse.ArgumentParser(description="Chat exclusivamente no terminal")
    sub = parser.add_subparsers(dest="command", required=True)
    server = sub.add_parser("server", help="inicia o servidor de retransmissão")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument("--db", default="termchat.sqlite3")
    server.add_argument("--cert", help="certificado TLS PEM")
    server.add_argument("--key", help="chave TLS PEM")
    client = sub.add_parser("chat", help="conecta ao chat")
    client.add_argument("--host", default="127.0.0.1")
    client.add_argument("--port", type=int, default=8765)
    client.add_argument("--identity", default=str(Path.home() / ".termchat" / "identity.json"))
    client.add_argument("--ca-file", help="CA para certificado privado ou autoassinado")
    client.add_argument("--insecure-local", action="store_true", help="sem TLS somente em localhost")
    args = parser.parse_args()
    try:
        (serve if args.command == "server" else chat)(args)
    except (OSError, ValueError, ssl.SSLError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nEncerrado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
