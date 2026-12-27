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
  rm -rf "$OVL/work"
  mkdir -p "$OVL/work"
  chmod 0644 "$OVL/upper/fwk_config.json"
  chcon u:object_r:vendor_configs_file:s0 "$OVL/upper" "$OVL/upper/fwk_config.json" 2>/dev/null || true
  mount -t overlay overlay -o "lowerdir=/odm/etc/camera,upperdir=$OVL/upper,workdir=$OVL/work" /odm/etc/camera 2>/dev/null || true
fi
