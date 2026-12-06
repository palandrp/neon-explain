"""Diagram tile contracts. Geometry is a renderer concern except for legacy graph."""
KINDS = ('graph', 'cycle', 'loop', 'hierarchy', 'architecture')
OBJECTS = ('service', 'database', 'load-balancer', 'cluster', 'replicas', 'queue', 'circuit-breaker')


class DiagramError(ValueError):
    pass


def variants(base, slug, tone, asset_id):
    """Return closed JSON Schema alternatives using the host's shared field types."""
    def obj(fields, optional=()):
        return {'type': 'object', 'properties': fields,
                'required': [k for k in fields if k not in optional], 'additionalProperties': False}

    def text(maximum, minimum=1):
        return {'type': 'string', 'minLength': minimum, 'maxLength': maximum}

    def integer(lo, hi):
        return {'type': 'integer', 'minimum': lo, 'maximum': hi}

    def array(item, lo, hi):
        return {'type': 'array', 'items': item, 'minItems': lo, 'maxItems': hi}

    def tile(kind, **fields):
        return obj({**base, 'type': {'const': kind}, **fields}, ('icon',))

    node = {'id': slug, 'lines': array(text(24), 1, 3), 'tone': tone, 'icon': asset_id}
    plain = obj(node, ('icon',))
    legacy = obj({**node, 'lines': array(text(30), 1, 3), 'x': integer(0, 590), 'y': integer(0, 210),
                  'w': integer(55, 300), 'h': integer(28, 110)}, ('icon',))
    edge = obj({'from': slug, 'to': slug})
    shape = obj({'kind': {'type': 'string', 'enum': list(OBJECTS)}, 'count': integer(1, 6),
                 'state': {'type': 'string', 'enum': ['open', 'closed']}}, ('count', 'state'))
    arch = obj({**node, 'layer': integer(0, 4), 'object': shape}, ('icon', 'object'))
    caption = text(300, 0)
    return [
        tile('graph', nodes=array(legacy, 2, 14), edges=array(edge, 1, 24), caption=caption),
        tile('cycle', nodes=array(plain, 3, 8), center=text(24), caption=caption),
        tile('loop', nodes=array(plain, 4, 10), split=integer(2, 5), labels=array(text(24), 2, 2), caption=caption),
        tile('hierarchy', nodes=array(plain, 2, 14), edges=array(edge, 1, 13), caption=caption),
        tile('architecture', nodes=array(arch, 2, 14), edges=array(edge, 1, 24), caption=caption),
    ]


def capabilities():
    return {'contract': 1, 'types': list(KINDS), 'automatic_layout': list(KINDS[1:]),
            'architecture_objects': list(OBJECTS),
            'rules': [
                'cycle: 3–8 ordered nodes; the last points to the first; center is a label.',
                'loop: 4–10 ordered nodes; split divides them into two groups of 2–5; labels name the lobes.',
                'hierarchy: parent-to-child edges form one rooted tree, at most five levels.',
                'architecture: contiguous layers starting at zero, at most four nodes per layer; edges are directed.',
                'Architecture objects: cluster, replicas and queue require count (1–6); circuit-breaker requires state (open/closed). Other objects take neither. Use object or icon, not both.',
                'Automatic diagrams use 1–3 lines of at most 24 characters per node. Preserve IDs, order, links and object parameters in translations.',
            ]}
