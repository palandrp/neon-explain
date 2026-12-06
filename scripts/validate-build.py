"""Validate resolved image tags and build paths before invoking Docker BuildKit."""
import json
import runpy
from pathlib import Path
import sys


def check(config, root):
    services = config['services']
    version = runpy.run_path(str(root / 'neon_explain/__init__.py'))['__version__']
    expected = f'neon-explain:{version}'
    for service in ('app', 'mcp'):
        if services[service]['image'] != expected:
            raise ValueError(f'{service} image must match the product version ({expected}).')
    build = services['app']['build']
    context = (root / build['context']).resolve()
    dockerfile = (context / build['dockerfile']).resolve()
    if context != root or dockerfile != root / 'core/deploy/Dockerfile':
        raise ValueError('app build context or Dockerfile does not point to the product checkout.')
    if not dockerfile.is_file():
        raise ValueError('Core Dockerfile is missing.')


if __name__ == '__main__':
    try:
        check(json.load(sys.stdin), Path(__file__).resolve().parents[1])
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
        sys.exit('Compose build preflight failed: invalid resolved configuration.')
    except ValueError as exc:
        sys.exit('Compose build preflight failed: ' + str(exc))
