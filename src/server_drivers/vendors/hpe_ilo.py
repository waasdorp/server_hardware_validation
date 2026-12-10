# src/server_drivers/vendors/hpe_ilo.py
from typing import List
from server_drivers.base_bmc import SensorReading
from server_drivers.redfish_driver import RedfishDriver

class HPEiLODriver(RedfishDriver):
    """HPE iLO Redfish implementation handling IML logs and fan reading units."""

    def get_sel_entries(self) -> List[str]:
        # HPE stores critical hardware events in Integrated Management Log (IML)
        iml_uri = f"{self.manager_uri}/LogServices/IML/Entries"
        try:
            members = self._get(iml_uri).get("Members", [])
            return [
                f"[IML] {m.get('Created', '')} | {m.get('Severity', '')} | {m.get('Message', '')}"
                for m in members
            ]
        except Exception:
            return super().get_sel_entries()

    def get_sensors(self) -> List[SensorReading]:
        sensors = super().get_sensors()
        # HPE iLO frequently reports fans in % duty cycle rather than RPM;
        # preserve numeric reading with accurate units if RPM was None
        chassis_members = self._get("/redfish/v1/Chassis").get("Members", [])
        for member in chassis_members:
            thermal_uri = self._get(member["@odata.id"]).get("Thermal", {}).get("@odata.id")
            if not thermal_uri:
                continue
            for f in self._get(thermal_uri).get("Fans", []):
                if f.get("ReadingUnits") == "Percent" and f.get("Reading") is not None:
                    name = f.get("Name") or f.get("FanName", "Fan")
                    status = self._map_rf_health(f.get("Status", {}))
                    if status != "disabled":
                        sensors.append(SensorReading(
                            name=name,
                            category="fan",
                            reading=float(f["Reading"]),
                            units="Percent",
                            status=status,
                        ))
        return sensors
