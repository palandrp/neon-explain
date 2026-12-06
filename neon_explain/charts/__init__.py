"""Public chart schema and semantic validator."""
from .contract import KINDS, CHART_TYPES, ChartError, variants, capabilities, MIN_MAGNITUDE


def validate(tile):
    """Validate invariants after structural JSON Schema validation."""
    kind = tile['type']
    if kind not in KINDS:
        return

    def fail(reason):
        raise ChartError(f"{tile['id']}: {reason}")

    def number(v):
        if v and abs(v) < MIN_MAGNITUDE:
            fail('nonzero magnitude below 1e-9')

    if kind == 'formula':
        symbols = [v['symbol'] for v in tile['variables']]
        if len(set(symbols)) != len(symbols):
            fail('duplicate formula symbol')
        return
    if tile['data_kind'] != 'illustrative' and not tile['source'].strip():
        fail('observed or derived values require provenance')
    if kind in ('metric','gauge'):
        number(tile['value'])
        if kind == 'gauge':
            number(tile['min']); number(tile['max'])
            if not tile['min'] < tile['max'] or not tile['min'] <= tile['value'] <= tile['max']:
                fail('invalid gauge range or value')
        return
    chart = tile['chart_type']
    series = tile['series']
    if len({s['label'] for s in series}) != len(series):
        fail('duplicate series label')
    for s in series:
        for v in s['values']:
            number(v)
    if 'thresholds' in tile and chart not in ('bar','line'):
        fail('thresholds are supported only for bar and line')
    thresholds = tile.get('thresholds', [])
    if len({t['label'] for t in thresholds}) != len(thresholds):
        fail('duplicate threshold label')
    for t in thresholds:
        number(t['value'])
    if chart == 'histogram':
        if 'labels' in tile or 'bin_edges' not in tile or len(series) != 1:
            fail('histogram requires bin_edges and one count series, without labels')
        edges = tile['bin_edges']; counts = series[0]['values']
        for v in edges:
            number(v)
        if len(edges) != len(counts)+1 or any(b <= a for a,b in zip(edges,edges[1:])):
            fail('histogram bin edges must strictly increase and bracket every bin')
        if any(v < 0 or int(v) != v for v in counts):
            fail('histogram counts must be nonnegative integers')
        return
    if 'bin_edges' in tile or 'labels' not in tile:
        fail('only histogram uses bin_edges; other charts require labels')
    labels = tile['labels']; n = len(labels)
    limits = {'bar':(1,12,4),'line':(2,24,4),'donut':(2,7,1),'heatmap':(1,12,6)}
    lo, hi, max_series = limits[chart]
    if not lo <= n <= hi or len(series) > max_series:
        fail('category or series count exceeds chart limits')
    if len(set(labels)) != n or any(len(s['values']) != n for s in series):
        fail('labels must be unique and series lengths must match labels')
    if chart == 'donut' and (any(v < 0 for v in series[0]['values']) or sum(series[0]['values']) <= 0):
        fail('donut requires nonnegative values and positive total')
