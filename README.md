# Lamplight

Sets the keyboard RGB color and effects on Linux, for laptops and keyboards that use Windows Dynamic Lighting.

<img src="docs/screenshot.png" alt="Lamplight settings window" width="460">

On Windows, the colors of these keyboards are set under *Settings > Personalization > Dynamic Lighting*. On Linux, the keyboard stays on the color or effect the firmware starts with. Tools for gaming models do not always help: asusctl 6.5 does not find the keyboard of the Vivobook below.

## How it works

Dynamic Lighting uses an open USB standard, HID LampArray. Lamplight reads the number and position of the lamps from the device, so it has no list of models. It has three parts:

- a background service that lights the keyboard
- a settings window and a `lamplight` command, for any desktop
- an optional Quick Settings tile for GNOME

## Hardware

To see if your device has a LampArray, install Lamplight and run `lamplight info`.

| Device | Status |
|---|---|
| ASUS Vivobook S 14 M5406KA (`0b05:5570`) | works |
| Other ASUS Vivobook S 14 / S 16 (M5606, S5406) | not tested, same kind of controller |
| ASUS TUF Gaming A16 FA608 (`0b05:19b6`) | not tested |
| Lenovo LOQ IRX10 (`048d:c693`) | not tested, its report descriptor is read correctly |
| Acer Predator Helios 16 PH16-72 (`05af:666a`) | not tested |
| GIGABYTE Gaming A16 (`0414:8104`, `0414:8105`) | not tested |

Other projects found a LampArray in the devices that are not tested here. Please [report](https://github.com/egeisik35/lamplight/issues/new?template=device-report.yml) whether yours works.

White-only backlights and keyboards that need a Windows driver for Dynamic Lighting do not have a LampArray.

## Install

**Arch Linux**

```
git clone https://github.com/egeisik35/lamplight
cd lamplight
makepkg -si
```

**Other distributions**

You need Python 3.9, PyGObject, GTK 4 and libadwaita 1.5 or newer:

- Debian, Ubuntu: `sudo apt install git make python3-gi gir1.2-adw-1 libglib2.0-bin dconf-gsettings-backend`
- Fedora: `sudo dnf install git make python3-gobject libadwaita`

```
git clone https://github.com/egeisik35/lamplight
cd lamplight
sudo make install
```

Then log out and back in. The keyboard does not change until you choose something.

Version 0.4 was a GNOME extension with its own service. Remove both first. Settings are not carried over.

```
gnome-extensions uninstall lamplight@egeisik35.github.io
rm -r ~/.local/share/lamplight
rm ~/.local/share/dbus-1/services/io.github.egeisik35.Lamplight.service
rm ~/.local/share/glib-2.0/schemas/org.gnome.shell.extensions.lamplight.gschema.xml
sudo rm /etc/udev/rules.d/70-lamplight-extension.rules
```

**Uninstall:** `sudo pacman -R lamplight` on Arch Linux, `sudo make uninstall` elsewhere.

## Use

Open **Lamplight** from the application menu, or use the command:

```
lamplight solid -c ff5500 -b 60
lamplight breathe -c 00ffff -s 5
lamplight wave -c ff0000 -c 0000ff -d out
lamplight toggle
lamplight firmware
```

`lamplight firmware` gives control back to the keyboard. `lamplight --help` lists everything.

On laptops, the brightness follows the keyboard backlight keys (this needs UPower). If white looks tinted, adjust it under **Color Calibration**.

**GNOME:** turn on **Lamplight** in the Extensions app to get the tile.

**Screen off:** GNOME and KDE announce when the screen locks, and the lights go off with it. On Hyprland, i3 and others, let your idle daemon announce it. For hypridle:

```
listener {
    timeout = 300
    on-timeout = gdbus emit --session --object-path /org/freedesktop/ScreenSaver --signal org.freedesktop.ScreenSaver.ActiveChanged true
    on-resume = gdbus emit --session --object-path /org/freedesktop/ScreenSaver --signal org.freedesktop.ScreenSaver.ActiveChanged false
}
```

**Without systemd:** start `lamplight service` with your desktop.

## Limits

- Used on one laptop so far, with GNOME 51. KDE, Hyprland and i3 are not tested.
- On a keyboard with a single zone, such as the Vivobook, rainbow, wave, wheel and gradient show one color at a time.
- Matching the accent color needs a desktop that reports one, such as GNOME 47 or newer.
- Two programs that set the same keyboard overwrite each other. Use Lamplight or another tool such as OpenRGB, not both.
- Your user gets direct access to the lighting device. If a device sends input through the same interface, programs you run can read that too.

## Problems

- **No device found:** the device has no LampArray, or the kernel does not see it. Please report it with the output of `grep HID_NAME /sys/class/hidraw/*/device/uevent`.
- **No access:** run `sudo udevadm trigger --subsystem-match=hidraw`, or log out and back in.
- **Nothing changes:** look at `systemctl --user status lamplight`.

## Code

- `lamplight/hid.py`: finds LampArrays and talks to them
- `lamplight/effects.py`: the effects
- `lamplight/service.py`, `lamplight/app.py`, `lamplight/__main__.py`: service, window and command
- `gnome-extension/`: the tile

`make test` runs the tests. `sudo python3 tests/uhid_lamparray.py` tests against virtual keyboards.

## License

MIT. The sources of the test data are listed in [tests/THIRD_PARTY.md](tests/THIRD_PARTY.md).
