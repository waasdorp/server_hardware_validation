# tests/inband/test_reboot_stress.py
import time
import pytest

def _verify_pcie_and_gpus(host_hw, sut_config, cycle_label: str) -> None:
    """Re-verify PCIe link speeds/widths and GPU health after a reboot."""
    for spec in sut_config["expected_hardware"].get("pcie_devices", []):
        devices = host_hw.get_pcie_devices(spec["vendor_device_id"])
        assert len(devices) == spec["expected_count"], (
            f"[{cycle_label}] {spec['name']}: expected {spec['expected_count']}, found {len(devices)}"
        )
        for dev in devices:
            assert dev["speed"] == spec["expected_speed"], (
                f"[{cycle_label}] {spec['name']} ({dev['bdf']}) speed degraded: {dev['speed']}"
            )
            assert dev["width"] == spec["expected_width"], (
                f"[{cycle_label}] {spec['name']} ({dev['bdf']}) width degraded: {dev['width']}"
            )

    gpu_spec = sut_config["expected_hardware"].get("gpus", {})
    if gpu_spec.get("expected_count", 0) > 0:
        gpus = host_hw.get_nvidia_gpus()
        assert len(gpus) == gpu_spec["expected_count"], (
            f"[{cycle_label}] Expected {gpu_spec['expected_count']} GPUs, found {len(gpus)}"
        )
        for gpu in gpus:
            assert gpu["uncorrected_ecc"] == 0, (
                f"[{cycle_label}] GPU {gpu['index']} reported uncorrected ECC errors"
            )

@pytest.mark.inband
@pytest.mark.power_cycle
def test_warm_reboot_pcie_stability(host_hw, bmc, sut_config):
    cfg = sut_config["expected_hardware"]["power_cycle_stress"]
    cycles = cfg.get("warm_reboot_cycles", 3)
    shutdown_wait = cfg.get("shutdown_wait_sec", 20)
    boot_timeout = cfg.get("boot_timeout_sec", 300)

    for cycle in range(1, cycles + 1):
        label = f"Warm Reboot {cycle}/{cycles}"
        host_hw.trigger_os_reboot()
        time.sleep(shutdown_wait)

        host_hw.wait_for_ssh_up(boot_timeout=boot_timeout)
        assert bmc.get_power_state() == "on", f"[{label}] BMC reports unexpected power state"
        _verify_pcie_and_gpus(host_hw, sut_config, label)

@pytest.mark.inband
@pytest.mark.power_cycle
def test_cold_power_cycle_pcie_stability(host_hw, bmc, sut_config):
    cfg = sut_config["expected_hardware"]["power_cycle_stress"]
    cycles = cfg.get("cold_cycle_cycles", 3)
    shutdown_wait = cfg.get("shutdown_wait_sec", 20)
    boot_timeout = cfg.get("boot_timeout_sec", 300)

    for cycle in range(1, cycles + 1):
        label = f"Cold Power Cycle {cycle}/{cycles}"
        host_hw.close()
        bmc.set_power_state("cycle")
        time.sleep(shutdown_wait)

        host_hw.wait_for_ssh_up(boot_timeout=boot_timeout)
        assert bmc.get_power_state() == "on", f"[{label}] BMC reports unexpected power state"
        _verify_pcie_and_gpus(host_hw, sut_config, label)
