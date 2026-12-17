"""Start the pinned Core runtime after applying Explain schema migrations."""
import os

from .migrations import migrate


def main():
    os.umask(0o077)
    migrate()
    from neon_core.web import main as serve
    serve()


if __name__ == '__main__':
    main()
