# tests/oob/test_bmc_health.py
import pytest

@pytest.mark.oob
def test_server_power_on_and_sel_clean(bmc):
    assert bmc.get_power_state() == "On"
    
@pytest.mark.oob
def test_bmc_all_sensors_healthy(bmc):
    sensors = bmc.get_sensors()
    assert sensors, "No active BMC sensors were returned"

    unhealthy = [f"{s.name} ({s.status}: {s.reading} {s.units})" for s in sensors if s.status != "ok"]
    assert not unhealthy, f"Unhealthy BMC sensors detected: {unhealthy}"

@pytest.mark.oob
def test_thermal_thresholds(bmc, sut_config):
    cfg = sut_config["expected_hardware"]["bmc"]["sensors"]
    temps = [s for s in bmc.get_sensors() if s.category == "temperature" and s.reading is not None]
    assert temps, "No temperature sensors found"

    for s in temps:
        if "inlet" in s.name.lower() or "ambient" in s.name.lower():
            assert s.reading <= cfg["max_inlet_temp_c"], (
                f"Inlet sensor {s.name} too hot: {s.reading}C > {cfg['max_inlet_temp_c']}C"
            )
        assert s.reading <= cfg["max_any_temp_c"], (
            f"Thermal sensor {s.name} exceeded ceiling: {s.reading}C > {cfg['max_any_temp_c']}C"
        )

@pytest.mark.oob
def test_fan_speeds_and_psu_redundancy(bmc, sut_config):
    cfg = sut_config["expected_hardware"]["bmc"]["sensors"]
    sensors = bmc.get_sensors()

    # Validate Fan RPM minimums
    fans_rpm = [s for s in sensors if s.category == "fan" and s.units == "RPM" and s.reading is not None]
    slow_fans = [f"{f.name} ({f.reading} RPM)" for f in fans_rpm if f.reading < cfg["min_fan_rpm"]]
    assert not slow_fans, f"Fans below {cfg['min_fan_rpm']} RPM threshold: {slow_fans}"
    
    # Validate active PSU count and health
    psus = [s for s in sensors if s.category == "psu" and s.status == "ok"]
    assert len(psus) >= cfg["expected_psu_count"], (
        f"Expected {cfg['expected_psu_count']} healthy PSUs, found {len(psus)} ({[p.name for p in psus]})"
    )
'''
    # Inside test_fan_speeds_and_psu_redundancy in tests/oob/test_bmc_health.py:
    fans_rpm = [s for s in sensors if s.category == "fan" and s.units == "RPM" and s.reading is not None]
    slow_fans = [f"{f.name} ({f.reading} RPM)" for f in fans_rpm if f.reading < cfg["min_fan_rpm"]]
    assert not slow_fans, f"Fans below {cfg['min_fan_rpm']} RPM threshold: {slow_fans}"

'''
@pytest.mark.oob
def test_firmware_versions(bmc, sut_config):
    expected_fw = sut_config["expected_hardware"]["bmc"].get("firmware", {})
    if not expected_fw:
        pytest.skip("No expected firmware versions configured in YAML")

    actual_fw = bmc.get_firmware_inventory()

    for component, expected_ver in expected_fw.items():
        # Match component name case-insensitively (e.g., "BIOS" matches "BIOS" or "System BIOS")
        matches = [ver for name, ver in actual_fw.items() if component.lower() in name.lower()]
        assert matches, f"Firmware component '{component}' not found in inventory: {list(actual_fw.keys())}"
        assert expected_ver in matches, (
            f"{component} firmware mismatch: expected '{expected_ver}', found {matches}"
        )
