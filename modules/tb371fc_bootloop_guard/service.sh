#!/system/bin/sh
(
  while [ "$(getprop sys.boot_completed)" != "1" ]; do
    sleep 2
  done
  sleep 10
  echo 0 > /data/adb/.bootloop_guard_count
  sync
) </dev/null >/dev/null 2>&1 &
