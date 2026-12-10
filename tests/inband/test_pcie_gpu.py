# tests/inband/test_pcie_gpu.py
import pytest
    
@pytest.mark.inband
def test_pcie_link_speeds_and_widths(host_hw, sut_config):
    for spec in sut_config["expected_hardware"]["pcie_devices"]:
        devices = host_hw.get_pcie_devices(spec["vendor_device_id"])
        assert len(devices) == spec["expected_count"], (
            f"{spec['name']}: expected {spec['expected_count']} devices, found {len(devices)}"
        )
        for dev in devices:
            assert dev["speed"] == spec["expected_speed"], (
                f"{spec['name']} ({dev['bdf']}) link speed degraded: {dev['speed']} != {spec['expected_speed']}"
            )
            assert dev["width"] == spec["expected_width"], (
                f"{spec['name']} ({dev['bdf']}) link width degraded: {dev['width']} != {spec['expected_width']}"
            )

@pytest.mark.inband
def test_gpu_inventory_and_health(host_hw, sut_config):
    gpu_spec = sut_config["expected_hardware"]["gpus"]
    gpus = host_hw.get_nvidia_gpus()

    assert len(gpus) == gpu_spec["expected_count"]
    for gpu in gpus:
        assert gpu_spec["expected_model"] in gpu["name"]
        assert gpu["vram_mib"] >= gpu_spec["min_vram_mib"]
        assert gpu["temp_c"] <= gpu_spec["max_idle_temp_c"]
        assert gpu["uncorrected_ecc"] == 0, f"GPU {gpu['index']} reported uncorrected ECC errors"

@pytest.mark.inband
def test_gpu_firmware_versions(host_hw, sut_config):
    gpu_spec = sut_config["expected_hardware"]["gpus"]
    gpus = host_hw.get_gpu_firmware_versions()

    assert len(gpus) == gpu_spec["expected_count"]
    for gpu in gpus:
        if "expected_vbios" in gpu_spec:
            assert gpu["vbios_version"] == str(gpu_spec["expected_vbios"]), (
                f"GPU {gpu['index']} ({gpu['pci_bus_id']}) VBIOS mismatch: "
                f"expected {gpu_spec['expected_vbios']}, got {gpu['vbios_version']}"
            )
        if "expected_inforom" in gpu_spec:
            assert gpu["inforom_version"] == str(gpu_spec["expected_inforom"]), (
                f"GPU {gpu['index']} ({gpu['pci_bus_id']}) InfoROM mismatch: "
                f"expected {gpu_spec['expected_inforom']}, got {gpu['inforom_version']}"
            )

# Inject require_gpus into tests/inband/test_pcie_gpu.py
@pytest.mark.inband
def test_gpu_pci_enumeration_and_links(host_hw, require_gpus):
    """Verifies expected GPU count, PCIe link width, and PCIe link speed."""
    gpus = host_hw.get_gpus()

    assert len(gpus) == require_gpus["expected_count"], (
        f"Expected {require_gpus['expected_count']} GPUs, found {len(gpus)}: {gpus}"
    )

    for gpu in gpus:
        assert gpu.link_width == require_gpus["expected_pcie_width"], (
            f"GPU {gpu.pci_bdf} width degraded: {gpu.link_width} "
            f"(expected {require_gpus['expected_pcie_width']})"
        )
        assert gpu.link_speed == require_gpus["expected_pcie_speed"], (
            f"GPU {gpu.pci_bdf} speed degraded: {gpu.link_speed} "
            f"(expected {require_gpus['expected_pcie_speed']})"
        )

@pytest.mark.inband
def test_gpu_driver_health_and_firmware(host_hw, require_gpus):
    """Verifies NVIDIA driver loaded, expected VBIOS/firmware, and no Xid/ECC errors."""
    health_records = host_hw.get_nvidia_smi_health()
    assert len(health_records) == require_gpus["expected_count"]

    expected_vbios = require_gpus.get("expected_vbios")

    for rec in health_records:
        assert rec["ecc_uncorrected"] == 0, (
            f"GPU {rec['index']} ({rec['name']}) reported {rec['ecc_uncorrected']} uncorrected ECC errors"
        )
        assert rec["temp_c"] < require_gpus["max_temp_c"], (
            f"GPU {rec['index']} temp {rec['temp_c']}C exceeds limit {require_gpus['max_temp_c']}C"
        )
        if expected_vbios:
            assert rec["vbios_version"] == expected_vbios, (
                f"GPU {rec['index']} VBIOS mismatch: got {rec['vbios_version']}, expected {expected_vbios}"
            )
