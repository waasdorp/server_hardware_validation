# tests/conftest.py
from datetime import datetime
from pathlib import Path
import pytest
import yaml
from server_drivers.ipmi_driver import IPMIDriver
from server_drivers.redfish_driver import RedfishDriver
from server_drivers.vendors import (
    DelliDRACDriver,
    HPEiLODriver,
    SupermicroIPMIDriver,
    SupermicroRedfishDriver,
)


def pytest_addoption(parser):
    parser.addoption(
        "--config",
        action="store",
        default="configs/sut_template.yaml",
        help="Path to SUT YAML configuration file",
    )
    parser.addoption(
        "--cycles",
        action="store",
        type=int,
        default=None,
        help="Override warm and cold reboot iteration counts from YAML",
    )

@pytest.fixture(scope="session")
def sut_config(request):
    with open(request.config.getoption("--config"), "r") as f:
        config = yaml.safe_load(f)

    # Apply CLI --cycles override if provided
    cli_cycles = request.config.getoption("--cycles")
    if cli_cycles is not None:
        stress_cfg = config.setdefault("expected_hardware", {}).setdefault("power_cycle_stress", {})
        stress_cfg["warm_reboot_cycles"] = cli_cycles
        stress_cfg["cold_cycle_cycles"] = cli_cycles

    return config

@pytest.fixture(scope="session")
def require_gpus(sut_config):
    """Automatically skips GPU tests if expected_count is 0 or gpus block is absent."""
    gpu_cfg = sut_config.get("expected_hardware", {}).get("gpus")
    if not gpu_cfg or gpu_cfg.get("expected_count", 0) == 0:
        pytest.skip("Skipping GPU tests: 'expected_count' is 0 or 'gpus' is not configured in SUT YAML.")
    return gpu_cfg

'''
@pytest.fixture(scope="session")
def bmc(sut_config):
    cfg = sut_config["connections"]["bmc"]
    protocol = cfg.get("protocol", "ipmi").lower()

    if protocol == "ipmi":
        return IPMIDriver(
            host=cfg["host"],
            user=cfg["user"],
            password=cfg["password"],
            interface=cfg.get("interface", "lanplus"),
        )
    elif protocol == "redfish":
        return RedfishDriver(
            host=cfg["host"],
            user=cfg["user"],
            password=cfg["password"],
        )
    else:
        raise ValueError(f"Unsupported BMC protocol in config: {protocol}")
'''
@pytest.fixture(scope="session")
def bmc(sut_config):
    cfg = sut_config["connections"]["bmc"]
    protocol = cfg.get("protocol", "ipmi").lower()
    vendor = sut_config.get("sut_metadata", {}).get("vendor", "generic").lower()

    if protocol == "redfish":
        redfish_drivers = {
            "dell": DelliDRACDriver,
            "hpe": HPEiLODriver,
            "supermicro": SupermicroRedfishDriver,
        }
        driver_cls = redfish_drivers.get(vendor, RedfishDriver)
        return driver_cls(
            host=cfg["host"],
            user=cfg["user"],
            password=cfg["password"],
        )

    elif protocol == "ipmi":
        ipmi_drivers = {
            "supermicro": SupermicroIPMIDriver,
        }
        driver_cls = ipmi_drivers.get(vendor, IPMIDriver)
        return driver_cls(
            host=cfg["host"],
            user=cfg["user"],
            password=cfg["password"],
            interface=cfg.get("interface", "lanplus"),
        )

    else:
        raise ValueError(f"Unsupported BMC protocol in config: {protocol}")

def _collect_failure_artifacts(item) -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sut_config = item.funcargs.get("sut_config", {})
    hostname = sut_config.get("sut_metadata", {}).get("hostname", "unknown_sut")
    safe_test_name = item.name.replace("/", "_").replace("[", "_").replace("]", "")

    artifact_dir = Path("artifacts") / f"{hostname}_{timestamp}_{safe_test_name}"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    # 1. Capture Out-of-Band BMC SEL and Sensor Snapshots
    bmc = item.funcargs.get("bmc")
    if bmc is not None:
        try:
            sel_entries = bmc.get_sel_entries()
            (artifact_dir / "bmc_sel.log").write_text("\n".join(sel_entries) or "No SEL entries")
        except Exception as exc:
            (artifact_dir / "bmc_sel_error.txt").write_text(str(exc))

        try:
            sensors = bmc.get_sensors()
            sensor_lines = [f"{s.category} | {s.name} | {s.reading} {s.units} | {s.status}" for s in sensors]
            (artifact_dir / "bmc_sensors.log").write_text("\n".join(sensor_lines) or "No sensors")
        except Exception as exc:
            (artifact_dir / "bmc_sensors_error.txt").write_text(str(exc))

    # 2. Capture In-Band Host Diagnostics (only if host_hw fixture was active)
    host_hw = item.funcargs.get("host_hw")
    if host_hw is not None:
        inband_commands = {
            "dmesg.log": "dmesg -T | tail -n 300",
            "lspci_vvv.log": "lspci -vvv",
            "nvidia_smi_q.log": "nvidia-smi -q || true",
        }
        for filename, cmd in inband_commands.items():
            try:
                output = host_hw.run_cmd(cmd)
                (artifact_dir / filename).write_text(output)
            except Exception as exc:
                (artifact_dir / f"{filename}.err").write_text(str(exc))

@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()

    # Trigger log collection if setup or test execution fails
    if report.when in ("setup", "call") and report.failed:
        _collect_failure_artifacts(item)
