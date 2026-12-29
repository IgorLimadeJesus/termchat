"""Windows client entry point with the production server preconfigured."""

import argparse
import sys
from pathlib import Path

from termchat import chat


def main(argv=None):
    parser = argparse.ArgumentParser(description="TermChat: chat no terminal")
    parser.add_argument("--host", default="chat.rittech.com.br")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--identity", default=str(Path.home() / ".termchat" / "identity.json"))
    parser.add_argument("--ca-file")
    parser.add_argument("--insecure-local", action="store_true")
    args = parser.parse_args(argv)
    try:
        chat(args)
    except (OSError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        if sys.stdin.isatty():
            try:
                input("Pressione Enter para fechar...")
            except (EOFError, KeyboardInterrupt):
                pass
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
