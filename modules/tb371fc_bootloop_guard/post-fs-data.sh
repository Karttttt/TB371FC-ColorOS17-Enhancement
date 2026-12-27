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
if [ "$COUNT" -ge 3 ]; then
  echo "$(date) triggered: disabling all other modules (count=$COUNT)" >> "$LOG_FILE"
  for m in /data/adb/modules/*; do
    [ -d "$m" ] || continue
    [ "$(basename "$m")" = "tb371fc_bootloop_guard" ] && continue
    touch "$m/disable"
  done
  echo 0 > "$COUNT_FILE"
  sync
  /system/bin/reboot
  exit 0
fi

# Boot-hang watchdog: if sys.boot_completed is not 1 within 180s (e.g. system_server Watchdog loop),
# force a kernel reboot so bootloop_guard can recover within ~6 min instead of draining battery for hours.
(
  i=0
  while [ "$i" -lt 90 ]; do
    [ "$(getprop sys.boot_completed)" = "1" ] && exit 0
    sleep 2
    i=$((i + 1))
  done
  if [ "$(getprop sys.boot_completed)" != "1" ]; then
    echo "$(date) boot-hang timeout 180s (count=$COUNT): forcing reboot" >> "$LOG_FILE"
    sync
    /system/bin/reboot
  fi
) </dev/null >/dev/null 2>&1 &
