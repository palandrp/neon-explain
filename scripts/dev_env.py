"""Check host development prerequisites without changing the deployment."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys


class PreflightError(Exception):
    pass


def check_python(version=None):
    if version is None:
        version = sys.version_info[:2]
    if tuple(version) != (3, 13):
        raise PreflightError('Python 3.13 required; run make dev-setup or set PYTHON.')
    try:
        with closing(sqlite3.connect(':memory:')) as connection:
            connection.execute("CREATE VIRTUAL TABLE probe USING fts5(body, tokenize='trigram')")
            connection.execute("INSERT INTO probe VALUES ('reliability')")
            if connection.execute("SELECT count(*) FROM probe WHERE probe MATCH 'liab'").fetchone()[0] != 1:
                raise PreflightError('SQLite trigram search returned an unexpected result.')
            connection.execute("SELECT json('{}')").fetchone()
    except sqlite3.Error as exc:
        raise PreflightError(f'SQLite requires FTS5, trigram and JSON support: {exc}') from exc


def check_tools():
    for name in ('git', 'node'):
        if not shutil.which(name):
            raise PreflightError(f'{name} not found on PATH.')
        try:
            version = subprocess.run([name, '--version'], check=True, capture_output=True,
                                     text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise PreflightError(f'Cannot run {name} --version: {exc}') from exc
        print(f'{name}: {version}')


def executable(path):
    path = os.path.abspath(os.path.expanduser(path))
    if not Path(path).is_file() or not os.access(path, os.X_OK):
        raise PreflightError(f'Chromium executable missing or not executable: {path}')
    return path


def select_browser(chromium, *, override=None):
    if override is not None:
        if not override.strip():
            raise PreflightError('CHROMIUM_PATH is empty; unset it or set an executable path.')
        return executable(override)
    for name in ('chromium', 'chromium-browser'):
        if path := shutil.which(name):
            return executable(path)
    try:
        return executable(chromium.executable_path)
    except PreflightError as exc:
        raise PreflightError(f'{exc}\nInstall a browser with python -m playwright install chromium, '
                             'or set CHROMIUM_PATH.') from exc


def browser_preflight():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise PreflightError('Playwright not installed; run make dev-setup.') from exc
    try:
        with sync_playwright() as playwright:
            path = select_browser(playwright.chromium, override=os.environ.get('CHROMIUM_PATH'))
            browser = playwright.chromium.launch(executable_path=path, args=['--no-sandbox'], timeout=15000)
            try:
                page = browser.new_page()
                page.set_content('<title>NEON preflight</title>', timeout=10000)
                if page.title() != 'NEON preflight':
                    raise PreflightError('Chromium did not render the preflight page.')
            finally:
                browser.close()
    except PreflightError:
        raise
    except Exception as exc:
        raise PreflightError(f'Chromium/Playwright startup failed: {exc}\n'
                             'See docs/development.md for host libraries.') from exc
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('python', 'check', 'browser-path'))
    args = parser.parse_args()
    try:
        check_python()
        if args.command == 'browser-path':
            # stdout is consumed by Make; keep diagnostic output on stderr.
            path = browser_preflight()
            print(f'Browser preflight: PASS ({path})', file=sys.stderr)
            print(path)
        else:
            print(f'Python {sys.version.split()[0]}; SQLite {sqlite3.sqlite_version}; FTS5/trigram/JSON: PASS')
            if args.command == 'check':
                check_tools()
    except PreflightError as exc:
        parser.exit(1, f'Preflight: {exc}\n')


if __name__ == '__main__':
    main()
