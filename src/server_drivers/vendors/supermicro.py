# src/server_drivers/vendors/supermicro.py
from typing import List
from server_drivers.base_bmc import SensorReading
from server_drivers.ipmi_driver import IPMIDriver
from server_drivers.redfish_driver import RedfishDriver

class SupermicroRedfishDriver(RedfishDriver):
    """Supermicro Redfish implementation handling Log1/SEL and PSU telemetry."""

    def get_sel_entries(self) -> List[str]:
        for log_id in ("Log1", "SEL"):
            uri = f"{self.manager_uri}/LogServices/{log_id}/Entries"
            try:
                members = self._get(uri).get("Members", [])
                return [
                    f"[{log_id}] {m.get('Created', '')} | {m.get('Severity', '')} | {m.get('Message', '')}"
                    for m in members
                ]
            except Exception:
                continue
        return super().get_sel_entries()

class SupermicroIPMIDriver(IPMIDriver):
    """Supermicro IPMI implementation handling discrete PSU status strings."""

    def get_sensors(self) -> List[SensorReading]:
        sensors = super().get_sensors()
        # Normalize Supermicro's "Presence detected" discrete PSU reading as healthy
        for s in sensors:
            if s.category == "psu" and s.status != "ok":
                # Re-verify discrete PSU status if ipmitool reported hex state 0x01
                if "0x01" in str(s.units):
                    s.status = "ok"
        return sensors
