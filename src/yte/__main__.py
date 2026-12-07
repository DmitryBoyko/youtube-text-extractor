from __future__ import annotations

import sys


def main() -> None:
    argv = sys.argv[1:]
    if argv and argv[0] == "--transcribe":
        from yte.transcribe import transcribe_cli

        raise SystemExit(transcribe_cli(argv[1:]))
    if argv:
        from yte.cli import main as cli_main

        raise SystemExit(cli_main(argv))
    from yte.app import main as app_main

    app_main()


if __name__ == "__main__":
    main()
