# tests/inband/test_power_cycle.py
import pytest

@pytest.mark.inband
@pytest.mark.stress
def test_power_cycle_pcie_and_health_loop(bmc, host_hw, sut_config):
    """Performs N cold/warm power cycles and re-validates PCIe links, CPUs, RAM, and BMC health."""
    stress_cfg = sut_config.get("stress_tests", {}).get("power_cycle")
    if not stress_cfg or not stress_cfg.get("enabled", False):
        pytest.skip("Power-cycle stress loop disabled in SUT YAML.")

    iterations = stress_cfg.get("iterations", 5)
    action = stress_cfg.get("action", "power_cycle")  # 'power_cycle' (cold) or 'graceful_restart' (warm)
    boot_timeout = stress_cfg.get("boot_timeout_sec", 600)

    gpu_cfg = sut_config.get("expected_hardware", {}).get("gpus", {})
    cpu_cfg = sut_config.get("expected_hardware", {}).get("cpus", {})
    mem_cfg = sut_config.get("expected_hardware", {}).get("memory", {})

    baseline_sel_count = len(bmc.get_sel_entries())

    for cycle in range(1, iterations + 1):
        old_boot_id = host_hw.get_boot_id()

        # 1. Trigger OOB power cycle via Redfish/IPMI
        bmc.set_power_state(action)

        # 2. Wait for OS to go down and come back up with a fresh kernel boot_id
        new_boot_id = host_hw.wait_for_reboot(old_boot_id, timeout_sec=boot_timeout)
        assert new_boot_id != old_boot_id, f"[Cycle {cycle}/{iterations}] Boot ID did not change!"

        # 3. Re-validate CPU & Memory after boot
        if cpu_cfg:
            cpu_info = host_hw.get_cpu_info()
            assert cpu_info["sockets"] == cpu_cfg["expected_sockets"], (
                f"[Cycle {cycle}/{iterations}] CPU socket drop: {cpu_info}"
            )
        if mem_cfg:
            mem_info = host_hw.get_memory_info()
            assert mem_info["total_gb"] >= mem_cfg["min_total_gb"], (
                f"[Cycle {cycle}/{iterations}] RAM drop: {mem_info['total_gb']} GB"
            )
            assert not mem_info["uncorrected_errors"], (
                f"[Cycle {cycle}/{iterations}] MCE/EDAC error after boot: {mem_info['uncorrected_errors']}"
            )

        # 4. Re-validate GPU PCIe link training (catches Gen4/Gen5 training downshifts)
        if gpu_cfg and gpu_cfg.get("expected_count", 0) > 0:
            gpus = host_hw.get_gpus()
            assert len(gpus) == gpu_cfg["expected_count"], (
                f"[Cycle {cycle}/{iterations}] Missing GPU after boot: found {len(gpus)}"
            )
            for gpu in gpus:
                assert gpu.link_width == gpu_cfg["expected_pcie_width"], (
                    f"[Cycle {cycle}/{iterations}] GPU {gpu.pci_bdf} width degraded to {gpu.link_width}"
                )
                assert gpu.link_speed == gpu_cfg["expected_pcie_speed"], (
                    f"[Cycle {cycle}/{iterations}] GPU {gpu.pci_bdf} speed degraded to {gpu.link_speed}"
                )

        # 5. Check BMC for new critical SEL/IML events generated during power transition
        current_sel = bmc.get_sel_entries()
        new_entries = current_sel[baseline_sel_count:]
        critical_new = [
            e for e in new_entries
            if any(k in e.lower() for k in ("critical", "fatal", "uncorrectable", "pcie", "thermal trip"))
        ]
        assert not critical_new, (
            f"[Cycle {cycle}/{iterations}] New critical BMC log entries: {critical_new}"
        )
