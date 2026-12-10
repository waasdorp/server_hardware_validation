# src/server_drivers/pcie_gpu_driver.py
import time
import json
import re
import paramiko
from typing import List, Dict, Any
import socket

class HostHardwareDriver:
    def __init__(self, host: str, user: str, key_path: str, port: int = 22):
        self.host = host
        self.user = user
        self.key_path = key_path
        self.port = port
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    def connect(self) -> None:
        self.client.connect(
            hostname=self.host,
            port=self.port,
            username=self.user,
            key_filename=self.key_path,
            timeout=15,
        )

    def close(self) -> None:
        self.client.close()

    def run_cmd(self, command: str) -> str:
        _, stdout, stderr = self.client.exec_command(command)
        exit_code = stdout.channel.recv_exit_status()
        out = stdout.read().decode("utf-8").strip()
        err = stderr.read().decode("utf-8").strip()
        if exit_code != 0:
            raise RuntimeError(f"SSH command failed [{command}]: {err}")
        return out

    def get_pcie_devices(self, vendor_device_filter: str) -> List[Dict[str, str]]:
        # Find matching BDFs (Bus:Device.Function) using lspci -nn
        raw_list = self.run_cmd(f"lspci -nn | grep -i '{vendor_device_filter}' || true")
        if not raw_list:
            return []

        devices = []
        for line in raw_list.splitlines():
            bdf = line.split()[0]
            # Query verbose capabilities for LnkSta (Link Status)
            vvv_out = self.run_cmd(f"lspci -vvv -s {bdf}")
            lnk_match = re.search(r"LnkSta:\s+Speed\s+([^,]+),\s+Width\s+(x\d+)", vvv_out)
            speed = lnk_match.group(1).strip() if lnk_match else "Unknown"
            width = lnk_match.group(2).strip() if lnk_match else "Unknown"

            devices.append({
                "bdf": bdf,
                "description": line,
                "speed": speed,
                "width": width,
            })
        return devices

    # Add to your SSH driver class in src/server_drivers/pcie_gpu_driver.py
    def get_boot_id(self) -> str:
        """Returns the unique Linux kernel boot UUID generated at each boot."""
        return self._run("cat /proc/sys/kernel/random/boot_id").strip()

    def wait_for_reboot(self, previous_boot_id: str, timeout_sec: int = 600, poll_interval: int = 10) -> str:
        """Waits until SSH is reachable AND the kernel boot_id has changed."""
        deadline = time.time() + timeout_sec
        # Brief initial pause so we don't catch the host right before it drops network
        time.sleep(15)

        while time.time() < deadline:
            try:
                # Re-establish SSH connection if Paramiko/Fabric dropped during reboot
                self.reconnect()
                current_boot_id = self.get_boot_id()
                if current_boot_id and current_boot_id != previous_boot_id:
                    return current_boot_id
            except Exception:
                pass
            time.sleep(poll_interval)

        raise TimeoutError(
            f"Host did not complete reboot with a new boot_id within {timeout_sec}s."
        )
       
    def trigger_os_reboot(self) -> None:
        """Initiate an in-band warm OS reboot and close the stale SSH session."""
        try:
            self.client.exec_command("nohup bash -c 'sleep 2 && reboot' >/dev/null 2>&1 &")
        finally:
            self.close()

    def wait_for_ssh_up(self, boot_timeout: int = 300, poll_interval: int = 10) -> None:
        """Wait for the server to finish POST/OS boot and accept new SSH connections."""
        deadline = time.time() + boot_timeout
        while time.time() < deadline:
            try:
                with socket.create_connection((self.host, self.port), timeout=5):
                    # TCP port 22 is open; reconnect Paramiko client
                    self.client = paramiko.SSHClient()
                    self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                    self.connect()
                    return
            except (OSError, paramiko.SSHException):
                time.sleep(poll_interval)
        raise TimeoutError(f"Host {self.host} did not come back online via SSH within {boot_timeout}s")
        

    def get_nvidia_gpus(self) -> List[Dict[str, Any]]:
        query = (
            "index,name,pci.bus_id,memory.total,temperature.gpu,"
            "ecc.errors.uncorrected.volatile.total,vbios_version,inforom.img"
        )
        raw = self.run_cmd(f"nvidia-smi --query-gpu={query} --format=csv,noheader,nounits")
        gpus = []
        for line in raw.splitlines():
            parts = [p.strip() for p in line.split(",")]
            gpus.append({
                "index": int(parts[0]),
                "name": parts[1],
                "bus_id": parts[2],
                "vram_mib": int(parts[3]),
                "temp_c": int(parts[4]),
                "uncorrected_ecc": int(parts[5]) if parts[5].isdigit() else 0,
                "vbios_version": parts[6],
                "inforom_version": parts[7],
            })
        return gpus

    # Add to src/server_drivers/pcie_gpu_driver.py
    def get_cpu_info(self) -> Dict[str, Any]:
        """Parses lscpu -J for socket count, total logical cores, and model name."""
        raw = self._run("lscpu -J")
        data = json.loads(raw)
        fields = {item["field"].rstrip(":"): item["data"] for item in data.get("lscpu", [])}

        sockets = int(fields.get("Socket(s)", 0))
        cores_per_socket = int(fields.get("Core(s) per socket", 0))
        threads_per_core = int(fields.get("Thread(s) per core", 1))
        total_logical_cpus = int(fields.get("CPU(s)", 0))

        return {
            "model_name": fields.get("Model name", "Unknown"),
            "sockets": sockets,
            "physical_cores": sockets * cores_per_socket,
            "logical_cpus": total_logical_cpus,
            "threads_per_core": threads_per_core,
            "numa_nodes": int(fields.get("NUMA node(s)", 0)),
        }

    def get_memory_info(self) -> Dict[str, Any]:
        """Reads total usable memory from /proc/meminfo and checks kernel logs for MCE/EDAC errors."""
        meminfo = self._run("cat /proc/meminfo")
        match = re.search(r"MemTotal:\s+(\d+)\s+kB", meminfo)
        total_kb = int(match.group(1)) if match else 0
        total_gb = round(total_kb / (1024 ** 2), 2)

        # Check kernel ring buffer for Uncorrected Hardware/Memory errors (MCE / EDAC)
        dmesg_errors = self._run(
            "dmesg -T 2>/dev/null | grep -iE 'Hardware Error|Machine check events|EDAC.*UE' || true"
        )
        mce_lines = [line for line in dmesg_errors.splitlines() if line.strip()]

        return {
            "total_gb": total_gb,
            "uncorrected_errors": mce_lines,
        }
