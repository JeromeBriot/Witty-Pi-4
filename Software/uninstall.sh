#!/bin/bash
[ -z $BASH ] && { exec bash "$0" "$@" || exit; }
# file: uninstall.sh
#
# Clean and idempotent uninstall of Witty Pi [EVO-09].
# Stops and disables the service, removes deployed unit/logrotate/init files,
# removes the installation directory (logs optionally preserved), then lists
# the elements intentionally left in place for manual removal.
#

# check if sudo is used
if [ "$(id -u)" != 0 ]; then
  echo 'Sorry, you need to run this script with sudo'
  exit 1
fi

SUDO_USER=${SUDO_USER:-root}
SUDO_USER_HOME=$(getent passwd "$SUDO_USER" | cut -d: -f6); SUDO_USER_HOME=${SUDO_USER_HOME:-$(eval echo "~$SUDO_USER")}   # getent first, eval fallback [BUG-MIN-14]
TARGET_DIR="$SUDO_USER_HOME/App/Witty_Pi"

KEEP_LOGS=0
for arg in "$@"; do
  case "$arg" in
    --keep-logs) KEEP_LOGS=1 ;;
    *) echo "Unknown argument: $arg"; exit 1 ;;   # reject unknown args [BUG-MIN-15]
  esac
done

ERR=0

echo '================================================================================'
echo '|                                                                              |'
echo '|                  Witty Pi Software Uninstallation Script                     |'
echo '|                                                                              |'
echo '================================================================================'

# stop and disable the service (idempotent) [EVO-09]
echo '>>> Stop and disable wittypi service'
if hash systemctl 2>/dev/null && [ -f /etc/systemd/system/wittypi.service ]; then
  systemctl stop wittypi.service 2>/dev/null || true
  systemctl disable wittypi.service 2>/dev/null || true
  rm -f /etc/systemd/system/wittypi.service
  systemctl daemon-reload 2>/dev/null || true
  echo 'systemd unit removed.'
fi
if [ -f /etc/init.d/wittypi ]; then
  /etc/init.d/wittypi stop 2>/dev/null || true
  update-rc.d -f wittypi remove 2>/dev/null || true
  rm -f /etc/init.d/wittypi
  echo 'SysV init script removed.'
fi

# remove logrotate configuration [EVO-09]
if [ -f /etc/logrotate.d/wittypi ]; then
  rm -f /etc/logrotate.d/wittypi
  echo 'logrotate configuration removed.'
fi

# remove the installation directory, with confirmation [EVO-09]
if [ -d "$TARGET_DIR" ]; then
  if [ $KEEP_LOGS -eq 1 ]; then
    echo ">>> Preserving logs (--keep-logs): wittyPi.log, schedule.log"
    BACKUP_DIR="$SUDO_USER_HOME/App/Witty_Pi_logs_backup_$(date +%Y%m%d_%H%M%S)"
    mkdir -p "$BACKUP_DIR"
    cp -a "$TARGET_DIR/wittyPi.log" "$TARGET_DIR/schedule.log" "$BACKUP_DIR/" 2>/dev/null || true
    chown -R $SUDO_USER:$(id -g -n $SUDO_USER) "$BACKUP_DIR" 2>/dev/null || true
    echo "Logs saved to $BACKUP_DIR"
  fi
  read -p ">>> Remove installation directory $TARGET_DIR ? [y/N] " confirm
  if [ "$confirm" == "y" ] || [ "$confirm" == "Y" ]; then
    rm -rf "$TARGET_DIR"
    echo 'Installation directory removed.'
  else
    echo 'Installation directory kept.'
  fi
else
  echo 'Installation directory not found, nothing to remove.'
fi

# list elements intentionally NOT removed, for manual cleanup [EVO-09]
echo
echo '>>> The following elements were intentionally left in place:'
echo '    - apt packages installed (i2c-tools, libgpiod2, gpiod, optionally wiringpi)'
echo '    - I2C activation in boot config and /etc/modules'
echo '    - en_GB.UTF-8 locale generation'
echo '    - miniuart-bt overlay setting'
echo '    Remove them manually if needed.'
echo
echo '>>> Uninstall done.'
