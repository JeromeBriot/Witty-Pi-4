# Witty-Pi-4

Witty Pi is an add-on board that adds realtime clock and power management to your Raspberry Pi. It can define your Raspberry Pi’s ON/OFF sequence, and significantly reduce the energy usage. Witty Pi 4 is the fourth generation of Witty Pi and it has these hardware resources onboard:

*   Factory calibrated and temperature compensated realtime clock with ±2ppm accuracy.
*   Dedicated temperature sensor with 0.125 °C resolution.
*   On-board DC/DC converter that accepts up to 30V DC.
*   AVR 8-bit microcontroller (MCU) with 8 KB programmable flash.

![](https://user-images.githubusercontent.com/6317566/174240816-01f8ac49-55d1-486a-bfef-b6471371125b.png)

Witty Pi 4 supports all Raspberry Pi models with 40-pin header, including A+, B+, 2B, Zero, Zero W, Zero 2 W, 3B, 3B+ and 4B.

### **References:**

*   [Witty Pi 4 Product Page](https://www.uugear.com/product/witty-pi-4/)
*   [Witty Pi 4 User Manual](https://www.uugear.com/doc/WittyPi4_UserManual.pdf)

---

## About this repository

This repository is a **fork** of the original [uugear/Witty-Pi-4](https://github.com/uugear/Witty-Pi-4) project. It keeps the original hardware documentation and firmware workflow, and adds a thoroughly reviewed and corrected version of the companion software (the shell scripts that run on the Raspberry Pi).

---

## Installation

On your Raspberry Pi, clone this repository, make the installer and uninstaller executable, then run the installer with root privileges:

```bash
git clone https://github.com/JeromeBriot/Witty-Pi-4.git
cd Witty-Pi-4/Software
chmod +x install.sh uninstall.sh
sudo ./install.sh
```

The software is installed into `~/App/Witty_Pi` — the `~/App` and `Witty_Pi` directories are created automatically if they do not exist. The `wittypi` service is registered (systemd, or SysV as fallback) and started automatically. To also install the optional Web UI (UWI), pass `--with-uwi`:

```bash
sudo ./install.sh --with-uwi
```

To update later, pull the latest changes and re-run the installer (it is idempotent):

```bash
git pull
sudo ./install.sh
```

To remove the software completely, run the uninstaller from the same directory:

```bash
sudo ./uninstall.sh
```

---

## What is different from the original repository

The software in `Software/wittypi/` has been audited and fixed through several review passes, then validated on real hardware (Raspberry Pi OS "trixie", libgpiod 2.x). Below is a summary of the main corrections and improvements, grouped by theme.

### Reliability fixes (bugs that could break the board's behavior)

*   **GPIO wait no longer misfires.** The daemon's wait for the shutdown button previously called `gpiomon` without the required `gpiochip` argument, so it returned immediately and the Pi shut itself down right after boot. The call now supports both libgpiod 1.x and 2.x, and uses `--num-events=1` on libgpiod 2.x so the button press is actually detected.
*   **Power actually cuts off after shutdown.** The `pinctrl` commands used to set GPIO direction and level (`out`/`in`, `high`/`low`) were invalid; the correct forms are now `op`/`ip` and `op dh`/`op dl`. As a result, the `SYS_UP` pulse on GPIO-17 is really emitted and the Witty Pi cuts power after the configured delay.
*   **Stopping the service no longer powers off the Pi.** `systemctl stop wittypi` used to trigger the full shutdown sequence (because of the SIGTERM handler). The handler now exits gracefully and releases the lock, so the service can be stopped and `wittyPi.sh` can be used without shutting down the machine.
*   **I2C errors are propagated.** Read/write failures on the I2C bus (RTC, temperature sensor) are now returned and logged instead of being silently ignored, with fallback values so the daemon keeps running in a safe state.
*   **RTC alarm scheduling across month boundaries** now anchors on the cycle start month and rolls over correctly in both directions, instead of relying on a fragile date heuristic.
*   **No more infinite loop** in `runScript.sh`, and **LM75B temperature thresholds** are written as proper 16-bit I2C words with read-back verification.

### Installation and deployment improvements

*   **Local installation by default.** `install.sh` now installs from the cloned repository into `~/App/Witty_Pi` instead of downloading the original (unpatched) scripts from the UUGear server. Updates are done with `git pull` followed by re-running `install.sh`.
*   **Idempotent and never skipped.** Service registration (systemd, or SysV as fallback) and logrotate configuration are always executed, even on reinstall — previously the installer could silently skip them.
*   **Reinstall-safe copy.** Files are copied into the target directory root (no nested `wittypi/wittypi` folder on update), and user-modified logs/schedules are preserved.
*   **Optional Web UI (UWI).** UWI is no longer installed by default; pass `--with-uwi` to `install.sh` to enable it (checksum verification still applies).
*   **Uninstall script.** `uninstall.sh` cleanly removes the service, logrotate entry, and installation directory (logs can be kept with `--keep-logs`).
*   **Checksum handling.** Downloaded artifacts (WiringPi, UWI installer) are verified against SHA-256 hashes stored in `checksums.env` (fail-closed: installation aborts if the file is missing or a hash mismatches). Hash comparison is now case-insensitive, and `--print-sha256 <file>` helps compute hashes to pin.

### Usability and safety improvements

*   **Single-instance lock.** A lock file prevents two daemons or two `wittyPi.sh` sessions from running at the same time, with recovery from a stale lock.
*   **`wittyPi.sh` manages the service automatically.** It stops the daemon before taking the lock and restarts it on exit, so the interactive tool works without manual `systemctl` commands.
*   **Dry-run mode.** `runScript.sh` accepts a `dryrun` argument that logs what would be scheduled without writing to the RTC.
*   **Input validation.** Schedule files are parsed tolerantly (CRLF stripped, values validated), non-numeric input is rejected, and unknown command-line arguments cause an explicit error instead of being ignored.
*   **Encoding guard.** `check-encoding.sh` rejects any unexpected carriage return in the project files, preventing CRLF regressions.
*   **Absolute paths for privileged commands.** `shutdown`, `i2cget`, `i2cset`, `i2cdetect` are resolved via `command -v` at load time, reducing the risk of PATH-related issues when running as root.

---

## About

The review, corrections, and improvements to the companion software in this fork were carried out with **Mistral Vibe**, the coding agent from [Mistral AI](https://mistral.ai), powered by the **Mistral Large 4** model (`mistral-large-4-0`).

Tools and references used during this work:

*   [Mistral Vibe](https://mistral.ai) / Mistral Large 4 (`mistral-large-4-0`) — AI coding agent used for code analysis, patching, and review, running as an extension in [Visual Studio Code](https://code.visualstudio.com/) (version 1.30.0).
*   `bash`, `shellcheck`-style manual review, `git` — for script auditing and version control.
*   `pinctrl` / `gpiomon` (libgpiod 1.x and 2.x), `i2cget` / `i2cset` — for on-device validation on Raspberry Pi OS "trixie".
*   [ATtinyCore (V1.5.2)](https://github.com/SpenceKonde/ATTinyCore) — Arduino core for the Witty Pi 4 firmware (unchanged from the original repository).
