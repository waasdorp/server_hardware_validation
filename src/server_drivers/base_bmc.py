# src/server_drivers/base_bmc.py
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Optional

@dataclass
class SensorReading:
    name: str
    category: str                  # "temperature", "fan", "psu", or "other"
    reading: Optional[float]       # Numeric value (e.g., 32.0, 6400.0) or None if discrete
    units: str                     # e.g., "C", "RPM", "W", "discrete"
    status: str                    # Normalized: "ok", "warning", "critical", "disabled"

class BaseBMCDriver(ABC):
    @abstractmethod
    def get_power_state(self) -> str:
        pass

    @abstractmethod
    def set_power_state(self, action: str) -> None:
        """Executes a power action: 'graceful_restart', 'force_restart', 'power_cycle', 'on', 'off'."""
        pass

    @abstractmethod
    def get_sel_entries(self) -> List[str]:
        pass

    @abstractmethod
    def get_sensors(self) -> List[SensorReading]:
        """Return normalized thermal, fan, and PSU readings."""
        pass

    @abstractmethod
    def get_firmware_inventory(self) -> Dict[str, str]:
        """Return mapping of component name -> firmware version string."""
        pass
    