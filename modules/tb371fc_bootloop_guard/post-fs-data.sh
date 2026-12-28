#!/system/bin/sh
COUNT_FILE="/data/adb/.bootloop_guard_count"
LOG_FILE="/data/adb/bootloop_guard.log"
COUNT=0
[ -f "$COUNT_FILE" ] && COUNT=$(cat "$COUNT_FILE" 2>/dev/null)
case "$COUNT" in
  ''|*[!0-9]*) COUNT=0 ;;
esac
COUNT=$((COUNT + 1))
echo "$COUNT" > "$COUNT_FILE"
sync

hard_reboot() {
  timeout 5 sync 2>/dev/null || sync
  /system/bin/reboot &
  sleep 10
  # Fallback if device_shutdown() hangs on a kernel lock (e.g. ath11k rtnl_lock)
  echo 1 > /proc/sys/kernel/sysrq 2>/dev/null
  echo s > /proc/sysrq-trigger 2>/dev/null
  sleep 1
  echo u > /proc/sysrq-trigger 2>/dev/null
  sleep 1
  echo b > /proc/sysrq-trigger 2>/dev/null
}

if [ "$COUNT" -ge 3 ]; then
  echo "$(date) triggered: disabling all other modules (count=$COUNT)" >> "$LOG_FILE"
  for m in /data/adb/modules/*; do
    [ -d "$m" ] || continue
    [ "$(basename "$m")" = "tb371fc_bootloop_guard" ] && continue
    touch "$m/disable"
  done
  echo 0 > "$COUNT_FILE"
  hard_reboot
  exit 0
fi

# Boot-hang watchdog: if sys.boot_completed is not 1 within 180s (e.g. system_server Watchdog loop),
# force a reboot (with sysrq-b fallback) so bootloop_guard can recover instead of draining battery.
(
  i=0
  while [ "$i" -lt 90 ]; do
    [ "$(getprop sys.boot_completed)" = "1" ] && exit 0
    sleep 2
    i=$((i + 1))
  done
  if [ "$(getprop sys.boot_completed)" != "1" ]; then
    echo "$(date) boot-hang timeout 180s (count=$COUNT): forcing reboot" >> "$LOG_FILE"
    hard_reboot
  fi
) </dev/null >/dev/null 2>&1 &
