"""Exercise the pinned Visual gallery with browser-enforced CSP and real resources."""
import argparse
import copy
import json
import mimetypes
import os
import re
import sys
from urllib.parse import urlsplit
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import sync_playwright

from neon_explain.authoring import validate_bundle
from neon_explain.product import STATIC_ASSETS
from neon_explain.schema import SCHEMA, validate
from neon_visual.schema import SCHEMA as VISUAL_SCHEMA, validate_tiles
from neon_visual.visual_assets import registry

ROOT = Path(__file__).resolve().parents[1]
VISUAL = ROOT / 'visual'
VIEWPORTS = ((1920, 1080), (2048, 1152), (2560, 1440), (3840, 2160), (390, 844))
NAMES = ('devops', 'devops.ru', 'sre', 'sre.ru', 'diagram_fixture', 'chart_fixture',
         'sequence_tcp', 'sequence_tcp.ru', 'sequence_oauth', 'sequence_oauth.ru',
         'packet_fixture', 'packet_fixture.ru', 'range_fixture', 'range_fixture.ru',
         'chart_annotations', 'chart_annotations.ru')


def geometry_checks():
    # Reuse the pinned provider's browser assertions, not its runtime server.
    previous = sys.path[:]
    sys.path.insert(0, str(VISUAL / 'tests'))
    try:
        from browser_sequence import check_geometry as sequence
        from browser_packet import check_geometry as packet
        from browser_range import check_geometry as ranges
        from browser_chart_annotations import check_geometry as annotations
        return {'sequence_tcp': ('sequence', sequence), 'sequence_oauth': ('sequence', sequence),
                'packet_fixture': ('packet-header', packet), 'range_fixture': ('segmented-range', ranges),
                'chart_annotations': ('chart', annotations)}
    finally:
        sys.path[:] = previous


def acceptance(*, fixture_transport=False):
    published = json.loads((VISUAL / 'contracts/visual.schema.json').read_text())
    envelope = json.loads((ROOT / 'contracts/document.schema.json').read_text())
    assert published == VISUAL_SCHEMA == (envelope['properties']['tiles'] | {'$schema': published['$schema']})
    assert envelope == SCHEMA
    kinds = {item['properties']['type']['const'] for item in published['items']['oneOf']}
    documents = {name: json.loads((VISUAL / f'examples/{name}.json').read_text()) for name in NAMES}
    validate_bundle(sorted((ROOT / 'catalog').glob('*.json')))
    for doc in documents.values():
        validate_tiles(doc['tiles'])
    # The published gallery does not include the manual graph primitive. Exercise it
    # as a valid additional fixture, along with literal untrusted text.
    literal = '<img src=x onerror="window.neonInjected=true">'
    probe = copy.deepcopy(documents['devops'])
    probe['title'] = literal
    probe['tiles'][0]['title'] = literal
    probe['tiles'].append({'id': 'acceptance-graph', 'type': 'graph', 'title': 'Manual graph',
                           'span': 12, 'tone': 'cyan', 'caption': 'Directed connection', 'nodes': [
                               {'id': 'a', 'lines': ['<script>'], 'x': 20, 'y': 80, 'w': 120, 'h': 50, 'tone': 'blue'},
                               {'id': 'b', 'lines': ['Target'], 'x': 420, 'y': 80, 'w': 120, 'h': 50, 'tone': 'pink'}],
                           'edges': [{'from': 'a', 'to': 'b'}]})
    validate(probe)
    fixtures = dict(documents)
    asset_ids = [row['id'] for row in json.loads((VISUAL / 'contracts/asset-index.json').read_text())]
    assert len(asset_ids) == len(set(asset_ids)) == registry().search()['total']
    assert all(registry().contains(ident) for ident in asset_ids)
    resources = {'/playground.html': VISUAL / 'playground.html'}
    for path in sorted((VISUAL / 'static').iterdir()):
        if path.is_file() and path.suffix in ('.js', '.css'):
            resources['/static/' + path.name] = path
    for route, relative in STATIC_ASSETS.items():
        path = (ROOT / 'static' / relative).resolve()
        if path.is_relative_to(VISUAL / 'static'):
            assert resources['/static' + route].resolve() == path
    errors, failed = [], []
    checks = geometry_checks()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/favicon.ico":
                status, body, mime = 204, b"", "image/x-icon"
            elif path in resources:
                resource = resources[path]
                status, body, mime = 200, resource.read_bytes(), mimetypes.guess_type(resource.name)[0]
            elif path.startswith("/examples/") and path.endswith(".json") and path[10:-5] in fixtures:
                status, body, mime = 200, json.dumps(fixtures[path[10:-5]]).encode(), "application/json"
            else:
                failed.append(path)
                status, body, mime = 404, b"Unknown test resource", "text/plain"
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = None
    if not fixture_transport:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH', '/usr/bin/chromium'),
                                        args=['--no-sandbox'])
            try:
                page = browser.new_page(viewport=dict(width=1920, height=1080))
                page.on('pageerror', lambda err: errors.append(str(err)))
                page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
                page.on('requestfailed', lambda req: failed.append(req.url))
                page.add_init_script('''window.neonViolations=[];
                    document.addEventListener('securitypolicyviolation', e=>window.neonViolations.push(e.violatedDirective));''')

                if fixture_transport:
                    html = (VISUAL / 'playground.html').read_text()
                    html = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', '', html)
                    html = re.sub(r'<link rel="stylesheet" href="([^"<>]+)">',
                                  lambda m: '<style>' + (VISUAL / urlsplit(m[1]).path).read_text() + '</style>', html)
                    html = re.sub(r'<script defer src="[^"<>]+"></script>', '', html)
                    page.set_content(html)
                    page.evaluate("docs=>{window.neonFixtures=docs;window.fetch=async path=>{const name=new URL(path,'http://fixture.invalid/').pathname.slice(10,-5);return {ok:Object.hasOwn(window.neonFixtures,name),json:async()=>window.neonFixtures[name]}}}", fixtures)
                    for name in ('visual-assets.js', 'diagrams.js', 'charts.js', 'renderer.js',
                                 'tile-layout.js', 'sheet-layout.js', 'semantic-layout.js', 'joint-layout.js', 'preview.js'):
                        page.add_script_tag(content=(VISUAL / 'static' / name).read_text())
                else:
                    def restrict(route):
                        if route.request.url.startswith(origin + '/'):
                            route.continue_()
                        else:
                            failed.append(route.request.url)
                            route.abort()
                    page.route('**/*', restrict)
                    page.goto(origin + '/playground.html')
                    assert page.locator('meta[http-equiv="Content-Security-Policy"]').count() == 1
                assert set(page.evaluate('NEONVisual.kinds')) == kinds

                def render(name, doc):
                    page.select_option('#fixture', name)
                    page.wait_for_function('title=>document.querySelector("#title").textContent===title && '
                                           'document.querySelector("#status").textContent.includes("bundled fixture")', arg=doc['title'])
                    assert page.locator('.ex-tile').count() == len(doc['tiles']), name
                    assert page.locator('.ex-tile > header > h2').all_text_contents() == [t['title'] for t in doc['tiles']]
                    assert 'Unsupported tile type.' not in page.locator('#tiles').inner_text()
                    geometry = checks.get(name.removesuffix('.ru'))
                    for width, height in VIEWPORTS:
                        page.set_viewport_size(dict(width=width, height=height))
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name, width)
                        if geometry:
                            kind, check = geometry
                            check(page, [tile for tile in doc['tiles'] if tile['type'] == kind])
                    print(f'{name}: {len(doc["tiles"])} tiles, {len(VIEWPORTS)} viewports PASS')

                for name, doc in documents.items():
                    render(name, doc)
                fixtures['devops'] = probe
                if fixture_transport:
                    page.evaluate('doc=>window.neonFixtures.devops=doc', probe)
                render('devops', probe)
                assert page.locator('#tiles img, #tiles script').count() == 0
                assert page.evaluate('window.neonInjected === undefined')
                assert set(t['type'] for doc in (*documents.values(), probe) for t in doc['tiles']) == kinds
                # Test every registry ID under all provider modes in bounded DOM batches.
                for start in range(0, len(asset_ids), 100):
                    invalid = page.evaluate('''ids => {
                      const host=document.createElement('div'); document.body.append(host);
                      const bad=[];
                      try {
                        for (const mode of ['original','contrast','monochrome']) {
                          const provider=NEONVisualAssets.createProvider(mode);
                          for (const id of ids) {
                            host.innerHTML=provider.renderIcon(id);
                            const svg=host.firstElementChild;
                            if (!svg || svg.localName!=='svg' || !svg.querySelector('path,circle,ellipse,line,rect,polygon,polyline')) {
                              bad.push([id,mode]); continue;
                            }
                            const box=svg.getBBox();
                            if (![box.x,box.y,box.width,box.height].every(Number.isFinite) || box.width+box.height<=0) bad.push([id,mode]);
                          }
                        }
                      } finally { host.remove(); }
                      return bad;
                    }''', asset_ids[start:start + 100])
                    assert not invalid, invalid
                assert not errors and not failed, (errors, failed)
                if not fixture_transport:
                    assert not page.evaluate('window.neonViolations'), 'Unexpected CSP violation'
                    # Prove the document policy is active, rather than merely checking a meta tag.
                    page.evaluate('''()=>{const script=document.createElement('script');
                        script.textContent='window.neonCspBypass=true'; document.head.append(script);}''')
                    page.wait_for_function('window.neonViolations.length>0')
                    assert page.evaluate('window.neonCspBypass === undefined')
                    violations = page.evaluate('window.neonViolations')
                    assert all(item.startswith('script-src') for item in violations), violations
            finally:
                browser.close()
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
    print(f'Visual acceptance PASS: {len(kinds)} tile types, {len(asset_ids)} assets × 3 modes.')
    print('CSP: NOT RUN (fixture transport)' if fixture_transport else 'CSP: PASS (local HTTP).')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-transport", action="store_true", help="Use in-page fixture transport; skips CSP test.")
    acceptance(fixture_transport=parser.parse_args().fixture_transport)
