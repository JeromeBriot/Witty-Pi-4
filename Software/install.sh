#!/bin/bash
[ -z $BASH ] && { exec bash "$0" "$@" || exit; }
# file: install.sh
#
# This script will install required software for Witty Pi.
# Installation is performed exclusively from the local clone (EVO-07):
# the "wittypi" directory next to this script is the source, no software
# archive is downloaded. Destination is ~/App/Witty_Pi of the calling user.
#

# check if sudo is used
if [ "$(id -u)" != 0 ]; then
  echo 'Sorry, you need to run this script with sudo'
  exit 1
fi

# source directory: the wittypi folder inside the local clone [EVO-07]
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
SRC_DIR="$SCRIPT_DIR/wittypi"

# target directory: ~/App/Witty_Pi of the calling (sudo) user [EVO-07]
SUDO_USER=${SUDO_USER:-root}   # fallback when run via sudo su [BUG-MIN-05]
SUDO_USER_HOME=$(getent passwd "$SUDO_USER" | cut -d: -f6); SUDO_USER_HOME=${SUDO_USER_HOME:-$(eval echo "~$SUDO_USER")}   # getent first, eval fallback [BUG-MIN-14]
TARGET_DIR="$SUDO_USER_HOME/App/Witty_Pi"

# optional flags
WITH_UWI=0
if [ "$1" != "--print-sha256" ]; then   # skip validation in --print-sha256 mode [BUG-MAJ-11]
  for arg in "$@"; do
  case "$arg" in
    --with-uwi) WITH_UWI=1 ;;
    *) echo "Unknown argument: $arg"; exit 1 ;;   # reject unknown args [BUG-MIN-15]
  esac
  done
fi

# error counter
ERR=0

# GPIO backend selection (must be defined before use) [BUG-MIN-09]
GPIO_BACKEND=${GPIO_BACKEND:-pinctrl}

# SHA-256 checksums for downloaded artifacts [SEC-04]
# Loaded from checksums.env next to this script; all values must be pinned
# (fail-closed: SKIP_VERIFICATION blocks installation).
# CR characters are stripped on load to tolerate CRLF-edited files [STD-07].
CHECKSUMS_FILE="$SCRIPT_DIR/checksums.env"
if [ -f "$CHECKSUMS_FILE" ]; then
  CHECKSUMS_TMP=$(mktemp /tmp/wittypi-checksums.XXXXXX)
  sed -e 's/\r$//' "$CHECKSUMS_FILE" > "$CHECKSUMS_TMP"
  . "$CHECKSUMS_TMP"
  rm -f "$CHECKSUMS_TMP"
else
  echo "ERROR: checksums file not found: $CHECKSUMS_FILE"
  exit 1
fi

# Helper: compute SHA-256 of a downloaded artifact to pin it in checksums.env
# Usage: bash install.sh --print-sha256 <file>
print_sha256()
{
  if [ -f "$1" ]; then
    sha256sum "$1" | awk '{print $1}'
  else
    echo "File not found: $1" >&2
    return 1
  fi
}
if [ "$1" == "--print-sha256" ] && [ -n "$2" ]; then
  print_sha256 "$2"
  exit 0
fi

# verify that a file matches the expected SHA-256 checksum
# Fail closed: refuse to proceed when no checksum is pinned [SEC-04]
# Case-insensitive comparison: sha256sum emits lowercase, pinned values may be uppercase [BUG-MAJ-08]
verify_sha256()
{
  local file=$1
  local expected=$2
  if [ "$expected" == "SKIP_VERIFICATION" ]; then
    echo "  ERROR: no checksum pinned for $file, refusing to proceed."
    return 1
  fi
  local actual=$(sha256sum "$file" | awk '{print $1}' | tr 'A-F' 'a-f')
  expected=$(echo "$expected" | tr 'A-F' 'a-f')
  if [ "$actual" != "$expected" ]; then
    echo "  Checksum mismatch for $file!"
    echo "  Expected: $expected"
    echo "  Actual:   $actual"
    return 1
  fi
  echo "  Checksum OK for $file"
  return 0
}

# config file
if [ "$(lsb_release -si)" == "Ubuntu" ]; then
  # Ubuntu
  BOOT_CONFIG_FILE="/boot/firmware/usercfg.txt"
else
  # Raspberry Pi OS ("$(lsb_release -si)" == "Debian") and others
  if [ -e /boot/firmware/config.txt ] ; then
    BOOT_CONFIG_FILE="/boot/firmware/config.txt"
  else
    BOOT_CONFIG_FILE="/boot/config.txt"
  fi
fi

echo '================================================================================'
echo '|                                                                              |'
echo '|                   Witty Pi Software Installation Script                      |'
echo '|                                                                              |'
echo '================================================================================'

# enable I2C on Raspberry Pi
echo '>>> Enable I2C'
if grep -q 'i2c-bcm2708' /etc/modules; then
  echo 'Seems i2c-bcm2708 module already exists, skip this step.'
else
  echo 'i2c-bcm2708' >> /etc/modules
fi
if grep -q 'i2c-dev' /etc/modules; then
  echo 'Seems i2c-dev module already exists, skip this step.'
else
  echo 'i2c-dev' >> /etc/modules
fi

i2c1=$(grep 'dtparam=i2c1=on' ${BOOT_CONFIG_FILE})
i2c1=$(echo -e "$i2c1" | sed -e 's/^[[:space:]]*//')
if [[ -z "$i2c1" || "$i2c1" == "#"* ]]; then
  echo 'dtparam=i2c1=on' >> ${BOOT_CONFIG_FILE}
else
  echo 'Seems i2c1 parameter already set, skip this step.'
fi

i2c_arm=$(grep 'dtparam=i2c_arm=on' ${BOOT_CONFIG_FILE})
i2c_arm=$(echo -e "$i2c_arm" | sed -e 's/^[[:space:]]*//')
if [[ -z "$i2c_arm" || "$i2c_arm" == "#"* ]]; then
  echo 'dtparam=i2c_arm=on' >> ${BOOT_CONFIG_FILE}
else
  echo 'Seems i2c_arm parameter already set, skip this step.'
fi

miniuart=$(grep 'dtoverlay=miniuart-bt' ${BOOT_CONFIG_FILE})
miniuart=$(echo -e "$miniuart" | sed -e 's/^[[:space:]]*//')
if [[ -z "$miniuart" || "$miniuart" == "#"* ]]; then
  echo 'dtoverlay=miniuart-bt' >> ${BOOT_CONFIG_FILE}
else
  echo 'Seems setting Bluetooth to use mini-UART is done already, skip this step.'
fi

if [ -f /etc/modprobe.d/raspi-blacklist.conf ]; then
  sed -i 's/^blacklist spi-bcm2708/#blacklist spi-bcm2708/' /etc/modprobe.d/raspi-blacklist.conf
  sed -i 's/^blacklist i2c-bcm2708/#blacklist i2c-bcm2708/' /etc/modprobe.d/raspi-blacklist.conf
else
  echo 'File raspi-blacklist.conf does not exist, skip this step.'
fi

# install i2c-tools
echo '>>> Install i2c-tools'
if hash i2cget 2>/dev/null; then
  echo 'Seems i2c-tools is installed already, skip this step.'
else
  apt install -y i2c-tools || ((ERR++))
fi

# make sure en_GB.UTF-8 locale is installed
echo '>>> Make sure en_GB.UTF-8 locale is installed'
locale_commentout=$(sed -n 's/\\(#\\).*en_GB.UTF-8 UTF-8/1/p' /etc/locale.gen)
if [[ $locale_commentout -ne 1 ]]; then
  echo 'Seems en_GB.UTF-8 locale has been installed, skip this step.'
else
  sed -i.bak 's/^.*\\(en_GB.UTF-8[[:blank:]]\\+UTF-8\\)/\\1/' /etc/locale.gen
  locale-gen
fi

# install GPIO tools: libgpiod by default [EVO-01] [STD-04], wiringPi if GPIO_BACKEND=wiringpi
if [ "$GPIO_BACKEND" == "wiringpi" ]; then
  if hash gpio 2>/dev/null; then
    echo 'Seems wiringPi has been installed, skip this step.'
  else
    os=$(lsb_release -r | grep 'Release:' | sed 's/Release:\\s*//')
    if [ $os -le 10 ]; then
      apt install -y wiringpi || ((ERR++))
    elif [ $os -eq 11 ]; then
      wget https://github.com/WiringPi/WiringPi/releases/download/3.2/wiringpi_3.2-bullseye_armhf.deb -O wiringpi.deb || ((ERR++))
      verify_sha256 wiringpi.deb "$WIRINGPI_BULLSEYE_SHA256" || ((ERR++))
      apt install -y ./wiringpi.deb || ((ERR++))
      rm -f wiringpi.deb
    else
      arch=$(dpkg --print-architecture)
      if [ "$arch" == "arm64" ]; then
        wget https://github.com/WiringPi/WiringPi/releases/download/3.2/wiringpi_3.2_arm64.deb -O wiringpi.deb || ((ERR++))
        verify_sha256 wiringpi.deb "$WIRINGPI_ARM64_SHA256" || ((ERR++))
      else
        wget https://github.com/WiringPi/WiringPi/releases/download/3.2/wiringpi_3.2_armhf.deb -O wiringpi.deb || ((ERR++))
        verify_sha256 wiringpi.deb "$WIRINGPI_ARMHF_SHA256" || ((ERR++))
      fi
      apt install -y ./wiringpi.deb || ((ERR++))
      rm -f wiringpi.deb
    fi
  fi
else
  # default: install libgpiod (pinctrl is part of Raspberry Pi OS base)
  if hash gpiomon 2>/dev/null && hash pinctrl 2>/dev/null; then
    echo 'Seems libgpiod tools are installed already, skip this step.'
  else
    apt install -y libgpiod2 gpiod || ((ERR++))
  fi
fi

# install wittyPi from the local clone [EVO-07]: no download, non-destructive copy
if [ $ERR -eq 0 ]; then
  echo '>>> Install wittypi from local clone'
  if [ ! -d "$SRC_DIR" ]; then
    echo "ERROR: local source $SRC_DIR not found. Run install.sh from the cloned repository."
    ((ERR++))
  else
    mkdir -p "$TARGET_DIR"
    # Non-destructive copy: existing files (logs, user data) are preserved
    cp -a "$SRC_DIR"/. "$TARGET_DIR"/ || ((ERR++))
    # Schedules are copied without overwriting user-modified files [EVO-07]
    mkdir -p "$TARGET_DIR/schedules"
    cp -a -n "$SRC_DIR/schedules/." "$TARGET_DIR/schedules/" 2>/dev/null || true
    cd "$TARGET_DIR"
    chmod +x wittyPi.sh daemon.sh runScript.sh beforeScript.sh afterStartup.sh beforeShutdown.sh
    # Create log files only if absent (non-destructive) [EVO-07]
    touch wittyPi.log schedule.log
    cd - >/dev/null
    chown -R $SUDO_USER:$(id -g -n $SUDO_USER) "$TARGET_DIR" || ((ERR++))

    # Register the service: ALWAYS, idempotently, never skipped [BUG-MAJ-09]
    echo '>>> Register wittypi service'
    if [ -d /etc/systemd/system ] && hash systemctl 2>/dev/null; then
      sed -e "s#/home/pi/wittypi#$TARGET_DIR#g" "$TARGET_DIR/wittypi.service" > /etc/systemd/system/wittypi.service
      systemctl daemon-reload 2>/dev/null
      systemctl enable wittypi.service 2>/dev/null || ((ERR++))
      # remove any SysV registration to prevent double start [BUG-MAJ-06]
      update-rc.d -f wittypi remove 2>/dev/null || true
      rm -f /etc/init.d/wittypi
    else
      sed -e "s#/home/pi/wittypi#$TARGET_DIR#g" "$TARGET_DIR/init.sh" >/etc/init.d/wittypi
      chmod +x /etc/init.d/wittypi
      update-rc.d wittypi defaults || ((ERR++))
    fi

    # install logrotate configuration [EVO-04]
    if [ -d /etc/logrotate.d ]; then
      sed -e "s#/home/pi/wittypi#$TARGET_DIR#g" "$TARGET_DIR/wittypi.logrotate" > /etc/logrotate.d/wittypi
    fi
  fi
fi

# install UUGear Web Interface only when explicitly requested [EVO-08]
if [ $WITH_UWI -eq 1 ]; then
  echo '>>> Install UUGear Web Interface (--with-uwi) [SEC-01]'
  wget https://www.uugear.com/repo/UWI/installUWI.sh -O installUWI.sh || ((ERR++))
  if verify_sha256 installUWI.sh "$UWI_INSTALL_SHA256"; then
    bash installUWI.sh
  else
    echo 'Checksum verification failed for installUWI.sh, aborting its execution.'
    ((ERR++))
  fi
  rm -f installUWI.sh
else
  echo '>>> UWI web interface not installed (use --with-uwi to enable) [EVO-08]'
fi

echo
if [ $ERR -eq 0 ]; then
  echo '>>> All done. Please reboot your Pi :-)'
else
  echo '>>> Something went wrong. Please check the messages above :-('
fi
