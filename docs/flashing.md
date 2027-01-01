# Flashing over UART

The first install goes over a serial cable to three pads on the controller
board. So does recovery, if an update ever leaves the feeder unbootable. Once
this firmware is running, later updates go over Wi-Fi
(see [tools/ota/README.md](../tools/ota/README.md)).

Read [SAFETY.md](../SAFETY.md) first. Flashing voids the warranty, and you
should have another way to feed your animals while you test.

The chip's boot ROM accepts a download no matter what is in flash, and the
device's MAC address is not stored in flash, so a failed attempt can always be
repeated. This firmware needs nothing that is on the chip today.

**There is no way back to the factory firmware unless you save it first.**
If you might ever sell the feeder or want it as it came, take the backup in
step 5 before you flash. [SAFETY.md](../SAFETY.md) asks you not to pass on a
feeder with this firmware installed.

## What you need

- A **3.3 V** USB-to-serial adapter (CH340, CP2102, FT232 and similar). Do not use
  a 5 V adapter: the module's pins are 3.3 V.
- Three jumper wires with a female end for the feeder side.
- To do it without soldering: the printed plate described below and three
  right-angle 2.54 mm header pins.
- A Linux machine with `wine` and `unzip` installed, plus the build
  prerequisites from the [README](../README.md#prerequisites).
- Permission to use the serial port. On most distributions that means being in
  the `dialout` group: `sudo usermod -aG dialout $USER`, then log out and in.
- `picocom`, to watch the feeder start in step 7 (optional).
- A Phillips screwdriver.

## 1. Take the controller board out

Take a photo before you unplug any cable. Some of the connectors have the same
shape; [step 8](#8-put-it-back-together) has the rule for telling them apart.

1. Unplug the feeder, take the batteries out and remove the food hopper.
2. Under the hopper there is a Phillips screw at each corner. Remove all four.
3. Gently lift the plastic part they held. It carries the auger motor and the
   food chute, and three cables still connect it to the controller board, so do
   not pull it away. Unplug those three cables at the board.
4. Unplug the other four cables from the board. They go to the feeder's body
   and base.
5. Remove the four screws that hold the board, and take it out.

## 2. Connect the three wires

The pads are on the bottom of the board, the side with all the connectors. The
board has no printed labels; [pcb_bottom.png](../spec/10-hardware/pcb_bottom.png)
shows where each pad is.

| Adapter pin | Board pad | Where it is | In the photo |
|-------------|-----------|-------------|--------------|
| TX  | **TP2**  | Corner with the lead-free mark, the inner pad of the pair | green |
| RX  | **TP1**  | Same corner, the pad nearest the board edge | orange |
| GND | **TP27** | On its own, between the J4 and J7 connectors and the middle of the board | yellow |

TX and RX cross: the adapter's TX goes to the board's receive pad. Leave the
adapter's power pin unconnected.

The feeder's own wall adapter powers the board while you flash. Plug its cable
back into the board at **J8**, the small two-pin connector on the edge. The
other cables can stay unplugged.

You can solder the wires to the pads. To avoid soldering, print
[models/flash-plate.3mf](models/flash-plate.3mf). It sits on the bottom of
the board, clears the connectors, and has a hole over every test pad:

![Printed plate on the controller board with three jumper wires attached:
orange on TP1 and green on TP2 at the corner with the lead-free mark, yellow on
TP27 nearer the middle](img/flash-jig.jpg)

Pull three right-angle header pins out of their plastic strip so you have bare
pins. Press one leg of each into the hole for its pad until it touches the
pad; the holes hold the pin by friction. The other leg lies along the plate,
and a female jumper wire slides onto it.

The pins only work while they are pressed onto the pads. Put a weight on the
plate that sits clear of the connectors: a closed jar of rice or a couple of
books is enough. Use nothing that can spill, since the board is powered. As a
guide, spring test probes press with roughly 100 g each, so a few hundred grams
across the three pins is plenty. More than that only bends the board; do not
clamp it.

TP1 and TP2 are only about 1.5 mm apart, so point their two pins in different
directions, as in the photo, and make sure they do not touch. Use
[pcb_bottom.png](../spec/10-hardware/pcb_bottom.png) to pick the right holes;
the plate has holes over the other test pads too.

## 3. Build the firmware and set up the flash tool

From the repository root:

```bash
./tools/bootstrap.sh --with-flash-tool
```

```bash
source tools/build-env.sh && ./tools/build-firmware.sh
```

The first command fetches the SDK and extracts the MediaTek IoT Flash Tool
into `external/` (run `./tools/setup-flashtool.sh` instead if you already
bootstrapped). The second produces the bootloader and both application images
in `firmware/flash/`.

## 4. Check the wiring

```bash
./tools/iot-flash.sh probe /dev/ttyUSB0
```

The probe asks the boot ROM to answer. Start with the feeder unplugged, and
plug it in when prompted (step 6 has the details). `BROM sync: PASS` means the
wiring is right. On `FAIL`, check the three wires, swap TX and RX, and try
again.

Unplug the feeder again before the next step, whatever the result: the boot
ROM only listens right after a power-up.

A stable device path such as `/dev/serial/by-id/usb-...` works in place of
`/dev/ttyUSB0`.

## 5. Back up the factory firmware (optional, once)

Skip this if you never want the factory firmware back.

The flash tool's graphical interface does this, and it runs under Wine:

```bash
./tools/iot-flash.sh gui /dev/ttyUSB0
```

With the feeder unplugged:

1. Click **ReadBack**.
2. Under **COM Port**, pick `COM3`. The script maps your adapter to it.
3. If no configuration file is loaded, click **Open** and pick
   `firmware/flash/flash_download.cfg` from this repository.
4. Click **Add** and choose where to save the file. Set the address type to
   **Physical**, the begin address to `0x08000000` and the length to
   `0x200000`. That is the whole 2 MB chip.
5. Click **Start**, then plug the feeder in.

The script asks you to plug the feeder in as soon as the window opens, and
counts down. Ignore that here: plug it in only after **Start**. The window
stays open after the countdown ends. Close it when the readback is done, and
unplug the feeder.

Check that the file is exactly 2097152 bytes before you go on. The tool's
command-line readback does not work under Wine, so there is no one-line
command for this.

Keep the file somewhere safe and keep it to yourself. It is the
manufacturer's firmware and may hold your Wi-Fi password: do not share it, and
never attach it to an issue or pull request here (see the
[clean-room rule](../CONTRIBUTING.md#clean-room-rule)).

## 6. Flash

Start with the feeder unpowered: wall adapter unplugged, batteries out.

```bash
./tools/iot-flash.sh download /dev/ttyUSB0
```

The script starts the flash tool and then asks you to **reset the feeder**.
Plug the wall adapter in. You have 30 seconds
(`IOT_FLASH_RESET_WAIT_SEC` in `tools/iot-flash.env`).

The tool has to be sending before the chip powers up, which is why the
command comes first and the plug second. The recessed reset button on the back
of the feeder does not do this: the firmware reads it, it does not restart the
chip.

The download writes the bootloader, both application banks and the radio
power table. It has worked when the flash tool prints `Done.`, which can come
after the countdown has ended, so let the script finish by itself.

## 7. Check that it boots

```bash
./tools/uart-console.sh /dev/ttyUSB0
```

Unplug the feeder and plug it back in, and the boot log appears. Without
`picocom`, put `UART_CONSOLE_SECS=30` in front of the command to capture 30
seconds of output instead.

On first boot the feeder opens a Wi-Fi access point named
`PetFeeder-XXXX`; join it to enter your Wi-Fi and MQTT settings.

## 8. Put it back together

Unplug the feeder first and remove the three wires. Then go through step 1 in
reverse.

The board has two groups of connectors. Within a group every connector has a
different shape, but a cable from one group can fit a connector in the other.
Where the cable comes from tells you where it goes:

| Cable comes from | Connector on the board |
|------------------|------------------------|
| The lift-out part with the motor and chute | The three that stand straight up from the face of the board (J2, J3, J4) |
| The body and base below it | The four that lie flat along the edge of the board (J5, J6, J7, J8) |

[pcb_bottom.png](../spec/10-hardware/pcb_bottom.png) shows both groups.

Check that every cable is plugged in before you fit the motor part's four
screws. Then put the hopper back, plug the feeder in, and run a test meal
before you rely on it.

## If it does not work

| What you see | Likely cause |
|--------------|--------------|
| The tool times out waiting for the device | The feeder was already powered, or was plugged in too late. Unplug it, take the batteries out, start the command, then plug it in. |
| Plugging it in on time still does nothing, but `uart-console.sh` does show output from the board | This guide was written with one board, where a power-up is all it takes. The board also has a reset pad, **TP15** ([pcb.md](../spec/10-hardware/pcb.md)), which did nothing on that board. If yours behaves differently, please report it as a hardware finding. |
| Nothing at all from the board, on probe or console | TX and RX swapped, or the ground wire is not making contact. |
| `Permission denied` on the serial port | Your user is not in the `dialout` group. Add it as described under [What you need](#what-you-need). |
| Wine says `wine32 is missing` | The flash tool is a 32-bit Windows program. On Debian and Ubuntu, run the commands Wine prints to add 32-bit support. |
| The serial port disappears or is busy | ModemManager has claimed the adapter. Stop it (`systemctl stop ModemManager`) while flashing. |
| It works only while you press on the plate | Not enough weight on it, or one pin sits higher than the others. Add weight, push that pin further in, or solder that wire. |

The hardware facts behind this page are in
[spec/10-hardware/flash.md](../spec/10-hardware/flash.md) and
[spec/10-hardware/pcb.md](../spec/10-hardware/pcb.md).
