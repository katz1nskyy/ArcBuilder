"""Physical world scale. Never confuse metres/block with its reciprocal."""
from __future__ import annotations

import math

DEFAULT_METERS_PER_BLOCK = 2
METERS_PER_BLOCK = (0.5, 1, 2, 3, 4, 8)
MAX_SIDE_BLOCKS = 1024


def geographic_size(bbox):
    west, south, east, north = bbox
    radius = 6_371_000
    width = 2 * radius * math.asin(abs(math.cos(math.radians((north + south) / 2)) * math.sin(math.radians(east - west) / 2)))
    depth = 2 * radius * math.asin(abs(math.sin(math.radians(north - south) / 2)))
    return width, depth


def arnis_spans(bbox, meters_per_block):
    # Native projection floors geographical metres before scaling. Bounds are
    # inclusive: a 50-block coordinate span occupies 51 block columns.
    return tuple(math.floor(size) / meters_per_block for size in geographic_size(bbox))


def arnis_dimensions(bbox, meters_per_block):
    return tuple(int(span) + 1 for span in arnis_spans(bbox, meters_per_block))


def validate_scale(bbox, meters_per_block):
    if meters_per_block not in METERS_PER_BLOCK:
        raise ValueError('Choose 0.5, 1, 2, 3, 4 or 8 metres per block.')
    if max(arnis_dimensions(bbox, meters_per_block)) > MAX_SIDE_BLOCKS:
        raise ValueError('Selected area exceeds 1024 blocks per side. Choose a smaller area or more metres per block.')


def scale_metadata(bbox, meters_per_block):
    width, depth = geographic_size(bbox)
    return {'meters_per_block': meters_per_block, 'blocks_per_meter': 1 / meters_per_block,
            'size_relative_to_1_to_1': 1 / meters_per_block,
            'reference_distance_m': 100, 'reference_distance_blocks': 100 / meters_per_block,
            'geographic_width_m': round(width, 3), 'geographic_depth_m': round(depth, 3),
            'detail_note': 'Block rounding, minimum feature sizes and upstream terrain-height compression can limit proportional scaling.'}
