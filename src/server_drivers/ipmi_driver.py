# src/server_drivers/ipmi_driver.py
import subprocess
import re
from typing import Dict, List
from server_drivers.base_bmc import BaseBMCDriver, SensorReading

class IPMIDriver(BaseBMCDriver):
    def __init__(self, host: str, user: str, password: str, interface: str = "lanplus"):
        self.base_cmd = ["ipmitool", "-I", interface, "-H", host, "-U", user, "-P", password]

    def _run(self, args: List[str], timeout: int = 15) -> str:
        result = subprocess.run(self.base_cmd + args, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            raise RuntimeError(f"IPMI command failed ({' '.join(args)}): {result.stderr.strip()}")
        return result.stdout.strip()

    def get_power_state(self) -> str:
        return self._run(["chassis", "power", "status"]).split()[-1].lower()

    '''
    def set_power_state(self, action: str) -> None:
        self._run(["chassis", "power", action])
    '''
    # Add to IPMIDriver in src/server_drivers/ipmi_driver.py
    def set_power_state(self, action: str) -> None:
        ipmi_map = {
            "graceful_restart": "soft",
            "force_restart": "reset",
            "power_cycle": "cycle",  # Cold power cycle (AC/DC off -> on)
            "on": "on",
            "off": "off",
        }
        if action not in ipmi_map:
            raise ValueError(f"Unsupported IPMI power action: {action}")
        self._run_ipmi(["chassis", "power", ipmi_map[action]])

    def get_sel_entries(self) -> List[str]:
        output = self._run(["sel", "elist"])
        if "SEL has no entries" in output:
            return []
        return [line.strip() for line in output.splitlines() if line.strip()]

    def get_sensors(self) -> List[SensorReading]:
        output = self._run(["sdr", "elist"])
        sensors: List[SensorReading] = []

        for line in output.splitlines():
            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 5:
                continue

            name, _, raw_status, _, raw_reading = parts[:5]
            status_lower = raw_status.lower()
            if status_lower in ("ns", "disabled"):
                continue

            norm_status = "ok" if status_lower == "ok" else "critical"

            # Extract numeric value and unit if present (e.g., "32 degrees C", "5400 RPM")
            num_match = re.match(r"^([-+]?\d*\.?\d+)\s*(.*)$", raw_reading)
            reading = float(num_match.group(1)) if num_match else None
            unit_str = num_match.group(2).lower() if num_match else ""

            if "degrees c" in unit_str or "temp" in name.lower():
                category, units = "temperature", "C"
            elif "rpm" in unit_str or "fan" in name.lower():
                category, units = "fan", "RPM"
            elif any(k in name.lower() for k in ("ps", "psu", "power")) or "watt" in unit_str:
                category, units = "psu", "W" if "watt" in unit_str else "discrete"
            else:
                category, units = "other", unit_str or "discrete"

            sensors.append(
                SensorReading(
                    name=name,
                    category=category,
                    reading=reading,
                    units=units,
                    status=norm_status,
                )
            )
        return sensors

    def get_firmware_inventory(self) -> Dict[str, str]:
        inventory: Dict[str, str] = {}
        output = self._run(["mc", "info"])

        for line in output.splitlines():
            if ":" not in line:
                continue
            key, val = [part.strip() for part in line.split(":", 1)]
            if key == "Firmware Revision":
                inventory["BMC"] = val
            elif key == "IPMI Version":
                inventory["IPMI_Spec"] = val

        return inventory