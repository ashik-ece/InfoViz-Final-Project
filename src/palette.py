"""Colour palettes (all ColorBrewer, colour-vision-deficiency safe) and helpers.

Diverging PuOr, 5 classes:  purple = fewer than expected (or faster), neutral = as expected,
orange = more than expected (or slower).  Sequential Greens for absolute counts and rates (map and calendar), so that
purple and orange keep one meaning each.  Tracts with too little data to judge are grey with a cross.
Income tiers use a lightness ramp (ordered data -> lightness, not hue) so they never reuse the map's diverging hues.
"""
PU_UNDER = "#5E3C99"    # darkest purple
PU_UNDER_LIGHT = "#B2ABD2"
NEUTRAL = "#F7F7F7"
OR_OVER_LIGHT = "#FDB863"
OR_OVER = "#E66101"    # darkest orange

DIVERGING = [[0.0, PU_UNDER], [0.25, PU_UNDER_LIGHT], [0.5, NEUTRAL], [0.75, OR_OVER_LIGHT], [1.0, OR_OVER]]
SEQUENTIAL = [[0.0, "#EDF8E9"], [0.25, "#BAE4B3"], [0.5, "#74C476"], [0.75, "#31A354"], [1.0, "#006D2C"]]
NO_DATA = "#BDBDBD"      # fill of a tract with too little data
THIN_MARK = "#333333"    # the cross drawn on it: a shape cue that needs no colour vision

# income terciles: light -> dark blue-grey, plus line dash as redundant encoding
TIER = {
    0: {"label": "Lowest-income third", "color": "#4292C6", "dash": "dot"},
    1: {"label": "Middle-income third", "color": "#2171B5", "dash": "dash"},
    2: {"label": "Highest-income third", "color": "#08306B", "dash": "solid"},
}
SELECTION = "#111111"
CITY_GREY = "#8C8C8C"
INK = "#1F1F1F"
MUTED = "#595959"
