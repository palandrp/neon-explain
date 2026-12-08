"""Measure authenticated local HTTP and MCP reads; do not mutate the catalog."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from getpass import GetPassWarning, getpass
import http.client
from http.cookies import SimpleCookie
import json
import os
import statistics
import sys
import warnings
from time import perf_counter
from urllib.parse import urlencode, urlsplit

MAX_BODY = 8 * 1024 * 1024
COOKIE = 'neon_explain_session'


class BenchmarkError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise BenchmarkError(message)


def request(host, port, method, path, headers=None, payload=None, expected=200):
    """Fresh connection; no redirects, ambient proxies, or response logging."""
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(method, path, body=None if payload is None else json.dumps(payload).encode(),
                     headers=headers or {})
        response = conn.getresponse()
        raw = response.read(MAX_BODY + 1)
        check(len(raw) <= MAX_BODY, 'Response exceeds benchmark limit')
        check(response.status == expected, f'{method} {path.split("?")[0]}: HTTP {response.status}')
        return json.loads(raw) if raw else None, len(raw), response.getheaders()
    finally:
        conn.close()


def local_origin(value):
    try:
        url = urlsplit(value)
        port = url.port or 80
    except ValueError as exc:
        raise BenchmarkError('Invalid local HTTP origin') from exc
    check(url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1', '::1')
          and not any((url.username, url.password, url.query, url.fragment))
          and url.path in ('', '/') and 1 <= port <= 65535,
          'Use the configured loopback HTTP origin, not a public URL')
    return url, port


def measure(name, operation, samples, workers=1):
    def sample(_):
        start = perf_counter()
        size = operation()
        return (perf_counter() - start) * 1000, size

    for _ in range(5):
        sample(0)
    start = perf_counter()
    if workers == 1:
        rows = [sample(i) for i in range(samples)]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(sample, range(samples)))
    elapsed = perf_counter() - start
    times, sizes = zip(*rows)
    p95 = statistics.quantiles(times, n=100, method='inclusive')[94]
    print(f'{name:26s} n={samples:4d} c={workers} p50={statistics.median(times):8.3f} ms '
          f'p95={p95:8.3f} ms  body={min(sizes)}..{max(sizes)} B  rate={samples/elapsed:.1f}/s', flush=True)


def polling(origin, token, get, seconds):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH', '/usr/bin/chromium'),
                                    args=['--no-sandbox'])
        try:
            context = browser.new_context(viewport={'width': 1920, 'height': 1080})
            context.add_cookies([{'name': COOKIE, 'value': token, 'url': origin,
                                  'httpOnly': True, 'sameSite': 'Lax'}])
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda _: errors.append(1))
            page.goto(origin, wait_until='load')
            expect(page.locator('#ex-connection')).to_have_text('Following shared display', timeout=30000)
            page.wait_for_timeout(2500)  # Allow initial synchronization before observation.
            paths = []

            def observe(response):
                path = urlsplit(response.url).path
                if path in ('/api/explain/display', '/api/explain/active'):
                    paths.append((path, response.status))

            before, _ = get('/api/explain/display')
            page.on('response', observe)
            start = perf_counter()
            page.wait_for_timeout(seconds * 1000)
            elapsed = perf_counter() - start
            page.remove_listener('response', observe)
            after, _ = get('/api/explain/display')
            markers = sum(path.endswith('/display') for path, _ in paths)
            active = sum(path.endswith('/active') for path, _ in paths)
            print(f'Browser polling: {elapsed:.1f} s; marker={markers}; active={active}; page errors={len(errors)}')
            check(before == after, 'Display changed during observation; repeat with a stable display')
            check(not errors and all(status == 200 for _, status in paths), 'Browser polling errors')
            check(markers >= 2, 'Too few marker responses; check browser visibility and service health')
            check(active == 0, 'Unexpected full-document requests for unchanged display')
            print('Unchanged display polling: PASS')
        finally:
            browser.close()


def http_benchmark(args):
    url, port = local_origin(args.origin)
    origin = f'{url.scheme}://{url.netloc}'
    headers = {'Host': url.netloc, 'Origin': origin, 'Accept': 'application/json', 'Cache-Control': 'no-store'}

    def send(method, path, payload=None, extra=None):
        h = headers | (extra or {})
        if payload is not None:
            h['Content-Type'] = 'application/json'
        return request(url.hostname, port, method, path, h, payload)

    info, _, _ = send('GET', '/api/session')
    check(info.get('local') is True and info.get('oauth') is False, 'Local login unavailable; stop publication before benchmarking')
    check(info.get('product') == 'NEON // Explain', 'Unexpected product at local origin')
    email = input('Local account email: ').strip()
    with warnings.catch_warnings():
        warnings.simplefilter('error', GetPassWarning)
        try:
            password = getpass('Local account password: ')
        except GetPassWarning as exc:
            raise BenchmarkError('Run the HTTP benchmark in an interactive terminal') from exc
    try:
        _, _, response_headers = send('POST', '/api/login', {'email': email, 'password': password})
    finally:
        del password
    cookie = SimpleCookie()
    for key, value in response_headers:
        if key.lower() == 'set-cookie':
            cookie.load(value)
    check(COOKIE in cookie, 'Missing session cookie')
    token = cookie[COOKIE].value
    headers['Cookie'] = f'{COOKIE}={token}'
    csrf = None
    try:
        session, _, _ = send('GET', '/api/session')
        user = session.get('user') or {}
        csrf = user.get('csrf')
        check(csrf and session.get('product_slug') == 'neon-explain', 'Unexpected authenticated session')
        print(f'HTTP: Explain {session.get("product_version")}; Core {session.get("core_version")}; {origin}')

        def get(path):
            data, size, _ = send('GET', path)
            return data, size

        catalog, _ = get('/api/explain/catalog')
        marker, _ = get('/api/explain/display')
        ident = marker.get('id') or (catalog[0]['id'] if catalog else None)
        workloads = [('session', '/api/session'), ('active marker', '/api/explain/display'),
                     ('active document', '/api/explain/active'), ('catalog page', '/api/explain/catalog'),
                     ('catalog search', '/api/explain/catalog?' + urlencode({'query': args.query}))]
        if ident:
            workloads.append(('get document', '/api/explain/document?' + urlencode({'id': ident})))
        else:
            print('Document read skipped: empty catalog')
        if not marker.get('id'):
            print('Active-document timing covers an empty display')
        for name, path in workloads:
            measure('HTTP ' + name, lambda path=path: get(path)[1], args.samples)
        measure('HTTP marker concurrent', lambda: get('/api/explain/display')[1], args.samples, args.workers)
        if not args.skip_browser:
            polling(origin, token, get, args.poll_seconds)
        else:
            print('Browser polling: NOT RUN')
    finally:
        if csrf:
            send('POST', '/api/logout', {}, {'X-CSRF-Token': csrf})
        else:
            print('Session cleanup unavailable; session expires under Core policy', file=sys.stderr)


def mcp_benchmark(args):
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
               'Authorization': 'Bearer ' + os.environ['NEON_EXPLAIN_MCP_TOKEN'],
               'MCP-Protocol-Version': '2025-11-25'}

    def rpc(method, params):
        data, size, _ = request('127.0.0.1', int(os.getenv('MCP_PORT', '8090')), 'POST', '/mcp', headers,
                                {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
        check('error' not in data and data.get('id') == 1, 'MCP RPC error')
        return data['result'], size

    def call(name, arguments):
        result, size = rpc('tools/call', {'name': name, 'arguments': arguments})
        check(result.get('isError') is False, f'MCP tool failed: {name}')
        return json.loads(result['content'][0]['text']), size

    info, _ = rpc('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                                  'clientInfo': {'name': 'runtime-benchmark', 'version': '1'}})
    print(f'MCP: {info["serverInfo"]["name"]} {info["serverInfo"]["version"]}')
    request('127.0.0.1', int(os.getenv('MCP_PORT', '8090')), 'POST', '/mcp', headers,
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, expected=202)
    # The installed endpoint is stateless; no transport session is allocated.
    catalog, _ = call('search_explanations', {'limit': 30})
    marker, _ = call('get_display', {})
    ident = marker.get('id') or (catalog[0]['id'] if catalog else None)
    workloads = [('get_display', {}), ('search_explanations', {'limit': 30}),
                 ('search_explanations', {'query': args.query, 'limit': 30}),
                 ('get_schema', {}), ('get_visual_capabilities', {}), ('search_assets', {'query': 'rocket'})]
    if ident:
        record, _ = call('get_explanation', {'id': ident})
        check(record['document']['id'] == ident, 'Unexpected MCP document')
        validated, _ = call('validate_explanation', {'document': record['document']})
        check(validated.get('valid') is True, 'Selected document failed validation')
        workloads += [('get_explanation', {'id': ident}), ('validate_explanation', {'document': record['document']})]
    else:
        print('Document read/validation skipped: empty catalog')
    for name, params in workloads:
        label = name + (' query' if name == 'search_explanations' and 'query' in params else '')
        measure('MCP ' + label, lambda name=name, params=params: call(name, params)[1], args.samples)
    measure('MCP marker concurrent', lambda: call('get_display', {})[1], args.samples, args.workers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('http', 'mcp'))
    parser.add_argument('--samples', type=int, default=100)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--query', default='devops')
    parser.add_argument('--origin', default='http://localhost:8096')
    parser.add_argument('--poll-seconds', type=int, default=12)
    parser.add_argument('--skip-browser', action='store_true')
    args = parser.parse_args()
    if not 10 <= args.samples <= 1000 or not 1 <= args.workers <= 8 or not 8 <= args.poll_seconds <= 60:
        parser.error('Use 10–1000 samples, 1–8 workers and 8–60 seconds of observation')
    try:
        (http_benchmark if args.mode == 'http' else mcp_benchmark)(args)
    except BenchmarkError as exc:
        parser.exit(1, f'Benchmark failed: {exc}\n')


if __name__ == '__main__':
    main()
