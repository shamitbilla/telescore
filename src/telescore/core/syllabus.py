"""The JEE Main Physics syllabus: 20 units, U1 to U20, in the official NTA order.

Every question and every blueprint chapter is tagged with one of these unit ids.
"""

from typing import Final

UNITS: Final[dict[str, str]] = {
    "U1": "Units and Measurements",
    "U2": "Kinematics",
    "U3": "Laws of Motion",
    "U4": "Work, Energy and Power",
    "U5": "Rotational Motion",
    "U6": "Gravitation",
    "U7": "Properties of Solids and Liquids",
    "U8": "Thermodynamics",
    "U9": "Kinetic Theory of Gases",
    "U10": "Oscillations and Waves",
    "U11": "Electrostatics",
    "U12": "Current Electricity",
    "U13": "Magnetic Effects of Current and Magnetism",
    "U14": "Electromagnetic Induction and Alternating Currents",
    "U15": "Electromagnetic Waves",
    "U16": "Optics",
    "U17": "Dual Nature of Matter and Radiation",
    "U18": "Atoms and Nuclei",
    "U19": "Electronic Devices",
    "U20": "Experimental Skills",
}

UNIT_IDS: Final[tuple[str, ...]] = tuple(UNITS)


def is_unit_id(unit_id: str) -> bool:
    """Return True if unit_id is one of U1 to U20."""
    return unit_id in UNITS


def unit_name(unit_id: str) -> str:
    """Return the syllabus name for a unit id. Raises KeyError for an unknown id."""
    return UNITS[unit_id]


def unit_order(unit_id: str) -> int:
    """Return the unit's position in the syllabus (U1 is 0). Used for stable sorting."""
    return UNIT_IDS.index(unit_id)
