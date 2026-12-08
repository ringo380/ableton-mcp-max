"""Entry point. With no command it runs the MCP server over stdio, exactly as
before. `install`, `uninstall` and `status` are handled without importing the
server, so they print normally and never open its ports."""
import sys


def main():
    from . import installer
    if len(sys.argv) > 1 and (sys.argv[1] in installer.COMMANDS
                              or sys.argv[1] in ("-h", "--help")):
        sys.exit(installer.cli(sys.argv[1:]))
    from .server import main as serve
    serve()


if __name__ == "__main__":
    main()
