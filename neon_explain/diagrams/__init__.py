"""Public diagram contract and semantic validation for structurally valid tiles."""
from .contract import KINDS, DiagramError, variants, capabilities


def validate(tile):
    kind = tile['type']
    if kind not in KINDS:
        return

    def fail(reason):
        raise DiagramError(f"{tile['id']}: {reason}")

    nodes = {n['id']: n for n in tile['nodes']}
    if len(nodes) != len(tile['nodes']):
        fail('duplicate graph node')
    if kind == 'loop' and not 2 <= len(nodes) - tile['split'] <= 5:
        fail('loop requires 2–5 nodes in each lobe')
    seen = set()
    for e in tile.get('edges', []):
        pair = (e['from'], e['to'])
        if pair[0] not in nodes or pair[1] not in nodes or pair[0] == pair[1] or pair in seen:
            fail('invalid or duplicate edge')
        seen.add(pair)
    if kind == 'graph':
        for i, n in enumerate(tile['nodes']):
            if n['x']+n['w']>600 or n['y']+n['h']>220:
                fail('node outside graph bounds')
            if len(n['lines'])*13+8>n['h'] or any(len(line)*6.8+(32 if 'icon' in n else 10)>n['w'] for line in n['lines']):
                fail('node label may not fit')
            for other in tile['nodes'][:i]:
                if n['x']<other['x']+other['w'] and other['x']<n['x']+n['w'] and n['y']<other['y']+other['h'] and other['y']<n['y']+n['h']:
                    fail('overlapping nodes')
    elif kind == 'hierarchy':
        children = {n: [] for n in nodes}
        parents = set()
        for parent, child in seen:
            if child in parents:
                fail('hierarchy node has multiple parents')
            parents.add(child)
            children[parent].append(child)
        roots = nodes.keys() - parents
        if len(roots) != 1:
            fail('hierarchy requires one root')
        visited = set()

        def walk(node, depth):
            if node in visited or depth > 5:
                fail('hierarchy cycle or more than five levels')
            visited.add(node)
            for child in children[node]:
                walk(child, depth + 1)

        walk(next(iter(roots)), 1)
        if visited != nodes.keys():
            fail('hierarchy must be connected')
    elif kind == 'architecture':
        layers = [n['layer'] for n in nodes.values()]
        if set(layers) != set(range(max(layers)+1)) or any(layers.count(i)>4 for i in set(layers)):
            fail('architecture layers must be contiguous with at most four nodes each')
        for n in nodes.values():
            if 'object' not in n:
                continue
            shape = n['object']
            if 'icon' in n:
                fail('architecture node uses either object or icon')
            if ('count' in shape) != (shape['kind'] in ('cluster', 'replicas', 'queue')) or ('state' in shape) != (shape['kind'] == 'circuit-breaker'):
                fail('invalid architecture object parameters')
