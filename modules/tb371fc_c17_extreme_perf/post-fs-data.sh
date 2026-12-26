#!/system/bin/sh
MODDIR="${0%/*}"

# 1. Bind-mount unlocked software thermal-engine.conf (70/75/80C, keeps battery & 110C HW fuse)
SRC="$MODDIR/system/vendor/etc/thermal-engine.conf"
if [ -f "$SRC" ] && [ -f /vendor/etc/thermal-engine.conf ]; then
  chmod 0644 "$SRC"
  chcon u:object_r:vendor_configs_file:s0 "$SRC" 2>/dev/null || true
  mount -o bind "$SRC" /vendor/etc/thermal-engine.conf 2>/dev/null || true
fi

# 2. Overlay-mount /odm/etc/camera/fwk_config.json to skip missing OPPO ISendExtCamCmdService (fixes 10s scan stall)
OVL="$MODDIR/odm_cam_ovl"
if [ -f "$OVL/upper/fwk_config.json" ] && [ -d /odm/etc/camera ]; then
  mkdir -p "$OVL/work"
  chmod 0644 "$OVL/upper/fwk_config.json"
  chcon u:object_r:vendor_configs_file:s0 "$OVL/upper" "$OVL/upper/fwk_config.json" 2>/dev/null || true
  mount -t overlay overlay -o "lowerdir=/odm/etc/camera,upperdir=$OVL/upper,workdir=$OVL/work" /odm/etc/camera 2>/dev/null || true
fi

# 3. Dynamically patch & bind-mount Multimedia_Daemon_List.xml (disable audioBoostEnable & audioUadUxEnable)
MM_ORIG="/system_ext/etc/Multimedia_Daemon_List.xml"
MM_PATCH="$MODDIR/cache/Multimedia_Daemon_List.xml"
if [ -f "$MM_ORIG" ]; then
  mkdir -p "$MODDIR/cache"
  awk '
    /<name>(audioBoostEnable|audioUadUxEnable)<\/name>/ { print; flag=1; next }
    flag && /<attribute>true<\/attribute>/ { sub(/true/, "false"); flag=0 }
    { print }
  ' "$MM_ORIG" > "$MM_PATCH"
  chmod 0644 "$MM_PATCH"
  chcon u:object_r:system_file:s0 "$MM_PATCH" 2>/dev/null || true
  mount -o bind "$MM_PATCH" "$MM_ORIG" 2>/dev/null || true
fi
