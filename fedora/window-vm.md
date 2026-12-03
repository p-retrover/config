# Enabling Copy-Paste (Clipboard Sharing) in Windows VM (QEMU/KVM)

This guide documents how to set up bidirectional clipboard sharing (text and images) between a Linux host and a Windows guest VM running on QEMU/KVM (`virt-manager`).

---

## 1. Host / VM Hardware Configuration (`virt-manager`)

Before configuring Windows, verify that the virtual hardware required for SPICE clipboard communication is attached to the VM (the VM must be **shut down** to modify hardware):

1. **Display**: Set to **Spice server** (not VNC).
2. **Channel (`com.redhat.spice.0`)**:
   * Click **Add Hardware** -> **Channel**.
   * Set **Device Type** to **Spice agent (`spicevmc`)**.
   * Set **Name** to `com.redhat.spice.0` (auto-filled by default).
3. **Video**: Use **QXL** or **Virtio**.

---

## 2. Windows Guest Setup

The Windows guest requires both the **VirtIO Serial (`vioserial`) driver** (to communicate over the `spicevmc` channel) and the **SPICE VDAgent** service. Both are included in the official `RedHat.VirtIO` package.

### Install VirtIO Guest Tools via `winget`

Open **PowerShell (Administrator)** inside the Windows VM and run:

```powershell
winget install --id RedHat.VirtIO -e
```

Reboot the Windows VM once installation finishes:

```powershell
Restart-Computer
```

*(Note: Avoid installing standalone `spice-guest-tools` alongside `RedHat.VirtIO`, as older `spice-agent` services can conflict with `vdservice`. If both exist, remove the old one in an elevated PowerShell prompt with `sc.exe delete spice-agent` and restart `vdservice`.)*

---

## 3. Verification & Troubleshooting

### Check Windows Services & Processes

Run in PowerShell inside Windows to confirm the SPICE daemon and user-session agent are active:

```powershell
# Verify the system service is Running
Get-Service -Name "vdservice"

# Verify the desktop session clipboard agent is active
Get-Process -Name "vdagent"
```

* **`vdservice`** (`SPICE VDAgent`) should show `Status: Running`.
* **`vdagent.exe`** must be running in the active user session for clipboard events to sync.

### Wayland Host Caveat (Linux)

If `vdservice` and `vdagent` are both running in Windows, yet copy-paste fails on a Linux host using **Wayland** (GNOME, KDE, Ubuntu, Fedora), `virt-manager`'s built-in console viewer may drop clipboard sync. Connect via `virt-viewer` instead:

```bash
# List available VMs
virsh list --all

# Launch VM with reliable Wayland/SPICE clipboard support
virt-viewer --connect qemu:///system <vm-name>
```

### Limitations

* **Supported:** Plain text, rich text, and copied images.
* **Not Supported:** Drag-and-drop or copy-pasting files directly between Linux file managers and Windows Explorer (use `virtiofs`, SPICE WebDAV, or SMB/Samba shares for file transfers).
