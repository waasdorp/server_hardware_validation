# server_hardware_validation
Pytest framework for validating server hardware
Here is a complete, copy-pasteable README.md tailored to your exact project architecture, driver layers, YAML schema, and pytest commands.
https://share.google/aimode/sE7gUVaW1dez9sfQi 
markdown
# Server Hardware Validation Harness

An automated `pytest`-based hardware validation framework for testing server infrastructure across mixed vendors (Dell, HPE, Supermicro, OpenBMC) and management protocols (**IPMI** and **Redfish**).

---

## Architecture Overview

The harness follows a three-layer architecture that separates test assertions from hardware communication protocols:

1. **Configuration Layer (`configs/`).** Per-server YAML files defining BMC/SSH connection details and expected hardware baselines.
2. **Driver Layer (`src/server_drivers/`).** Protocol-specific wrappers that normalize IPMI (`ipmitool`), Redfish (HTTPS REST), and Linux OS (`ssh`) outputs into standard Python data structures.
3. **Test & Fixture Layer (`tests/`).** Separated into **Out-of-Band (`oob/`)** and **In-Band (`inband/`)** suites with automatic failure log collection.

### Directory Structure

```text
server_hw_validation/
├── pyproject.toml                   # Pytest path config (pythonpath = ["src"]) and markers
├── requirements.txt                 # Python dependencies
├── configs/
│   ├── sut_template.yaml            # Master YAML schema blueprint
│   ├── legacy_node.yaml             # Example server using protocol: "ipmi"
│   └── modern_gpu_node.yaml         # Example server using protocol: "redfish"
├── src/
│   └── server_drivers/
│       ├── __init__.py
│       ├── base_bmc.py              # BaseBMCDriver interface & SensorReading dataclass
│       ├── ipmi_driver.py           # IPMI implementation via ipmitool
│       ├── redfish_driver.py        # Multi-vendor Redfish implementation with URI discovery
│       └── pcie_gpu_driver.py       # In-band SSH driver (lspci, nvidia-smi, dmesg)
├── tests/
│   ├── conftest.py                  # Root fixtures (--config, sut_config, bmc) & failure hooks
│   ├── oob/
│   │   └── test_bmc_health.py       # Out-of-band power, SEL, thermal, fan, and PSU checks
│   └── inband/
│       ├── conftest.py              # Local fixture: host_hw (requires server powered on)
│       └── test_pcie_gpu.py         # In-band PCIe link speed/width & GPU health validation
└── artifacts/                       # Auto-generated diagnostic dumps on test failure (gitignored)
```

---

## Setup & Installation

### 1. Prerequisites
* Python 3.10+
* `ipmitool` installed on the test runner host (required for servers configured with `protocol: "ipmi"`)
* Passwordless SSH key access to the target server OS (required for `tests/inband/`)

### 2. Install Python Dependencies
Create and activate a virtual environment, then install the required packages:

```bash
python -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Verify Test Discovery
Run a dry-run collection check to confirm `pytest` resolves `src/server_drivers` and discovers all tests without connecting to hardware:

```bash
pytest --collect-only
```

---

## Configuration (`configs/`)

Copy `configs/sut_template.yaml` to create a profile for each System Under Test (SUT):

```yaml
sut_metadata:
  hostname: "gpu-node-01"
  vendor: "Supermicro"

connections:
  bmc:
    protocol: "redfish"            # "redfish" or "ipmi"
    host: "10.10.20.101"
    user: "admin"
    password: "password"
    interface: "lanplus"           # Used only when protocol is "ipmi"
  ssh:
    host: "10.10.30.101"
    user: "root"
    key_path: "~/.ssh/id_ed25519"
    port: 22

expected_hardware:
  bmc:
    power_state: "on"
    forbidden_sel_keywords: ["Uncorrectable", "Critical", "Fatal"]
    sensors:
      max_inlet_temp_c: 35.0
      max_any_temp_c: 85.0
      min_fan_rpm: 1500
      expected_psu_count: 2

  pcie_devices:
    - name: "NVIDIA GPU"
      vendor_device_id: "10de:"
      expected_count: 4
      expected_speed: "16GT/s"
      expected_width: "x16"

  gpus:
    expected_count: 4
    expected_model: "NVIDIA H100"
    min_vram_mib: 80000
    max_idle_temp_c: 55
```

---

## Running Tests

Pass the target server's YAML file using the `--config` CLI option:

* **Run the full validation suite (OOB + In-Band):**
  ```bash
  pytest --config configs/modern_gpu_node.yaml
  ```

* **Run only Out-of-Band BMC tests (works even if OS is down):**
  ```bash
  pytest tests/oob --config configs/legacy_node.yaml
  ```

* **Run only In-Band OS/PCIe/GPU tests:**
  ```bash
  pytest tests/inband --config configs/modern_gpu_node.yaml
  ```

* **Run standard validation while skipping reboots:**
  ```bash
  pytest -m "not power_cycle" --config configs/modern_gpu_node.yaml
  ```
  
* **Run only the warm and cold reboot stress tests 50 times:**
  ```bash
  pytest -m power_cycle --config configs/modern_gpu_node.yaml --cycles 50
  ```

> **Note:** Do not run `pytest-xdist` (`-n auto`) against the same physical server, as concurrent hardware queries or power actions can collide.

---

## Fixture Hierarchy & Failure Artifacts

* **`sut_config` (`session` scope, `tests/conftest.py`).** Loads the target YAML configuration file once per test run.
* **`bmc` (`session` scope, `tests/conftest.py`).** Factory fixture that instantiates either `IPMIDriver` or `RedfishDriver` based on `connections.bmc.protocol`.
* **`host_hw` (`module` scope, `tests/inband/conftest.py`).** Verifies `bmc.get_power_state() == "on"` before opening an SSH session to the host OS.

### Automatic Failure Log Collection
Whenever any test fails during setup or execution, `pytest_runtest_makereport` automatically saves a diagnostic snapshot under `artifacts/<hostname>_<timestamp>_<test_name>/`:
* `bmc_sel.log` — Full BMC System Event Log entries
* `bmc_sensors.log` — Thermal, fan, and PSU sensor readings at the moment of failure
* `dmesg.log` — Last 300 lines of the host Linux kernel buffer (in-band failures)
* `lspci_vvv.log` — Detailed PCIe link status and capabilities (in-band failures)
* `nvidia_smi_q.log` — GPU thermal, clock, and ECC error counters (in-band failures)
