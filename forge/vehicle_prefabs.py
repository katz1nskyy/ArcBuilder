"""Lossless road placement of the user's original car schematics."""
from .prefab_formats import rotate_prefab


def road_vehicle(prefab, record, metres_per_block, heading):
    # Blocks have no fractional sizes or arbitrary-angle rotation. Keep details.
    angle = (heading - (90 if record.get('forward_axis') == 'z' else 0)) % 360
    quarter = round(angle / 90) % 4
    error = abs((angle - quarter * 90 + 180) % 360 - 180)
    if error > 20:
        raise ValueError('road_angle_incompatible_with_lossless_90_degree_rotation')
    height, depth, width = prefab.blocks.shape
    return rotate_prefab(prefab, quarter), {
        'resampled': False, 'scale_factor': 1, 'yaw_degrees': quarter * 90,
        'original_dimensions': [width, height, depth], 'rotation_turns': quarter,
        'road_alignment_error_degrees': round(error, 2),
        'omitted_fixed_size_entities': 0, 'omitted_block_entity_details': 0,
    }
