# src/server_drivers/redfish_driver.py
import requests
import urllib3
from typing import List, Dict, Any
from server_drivers.base_bmc import BaseBMCDriver, SensorReading

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class RedfishDriver(BaseBMCDriver):
    ACTION_MAP = {
        "on": "On",
        "off": "ForceOff",
        "cycle": "PowerCycle",
        "reset": "ForceRestart",
    }

    def __init__(self, host: str, user: str, password: str):
        self.host = host
        self.base_url = f"https://{host}"
        self.session = requests.Session()
        self.session.auth = (user, password)
        self.session.verify = False

        # Dynamically discover vendor-specific URIs
        self.system_uri = self._discover_first_member("/redfish/v1/Systems")
        self.manager_uri = self._discover_first_member("/redfish/v1/Managers")
        self.chassis_uris = [m["@odata.id"] for m in self._get("/redfish/v1/Chassis").get("Members", [])]

    def _get(self, uri: str) -> Dict[str, Any]:
        url = uri if uri.startswith("http") else f"{self.base_url}{uri}"
        resp = self.session.get(url, timeout=10)
        resp.raise_for_status()
        return resp.json()

    def _discover_first_member(self, collection_uri: str) -> str:
        data = self._get(collection_uri)
        members = data.get("Members", [])
        if not members:
            raise RuntimeError(f"No Redfish members found at {collection_uri} on {self.host}")
        return members[0]["@odata.id"]

    def get_power_state(self) -> str:
        data = self._get(self.system_uri)
        return data.get("PowerState", "unknown").lower()
    '''
    def set_power_state(self, action: str) -> None:
        system_data = self._get(self.system_uri)
        reset_info = system_data.get("Actions", {}).get("#ComputerSystem.Reset", {})
        target_uri = reset_info.get("target")
        if not target_uri:
            raise RuntimeError(f"Reset action not exposed on {self.system_uri}")

        rf_action = self.ACTION_MAP.get(action.lower(), action)
        url = f"{self.base_url}{target_uri}"
        resp = self.session.post(url, json={"ResetType": rf_action}, timeout=10)
        resp.raise_for_status()
    '''
    # Add to RedfishDriver in src/server_drivers/redfish_driver.py
    def set_power_state(self, action: str) -> None:
        rf_map = {
            "graceful_restart": "GracefulRestart",
            "force_restart": "ForceRestart",
            "power_cycle": "PowerCycle",  # Cold power cycle
            "on": "On",
            "off": "ForceOff",
        }
        if action not in rf_map:
            raise ValueError(f"Unsupported Redfish power action: {action}")

        reset_uri = f"{self.system_uri}/Actions/ComputerSystem.Reset"
        resp = self.session.post(
            f"{self.base_url}{reset_uri}",
            json={"ResetType": rf_map[action]},
            timeout=15,
        )
        resp.raise_for_status()

    def get_sel_entries(self) -> List[str]:
        # Discover LogServices under Manager (handles Sel, IML, Log1, etc.)
        log_services_uri = f"{self.manager_uri}/LogServices"
        services = self._get(log_services_uri).get("Members", [])

        entries = []
        for svc in services:
            svc_uri = svc["@odata.id"]
            # Prioritize hardware event logs (SEL / IML / EventLog)
            if any(key in svc_uri.lower() for key in ["sel", "iml", "log", "event"]):
                svc_data = self._get(svc_uri)
                entries_uri = svc_data.get("Entries", {}).get("@odata.id")
                if entries_uri:
                    members = self._get(entries_uri).get("Members", [])
                    for m in members:
                        entries.append(
                            f"{m.get('Created', '')} | {m.get('Severity', '')} | {m.get('Message', '')}"
                        )
        return entries

    def _map_rf_health(self, status_obj: Dict[str, Any]) -> str:
        state = status_obj.get("State", "Enabled")
        if state in ("Disabled", "Absent"):
            return "disabled"
        health = (status_obj.get("Health") or "OK").lower()
        if health == "ok":
            return "ok"
        return "warning" if health == "warning" else "critical"

    def get_sensors(self) -> List[SensorReading]:
        sensors: List[SensorReading] = []
        chassis_members = self._get("/redfish/v1/Chassis").get("Members", [])

        for member in chassis_members:
            chassis = self._get(member["@odata.id"])

            # 1. Thermal (Temperatures & Fans)
            thermal_uri = chassis.get("Thermal", {}).get("@odata.id")
            if thermal_uri:
                thermal = self._get(thermal_uri)
                for t in thermal.get("Temperatures", []):
                    status = self._map_rf_health(t.get("Status", {}))
                    if status != "disabled":
                        sensors.append(SensorReading(
                            name=t.get("Name", "Temp"),
                            category="temperature",
                            reading=t.get("ReadingCelsius"),
                            units="C",
                            status=status,
                        ))

                for f in thermal.get("Fans", []):
                    status = self._map_rf_health(f.get("Status", {}))
                    if status != "disabled":
                        rpm = f.get("Reading") if f.get("ReadingUnits") == "RPM" else None
                        sensors.append(SensorReading(
                            name=f.get("Name") or f.get("FanName", "Fan"),
                            category="fan",
                            reading=float(rpm) if rpm is not None else None,
                            units="RPM",
                            status=status,
                        ))

            # 2. Power (PSUs)
            power_uri = chassis.get("Power", {}).get("@odata.id")
            if power_uri:
                power = self._get(power_uri)
                for psu in power.get("PowerSupplies", []):
                    status = self._map_rf_health(psu.get("Status", {}))
                    if status != "disabled":
                        watts = psu.get("PowerOutputWatts") or psu.get("LastPowerOutputWatts")
                        sensors.append(SensorReading(
                            name=psu.get("Name", "PSU"),
                            category="psu",
                            reading=float(watts) if watts is not None else None,
                            units="W" if watts is not None else "discrete",
                            status=status,
                        ))
        return sensors

    def get_firmware_inventory(self) -> Dict[str, str]:
        """
        Retrieves firmware versions for all discovered system components.
        Returns a mapping of component names/IDs to version strings.
        """
        inventory: Dict[str, str] = {}

        # 1. Primary Method: Crawl UpdateService/FirmwareInventory (Redfish v1.1+)
        try:
            fw_collection = self._get("/redfish/v1/UpdateService/FirmwareInventory")
            for member in fw_collection.get("Members", []):
                item_uri = member.get("@odata.id")
                if not item_uri:
                    continue
                item_data = self._get(item_uri)
                item_id = item_data.get("Id") or item_uri.split("/")[-1]
                name = item_data.get("Name") or item_id
                version = item_data.get("Version")
                if version:
                    # Avoid overwriting duplicate component names (e.g., multiple NICs/PSUs)
                    key = name if name not in inventory else f"{name} ({item_id})"
                    inventory[key] = str(version).strip()
        except Exception:
            pass

        # 2. Supplement / Fallback: Ensure normalized "BIOS" and "BMC" keys exist
        if "BIOS" not in inventory and getattr(self, "system_uri", None):
            sys_data = self._get(self.system_uri)
            if sys_data.get("BiosVersion"):
                inventory["BIOS"] = str(sys_data["BiosVersion"]).strip()

        if "BMC" not in inventory and getattr(self, "manager_uri", None):
            mgr_data = self._get(self.manager_uri)
            if mgr_data.get("FirmwareVersion"):
                inventory["BMC"] = str(mgr_data["FirmwareVersion"]).strip()

        return inventory
