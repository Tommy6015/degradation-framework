"""All degradations, grouped by category. Import each module here so it registers itself.

weather/   天气 / 大气：雾
lens/      镜头污染：雨滴（raindrop.py；精确放置在 placement.py）

New category = new sub-folder with an __init__.py. The categories follow the light's
path (scene / atmosphere -> lens -> sensor), which is also the order in which they are
combined.
"""

# In the order of the light's path, which is also the order of degfw list and the GUI's menu
from .weather import fog  # noqa: F401  (Clear2Fog; loads Depth Pro only when first used)
from .lens import raindrop  # noqa: F401  (camera_contamination_simulation; loads its model only when first used)
