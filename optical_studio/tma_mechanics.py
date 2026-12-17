"""Mechanical studies based on the off-axis three-conic starting prescription."""
from .model import component

VARIANTS = {
    'tma_enclosed': 'TMA — enclosed, clear pupil',
    'tma_compact': 'TMA — compact, 30 mm pupil',
    'tma_baffled': 'TMA — restrictive entrance baffle',
    'tma_spider': 'TMA — four-arm entrance support',
}


def build_tma(key):
    from .template_library import tma_concept
    p = tma_concept()
    p.name = VARIANTS[key]
    p.metadata['warning'] += ' Mechanical parts are illustrative opaque geometry.'
    p.metadata['purpose'] = p.name + '. ' + p.metadata['warning']

    def add(kind, name, position, **params):
        part = component(kind, name, position, **params)
        p.components.append(part)
        return part

    def panel(name, xyz, size):
        x, y, z = size
        return add('optical_bench', name, xyz, width=x, length=y, thickness=z)

    # Open entrance end for access to the folded beam. Panels meet at their edges.
    for sign, label in [(-1, 'Lower'), (1, 'Upper')]:
        panel(label+' deck', (65, sign*40, 105), (218, 4, 270))
    for x, label in [(-42, 'Left'), (172, 'Right')]:
        panel(label+' wall', (x, 0, 105), (4, 76, 270))
    panel('Rear panel', (65, 0, -32), (218, 84, 4))
    panel('Front cover beside entrance', (102, 0, 242), (144, 84, 4))
    add('housing', 'Entrance barrel', (0, 0, 415), inner_diameter=56,
        outer_diameter=60, length=350)
    add('baffle', 'Entrance stop sleeve', (0, 0, 573), outer_diameter=56,
        inner_diameter=44 if key=='tma_baffled' else 54, length=12)
    add('vane_stack', 'Internal baffles', (0, 0, 400), inner_diameter=54,
        outer_diameter=56, vane_count=5, spacing=60, vane_thickness=2)
    if key=='tma_spider':
        add('spider', 'Entrance test support', (0, 0, 545), hub_diameter=10,
            outer_diameter=56, arm_count=4, arm_width=2, thickness=3)

    for optic in p.components[1:5]:
        x, _, z = optic.position
        diameter = optic.params['diameter']
        radius = diameter/2 + 2
        ring = add('mirror_mount', optic.name+' collar', (x, 0, z),
                   inner_diameter=diameter, outer_diameter=2*radius, length=8)
        ring.rotation = optic.rotation.copy()
        # Embed each foot 1 mm into the collar wall.
        panel(optic.name+' support', (x, -(38+radius-1)/2, z),
              (6, 39-radius, 5))

    if key=='tma_compact':
        # All asphere coefficients beyond conic are zero. Keep detector pitch fixed.
        for part in p.components:
            part.position = [0.6*v for v in part.position]
            for param in ('diameter','radius','substrate_thickness','inner_diameter',
                          'outer_diameter','length','width','thickness','spacing','vane_thickness'):
                if param in part.params:
                    part.params[param] *= 0.6
    p.validate()
    return p
