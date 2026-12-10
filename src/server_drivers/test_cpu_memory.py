# tests/inband/test_cpu_memory.py
import pytest

@pytest.mark.inband
def test_cpu_topology_and_core_counts(host_hw, sut_config):
    """Verifies CPU socket count, physical cores, and optional model string."""
    cpu_cfg = sut_config.get("expected_hardware", {}).get("cpus")
    if not cpu_cfg:
        pytest.skip("Skipping CPU tests: 'cpus' not configured in SUT YAML.")

    actual = host_hw.get_cpu_info()

    assert actual["sockets"] == cpu_cfg["expected_sockets"], (
        f"Socket mismatch: found {actual['sockets']}, expected {cpu_cfg['expected_sockets']}"
    )

    if "expected_physical_cores" in cpu_cfg:
        assert actual["physical_cores"] == cpu_cfg["expected_physical_cores"], (
            f"Physical core mismatch: found {actual['physical_cores']}, "
            f"expected {cpu_cfg['expected_physical_cores']}"
        )

    if "expected_total_cores" in cpu_cfg:
        assert actual["logical_cpus"] == cpu_cfg["expected_total_cores"], (
            f"Logical CPU thread mismatch: found {actual['logical_cpus']}, "
            f"expected {cpu_cfg['expected_total_cores']}"
        )

    if "expected_model_substring" in cpu_cfg:
        assert cpu_cfg["expected_model_substring"] in actual["model_name"], (
            f"CPU model mismatch: '{cpu_cfg['expected_model_substring']}' not in '{actual['model_name']}'"
        )

@pytest.mark.inband
def test_system_memory_capacity_and_ecc(host_hw, sut_config):
    """Verifies Linux sees expected RAM (accounting for kernel/BIOS reserved overhead) and zero MCEs."""
    mem_cfg = sut_config.get("expected_hardware", {}).get("memory")
    if not mem_cfg:
        pytest.skip("Skipping memory tests: 'memory' not configured in SUT YAML.")

    actual = host_hw.get_memory_info()

    # Note: Linux MemTotal is typically 1.5%–3% lower than installed physical DIMM capacity
    # due to BIOS/firmware reservations, so compare against min_total_gb.
    assert actual["total_gb"] >= mem_cfg["min_total_gb"], (
        f"Usable RAM too low: {actual['total_gb']} GB (minimum expected {mem_cfg['min_total_gb']} GB)"
    )

    assert not actual["uncorrected_errors"], (
        f"Kernel reported hardware/memory errors:\n" + "\n".join(actual["uncorrected_errors"])
    )
