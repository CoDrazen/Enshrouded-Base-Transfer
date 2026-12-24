"""World-wide object placement limits for dedicated server build 27410843."""

import re
from struct import unpack_from
from uuid import UUID

from .container import SaveFormatError
from .entities import (
    ANIMAL_GROUP, LIVING_ANIMAL_TEMPLATES, PLACED_MARKER, PORTABLE_ANIMAL_TEMPLATES, EntityTable, PlacedSector,
    count_water_dispensers, count_world_animals, count_world_water_dispensers,
)


# BalancingTable.waterSourcesPerFlameLevel, indexed by the world Flame level.
WATER_DISPENSER_LIMITS = (1, 1, 1, 1, 5, 10, 20, 30, 40, 50) + (50,) * 11
ALTAR_LIMITS = (1, 2, 4, 6, 8, 10, 11, 12, 13, 14, 15, 16) + (16,) * 9
FACTORY_LIMIT = 1000
ANIMAL_LIMIT = 128
# BuildTools ItemInfo with IsFactoryEntity, a placed template and no UsesFuel flag.
FACTORY_TEMPLATES = frozenset(UUID(guid).bytes_le for guid in (
    "3a0a6606-6096-464c-b2ac-1d81449bd360",  # Loom
    "8e53ef59-9f32-4f88-bc4d-7232fe5acea6",  # Ectoplasm Press
    "7e4a8652-468b-4aa0-b954-039775e9e9b8",  # Charcoal Kiln
    "f5ac0be1-c650-4c80-8942-5e0212f13317",  # Drying Rack
    "1c79823a-344e-48ff-9335-36fdcbf42596",  # Forge
    "c57f0c12-9054-459a-a05b-c66a0cdfff24",  # Hand Grinder
    "633c342a-ad89-4b53-831e-f795a1d0e4bf",  # Seedbed
    "7609659b-493c-4cac-8c40-c29af683c2fa",  # Kiln
    "a937ae9e-3442-4ece-a854-0ebd3c1cf055",  # Hand Spindle
    "a0f9182f-4db5-4c2a-b82d-4a6db0b0071d",  # Smelter
    "edf5191e-8a9d-4c08-ad00-ee00f2a99e41",  # Table Saw
    "0475005b-c1d9-4816-ad4d-94d9fffae417",  # Alchemy Station
    "03f3570c-bf9f-436e-b0d4-83c2470bbc6d",  # Butter Churn
    "14b6ae47-b317-4207-8812-07f922cae82b",  # Oven
    "5f538bd2-6ab1-4289-b087-a395f5a8aceb",  # Tanning Station
    "130b1593-8624-46f8-9182-d2401fa7bc84",  # Beehive
    "1cd1549d-4e80-4f7d-8fcc-50c229354979",  # Laboratory
    "27b26518-d272-40bc-828a-e36b326bbc25",  # Spinning Wheel
    "0f9e0a09-0010-44d3-8c72-8558ec5f7a34",  # Blast Furnace
    "a7f8bd1b-a9d3-4dbc-b1c2-b030c64de456",  # Carding Machine
    "4a81eda1-23c8-40fd-b2a8-cdb1d8dba562",  # Grill
    "5d28747b-0e6b-408f-8b13-0c73b9a8456b",  # Coffee Brewer
    "1564e836-a5ac-4eee-8f0a-b731160c8650",  # Coffee Roaster
    "f95795bc-e9d3-477b-937d-d5447caa5966",  # Improved Grinder
    "14d240a2-c3ab-4cac-bd21-a659dd448a2f",  # Force Generator
    "268a0cc7-54b6-40cc-8cbb-971c855e7881",  # Infusion Station
    "744654bf-4547-4441-954e-818f853f39d0",  # Cooking Station
    "d7f6a52f-9787-4c2d-bbc0-998666e7bba3",  # Coloring Station
))


def _world_factories(entities: EntityTable) -> int:
    indices = {index for index, template in enumerate(entities.palette) if template in FACTORY_TEMPLATES}
    if not indices:
        return 0
    # Include busy stations whose state cannot be exported. A coincidental match
    # increases this count, so it cannot create extra room below the limit.
    return sum(unpack_from("<H", group.body, match.end())[0] in indices
               for group in entities.groups
               for match in re.finditer(PLACED_MARKER, group.body)
               if match.end() + 2 <= len(group.body))


def _flame_limit(limits: tuple[int, ...], flame: int) -> int | None:
    return limits[flame] if 1 <= flame < len(limits) else None


def check_altar_limit(plan: dict) -> list[str]:
    count = plan["destination_altar_count"]
    flame = plan["destination_flame_level"]
    limit = _flame_limit(ALTAR_LIMITS, flame)
    plan["altar_slots"] = {"in_use": count, "incoming": 1, "limit": limit}
    if limit is None:
        return [f"Could not verify the altar limit at Flame level {flame}."]
    if count + 1 > limit:
        return [f"Altar limit exceeded. This would use {count + 1} of {limit} altar slots at Flame level {flame}."]
    return []


def _check_water_dispensers(plan: dict, entities: EntityTable, incoming: int) -> list[str]:
    flame = plan["destination_flame_level"]
    limit = _flame_limit(WATER_DISPENSER_LIMITS, flame)
    try:
        in_use = count_world_water_dispensers(entities)
    except SaveFormatError as exc:
        return [f"Could not verify the water dispenser count. {exc}"]
    plan["water_dispensers"] = {"in_use": in_use, "incoming": incoming, "limit": limit}
    if limit is None:
        return [f"Could not verify the water dispenser limit at Flame level {flame}."]
    if in_use + incoming > limit:
        return [f"Water dispenser limit exceeded. This would use {in_use + incoming} "
                f"of {limit} dispensers at Flame level {flame}."]
    return []


def check_placed_object_limits(plan: dict, entities: EntityTable, placements: tuple[PlacedSector, ...]) -> list[str]:
    problems = []
    animals = sum(len(sector.objects) for sector in placements if sector.group == ANIMAL_GROUP)
    misplaced = any((obj.template not in PORTABLE_ANIMAL_TEMPLATES if sector.group == ANIMAL_GROUP
                     else obj.template in LIVING_ANIMAL_TEMPLATES)
                    for sector in placements for obj in sector.objects)
    if misplaced:
        problems.append("This package contains an animal outside the supported livestock and fish records.")
    elif animals:
        try:
            in_use = count_world_animals(entities)
        except SaveFormatError as exc:
            problems.append(f"Could not verify the animal count. {exc}")
        else:
            plan["animals"] = {"in_use": in_use, "incoming": animals, "limit": ANIMAL_LIMIT}
            if in_use + animals > ANIMAL_LIMIT:
                problems.append(f"Animal limit exceeded. This would use {in_use + animals} "
                                f"of {ANIMAL_LIMIT} animal slots.")
    incoming_water = count_water_dispensers(placements)
    if incoming_water:
        problems.extend(_check_water_dispensers(plan, entities, incoming_water))

    incoming_factories = sum(obj.template in FACTORY_TEMPLATES for sector in placements for obj in sector.objects)
    if incoming_factories:
        in_use = _world_factories(entities)
        plan["factories"] = {"in_use": in_use, "incoming": incoming_factories, "limit": FACTORY_LIMIT}
        if in_use + incoming_factories > FACTORY_LIMIT:
            problems.append(f"Could not fit {incoming_factories} more factories within the world limit of "
                            f"{FACTORY_LIMIT}. The save has {in_use} matching factory records.")

    return problems
