"""Fixed numbers that describe the truck and the planning model. Plain Python, no Django."""

# The truck, as given in the assessment.
MILES_PER_GALLON = 10.0
MAX_RANGE_MILES = 500.0
TANK_CAPACITY_GALLONS = MAX_RANGE_MILES / MILES_PER_GALLON
START_FUEL_GALLONS = 0.0  # the truck starts empty, so the total pays for every gallon it burns

# Which stations count as "on the route", and what a stop costs in extra driving.
CORRIDOR_MILES = 10.0  # max straight-line distance from the route
DETOUR_ROAD_FACTOR = 1.3  # roads are not straight lines; ~1.3x is a common estimate
START_PUMP_MILES = 10.0  # the first fill-up must be at most this many road miles from the start

# Geometry.
ROUTE_SAMPLE_SPACING_MILES = 0.5
METERS_PER_MILE = 1609.344
EARTH_RADIUS_MILES = 3958.7613

# The price file covers the 48 contiguous states (and DC has none, but routes may start there).
NON_CONTIGUOUS_STATES = frozenset({"AK", "HI"})
