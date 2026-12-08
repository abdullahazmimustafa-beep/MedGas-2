"""Settings (changeable; nothing here names a drawing)."""
ROUTE_LAYER = "MG-ROUTE"            # the only layer the engineer draws on: one line per route
OUTLET_LAYER = "MG-OUTLET"          # locked markers
BOX_LAYER = "MG-BOX"
RISER_LAYER = "MG-RISER"
SOURCE_LAYER = "MG-SOURCE"
TODO_LAYER = "MG-TODO"
MARKER_LAYERS = (OUTLET_LAYER, BOX_LAYER, RISER_LAYER, SOURCE_LAYER, TODO_LAYER)

HEAL_M = 0.10                       # a free line end this close to a marker, a joint, another free end or a line is joined by the code (and logged)
NEAR_M = 0.50                       # ... between HEAL_M and this it stops the calculation as a near miss: never joined, never ignored
MARKER_MOVED_M = 0.001              # a marker further than this from where the application put it counts as moved
MIN_PIECE_M = 0.0001                # shorter pieces are ignored (a double click); the bundle itself draws pieces under 1 mm

# 0.2: colours of the edit file. Only what the engineer draws now is magenta (the route layer's colour, ByLayer):
# the current routes are written in their own colour on the same layer, and magenta elsewhere in the copy is greyed.
EXISTING_ROUTE_COLOUR = 4             # cyan (ACI): the routes the run drew, still read as routes (by layer, not colour)
QUIET_COLOUR = 8                      # grey (ACI): what was magenta in the architect's drawing, in the edit copy only
