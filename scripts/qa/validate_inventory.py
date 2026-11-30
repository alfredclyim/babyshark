#!/usr/bin/env python3
"""Validate Illustrator's A00 inventory and write a tab-separated copy."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

p = Path(sys.argv[1] if len(sys.argv) > 1 else 'output/BS01-A00/inventory.json')
data = json.loads(p.read_text(encoding='utf-8-sig'))
objects = data['objects']
ids = [o['id'] for o in objects]
assert len(ids) == len(set(ids)), 'duplicate IDs'
assert not data['errors'] and not data['truncated'], 'inspection incomplete'
assert data['document']['artboard_count'] == len(data['artboards'])
for obj in objects:
    assert obj['parent'] == 'document' or obj['parent'] in ids, obj
    assert obj['type'] and obj['id']
    for key in ('visible_bounds', 'geometric_bounds'):
        if obj.get(key) is not None:
            assert len(obj[key]) == 4, obj
fields = ['id', 'parent', 'collection_index', 'type', 'name', 'visible', 'hidden', 'locked', 'visible_bounds', 'geometric_bounds', 'z_order', 'clipped', 'clipping']
with p.with_suffix('.tsv').open('w', encoding='utf-8', newline='') as f:
    writer = csv.DictWriter(f, fields, delimiter='\t', extrasaction='ignore')
    writer.writeheader()
    writer.writerows(objects)
print('document:', data['document'])
print('objects:', len(objects), dict(Counter(o['type'] for o in objects)))
print('clipped groups:', sum(o.get('clipped') is True for o in objects), 'clipping paths:', sum(o.get('clipping') is True for o in objects))
print('hidden:', sum(o.get('hidden') is True or o.get('visible') is False for o in objects), 'locked:', sum(o.get('locked') is True for o in objects))
