# src/server_drivers/vendors/dell_idrac.py
from typing import List
from server_drivers.redfish_driver import RedfishDriver

class DelliDRACDriver(RedfishDriver):
    """Dell iDRAC Redfish implementation handling SEL and FaultList logs."""

    def get_sel_entries(self) -> List[str]:
        entries: List[str] = []
        # Dell iDRAC exposes both Sel and FaultList under Manager LogServices
        for log_name in ("Sel", "FaultList"):
            uri = f"{self.manager_uri}/LogServices/{log_name}/Entries"
            try:
                members = self._get(uri).get("Members", [])
                for m in members:
                    entries.append(
                        f"[{log_name}] {m.get('Created', '')} | {m.get('Severity', '')} | {m.get('Message', '')}"
                    )
            except Exception:
                # Fallback if a specific iDRAC firmware version omits FaultList
                continue
        return entries if entries else super().get_sel_entries()
