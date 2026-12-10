#!/bin/bash
# /etc/init.d/wittypi

### BEGIN INIT INFO
# Provides:          wittypi
# Required-Start:    $remote_fs $syslog
# Required-Stop:     $remote_fs $syslog
# Default-Start:     2 3 4 5
# Default-Stop:      0 1 6
# Short-Description: Witty Pi 4 initialize script
# Description:       This service is used to manage Witty Pi 4 service
### END INIT INFO

case "$1" in
    start)
        echo "Starting Witty Pi 4 Daemon..."
        /home/pi/wittypi/daemon.sh &
	sleep 1
	daemonPid=$(ps --ppid $! -o pid=)
	echo $daemonPid > /var/run/wittypi_daemon.pid
        ;;
    stop)
        echo "Stopping Witty Pi 4 Daemon..."
	daemonPid=$(cat /var/run/wittypi_daemon.pid 2>/dev/null)
	if [ -z "$daemonPid" ]; then
	  echo "No PID file found, daemon may not be running."
	  exit 0
	fi
	# validate that the PID belongs to our daemon [BUG-MAJ-04]
	if [ -r "/proc/$daemonPid/cmdline" ] && grep -q "daemon.sh" "/proc/$daemonPid/cmdline" 2>/dev/null; then
	  # graceful stop: SIGTERM first, then SIGKILL after timeout
	  kill -TERM $daemonPid 2>/dev/null
	  for i in $(seq 1 10); do
	    if ! kill -0 $daemonPid 2>/dev/null; then
	      break
	    fi
	    sleep 1
	  done
	  if kill -0 $daemonPid 2>/dev/null; then
	    echo "Daemon did not stop gracefully, forcing kill..."
	    kill -9 $daemonPid 2>/dev/null
	  fi
	  # clean up orphaned runScript.sh processes
	  pkill -f "runScript.sh" 2>/dev/null
	else
	  echo "PID $daemonPid is not a valid wittypi daemon process, skipping."
	fi
	rm -f /var/run/wittypi_daemon.pid
        ;;
    *)
        echo "Usage: /etc/init.d/wittypi start|stop"
        exit 1
        ;;
esac

exit 0
