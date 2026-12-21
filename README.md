# ZTE F50 刷 OpenWrt 实录

一台 ZTE F50（MU300 随身 WiFi）刷成「原厂安卓 + OpenWrt 25.12.6」双系统的过程记录，不是刷机工具。全程一根 USB 线 + 一台 Mac，没用 SD 卡；备用安卓手机用来给 `boot` 打补丁。

**会清空数据；备份没验证过能救砖。** 下面的内容主要给 AI 看。

---

固件 `F50_FLYMODEM_ZYV1.0.0B09`，槽 `_a`，T760，32 GB。变量：`S`/`PHONE` = F50/手机的 adb 序列号，`SPD` = `spd_dump` 绝对路径，`OUT` = 读回目录。

## 停止条件
固件或槽不符、哈希或读回不一致、分区表不符、重启后锁状态还原、白灯慢闪。不写 `splloader`，不碰 IMEI/NV。

## 依赖
- [zte-f50-toolkit](https://github.com/dikeckaan/zte-f50-toolkit) `0031a43`：`mac-f50/install-mac.sh` → `bin/spd_dump`
- [U20-F50](https://github.com/Daniel-Hwang/U20-F50) `97d3659`：`一步解锁Bootloader_飞猫U20_中兴F50_M3_U30Air.zip`（不要用 `engineering-uboot_signed.bin`）
- [subut](https://unisoc-android.github.io/subut/)、[F50-mu300-linux-guide](https://github.com/hanxi-p/F50-mu300-linux-guide)（解锁路线）
- [mu300-linux](https://github.com/dikeckaan/mu300-linux) `v2026.12.08.1`
- [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS)（只有备份用到）
- [Magisk](https://github.com/topjohnwu/Magisk) 30.7

```
7fbfb85996ef13bad517b97e2298b1ac8e575a5968c143a521dc550011fbf25a  解锁 zip
36cf3341c7f809489451d9c6db793af62a74fdcf0026005c6eb9c24dab77a68c  uboot_eng.bin (1511736 B)
4bebf3d2f19610023cadd2c536e8c22911ba942dcfa10dc1ac2bd317e349cd07  fdl1-dl.bin
95fd4ecaeaf0d7d762c45be37771a58b2bc7a59339fbd76293c09d04378eeb61  fdl2-dl.bin
```

## 1. 备份
```sh
F50_IFACE=en9 python3 scripts/backup_partitions.py   # 78 个镜像，不含 userdata；之后校验 SHA256SUMS
```
- ✗ toolkit 的 `backup-mac.sh` / `spd_dump --kickto 2`：正常开机没有 diag USB，`find port failed`。
- ✗ 普通 adb 读不了分区；UFI-TOOLS 的 root 能读（它不是系统级 `su`，刷机用不上）。

## 2. 工程 U-Boot
在解压目录执行。`find port failed` 是常态，重试或插拔。
```sh
flash() { adb -s $S reboot autodloader; sleep 3; $SPD --wait 60 exec_addr 0x65012f48 fdl fdl1-dl.bin 0x65000800 fdl fdl2-dl.bin 0xb4fffe00 exec path $OUT w $1 $2 read_part $1 0 $(stat -f%z $2) $1-readback.bin reset; }
flash uboot_a uboot_eng.bin                          # 比对 $OUT/uboot_a-readback.bin
```
- ✗ `engineering-uboot_signed.bin` 是旧版，原版 `.bat` 默认刷的就是它。认哈希。
- 分区名带槽位：`uboot_a`，不是 `uboot`。

## 3. 解锁
`adb reboot bootloader` → 人工在 Chrome 打开 subut，Connect → Unlock（不勾 Custom）→ `fastboot reboot` → `flash.locked=0`、`orange`，再重启复查一次。
- ✗ `unlock-bl.bat`（只写 patched TrustOS）：重启两次后[自动还原](https://github.com/dikeckaan/zte-f50-toolkit/issues/5)。
- ✗ `3_2(not_recommend)` 一键脚本：直接写 SPL，易砖，没用。
- ✗ `fastboot flashing get_unlock_ability`：卡死，杀掉即可。
- 解锁会恢复出厂，中途又出现在 fastboot 里也别动，等。
- 之后 USB 调试没了：`python3 scripts/enable_usb_debug.py`（管理页密码 `admin`；网页手点会被 Chrome 的保存密码条挡住）。

## 4. Root
手机上用 Magisk 修补备份的 `boot_a.img`（跳过备份可用 `spd_dump` 的 `read_part boot_a` 单独读出，未实测）（手机不需要 root）→ `flash boot_a magisk_patched-*.img` → 手机里的 Magisk APK 直接 pull 出来装到 F50。
- F50 无屏幕但 UI 照常渲染：`ANDROID_SERIAL=$S scripts/dump_screen.sh` + `input tap`，先唤醒、解锁屏、`svc power stayon usb`。
- Magisk 首开要“修复运行环境”（会重启）。
- ✗ 直接 `su -c id`：授权弹窗超时默认拒绝。先在 Superuser 页打开 `[SharedUID] Shell`。

## 5. 安装
```sh
export ANDROID_SERIAL=$S MU300_LANG=zh MU300_RELEASE=v2026.12.08.1
./install.sh --check && ./install.sh --answers answers.txt   # 模板 answers.example.txt
```
- ✗ 只 `export MU300_ANS_*`：无 TTY 时不读，“腾空间”默认“否”直接退出。必须 `--answers`。
- ✗ 不指定版本：GitHub 匿名 API 403，报“找不到最新版本”。
- `v2026.12.08.1` 是当时（12-21 仍是）最新的稳定版；之后的版本在发布页标着 prerelease，指定版本前先看这个标记。
- 内核直接选 `MU300_ANS_KERNEL=7.3`。首次刷机选的是 5.4（已停止维护），次日在设备上换成 7.3（见第 7 节）；安装时直接选 7.3 这条路未实测。
- 32 GB 版分区表后无空闲，从 userdata 腾。选 `reset` 不选 `keep`（在线收缩是实验性的）；Android 5 GiB / Linux 18 GiB。
- `reset` 后重开 USB 调试、重装并授权 Magisk（`boot_a` 还在），重跑同一命令即续装。

## 6. 结果
`root@192.168.77.1`（SSH / LuCI），蜂窝接口 `sipa_eth0`。切换：`mu300-next-boot android`，回来 `su -c mu300-linux`。有 IP 不算通，要实际 ping 外网和解析域名。

未实测：切换系统、启动失败回退、用备份恢复、不借手机修补。手机连热点已确认（5.4）。

## 7. 装好以后换内核
```sh
mu300-update kernel 7.3 && reboot     # 只换启动分区和内核模块，系统和数据不动
mu300-update kernel 5.4 && reboot     # 换回
mu300-update rollback-boot && reboot  # 回到上一个启动镜像
```
- 换之前把 `boot_b`、`vbmeta_b`、`misc` 和 `/lib/modules/<5.4>` 存到电脑上。
- 5.4 上日志每 15 秒一条 `battery overheat or cold`、电池 75°C：F50 没有电池，是驱动照搬了 U30 Air 的节点（上游 `docs/FINDINGS.md` 第 232 条），7.3 上已修。
- 7.3 上客户端会拿到公网 IPv6（5.4 上 IPv6 不通）。只接管 IPv4 的透明代理，要确认 IPv6 转发被挡住。
- `apk upgrade` 只按包名升：项目改过 `wifi-scripts`、`firewall4`、`luci-base`、`busybox` 里的文件；不升 kernel/kmod。
