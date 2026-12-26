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
fi
