# tests/inband/conftest.py
import os
import pytest
from server_drivers.pcie_gpu_driver import HostHardwareDriver

@pytest.fixture(scope="module")
def host_hw(sut_config, bmc):
    assert ipmi.get_power_state() == "on", "SUT is powered off; cannot run in-band tests"
    cfg = sut_config["connections"]["ssh"]
    driver = HostHardwareDriver(
        host=cfg["host"],
        user=cfg["user"],
        key_path=os.path.expanduser(cfg["key_path"]),
        port=cfg.get("port", 22),
    )
    driver.connect()
    yield driver
    driver.close()


