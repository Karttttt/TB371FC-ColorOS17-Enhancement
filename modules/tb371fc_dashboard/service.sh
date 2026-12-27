#!/system/bin/sh
MODDIR="${0%/*}"
CTRL="$MODDIR/bin/ctrl.sh"
(
  while [ "$(getprop sys.boot_completed)" != "1" ]; do
    sleep 3
  done
  sleep 8
  # Apply saved FPS / charge guard once on boot
  if [ -f /data/adb/tb371fc_dashboard.conf ]; then
    . /data/adb/tb371fc_dashboard.conf 2>/dev/null || true
    [ -n "$FPS_MODE" ] && [ "$FPS_MODE" != "auto" ] && sh "$CTRL" set_fps "$FPS_MODE" >/dev/null 2>&1 || true
  fi
  # Lightweight 10s charge guard watcher (fast response when replugging charger)
  while true; do
    sh "$CTRL" guard_tick >/dev/null 2>&1 || true
    sleep 10
  done
) </dev/null >/dev/null 2>&1 &
