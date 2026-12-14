"""SDK callback entrypoint; all application state lives in emquant_bridge.

gm.run adds its exported API names to this module at runtime.  These callbacks
only forward market-data events; they never call order or account methods.
"""

from app.data_sources.emquant_bridge import (
    init,
    on_bar,
    on_error,
    on_market_data_connected,
    on_market_data_disconnected,
    on_tick,
)
