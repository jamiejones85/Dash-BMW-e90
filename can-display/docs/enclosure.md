# 3D-Printed Enclosure

Layout sketch. Two printed parts, four M3 screws, USB access without
disassembly.

| | |
|---|---|
| Dimensions | 84 × 62 × 26 mm |
| Wall | 2.0 mm, lid 3.0 mm |
| Parts | 2 printed + 4 M3 screws |
| Provision | pad for a capacitive touch button |
| Material | PETG or ASA, **not PLA** |
| Drawing scale | 4 px/mm |
| Model | [cad/enclosure.scad](../cad/enclosure.scad), OpenSCAD |

The shape was dictated by a single constraint: the MCP2515 (40 × 28 mm) and the
Nano (45 × 18 mm) together take up nearly the entire floor area, while the
27 × 27 mm display does not fit on any side wall — they are only 26 mm tall.
Hence the flat puck: the modules sit side by side on the floor, and the display
faces upward through the lid.

---

## Floor Plan

![Enclosure floor plan](enclosure/01-floor-plan.svg)

**The Nano sits with its long axis sideways** not for aesthetics: its USB-C
port is on the short edge, and only in this orientation does it exit through
the rear wall. Otherwise you would have to open the enclosure for every reflash.
The MCP2515 terminal block also faces the rear — the same side the harness
leaves from.

---

## Section: Why 26 mm Is Enough

![Enclosure vertical section](enclosure/02-section.svg)

The lid is 3.0 mm rather than 2.5: a 1.8 mm display pocket would leave only
0.7 mm above the window — three layers. At 3.0 mm, 1.2 mm remains, the same as
under the touch-sensor dimple. This does not affect overall height, and there
is plenty of headroom inside.

The height comes from the 14 mm tallest module plus the display under the lid
plus clearance. The display sits recessed in a lid pocket instead of hanging on
standoffs, so it does not eat into the vertical stack.

Key detail: **solder the display wires directly, without a pin header**. A male
header adds about 10 mm — exactly the margin that would break the height
budget.

---

## Lid

![View of the lid with window and cutouts](enclosure/03-lid.svg)

On the left is the pad for the touch button. Details are below, but the main
point is obvious immediately: **there is no hole there**. A dashed line on the
drawing means a thinned wall, while a solid outline is a through cutout.

The yellow strip at the top of the window is not decorative. On this matrix the
top 16 rows of 64 are physically yellow, and the firmware layout is built
around that: status and alerts live there (see `lib/Screen`). The window must
align with the active area so the strip sits at the top; otherwise the screen
will be upside down relative to the design.

> **Measure your display before modeling.**
> The active area is not centered on the PCB: the glass is 27 × 27 mm, but the
> lit area of 21.7 × 10.9 mm is offset toward one edge. Measure with calipers
> from the board edge to the lit edge on both axes and build the window from
> that, not from the center.

---

## TTP-223 Touch Button

The button is not used in firmware yet — it is a provision for switching
screens. It is easier to build the mechanics in right away: reprinting a lid is
more expensive than leaving a pocket.

The TTP-223 is capacitive, which changes the whole design of this area: **it
needs no hole** and triggers right through plastic. Nothing protrudes outside,
the enclosure stays sealed, and there is neither a button nor a gap on the lid
to collect dust.

In return, there are three requirements.

**The wall over the sensor must be thinned.** A 3.0 mm lid is definitely too
thick for a capacitive sensor. **1.2 mm** should remain over the touch pad.
Thinning is done from the outside via a dimple — see the next point, which
solves both problems at once.

**The module must press flush against the lid.** An air gap between the touch
pad and the plastic kills sensitivity more than an extra millimeter of
material. Double-sided tape along the board edges or two printed clips — either
way, the pad must sit flat against the plastic.

**The touch spot needs to be marked.** Nothing protrudes on the outside, so
you cannot find the button blind.

The solution is a **finger dimple on the outside**: a shallow circular recess
⌀16 mm, 1.8 mm deep with smooth edges. One feature does two jobs at once: it
provides a tactile mark that guides and centers your finger, and at the same
time **it is the thinning itself** — a 3.0 mm lid minus a 1.8 mm dimple leaves
exactly the required 1.2 mm. No separate internal pocket is needed, and the
inner face stays flat, making it easier to press the module against it.

One geometry caveat. A spherical dimple printed face-down produces about a 70°
overhang around the rim — the edge will droop. So the model uses not a sphere
but a **truncated cone with 45° chamfers**: ⌀16 at the top, flat ⌀12.4 bottom,
1.8 mm transition. Your finger cannot feel the difference, and it prints
without supports.

### Layout

The module mounts on the lid to the left of the display, above the MCP2515
board. The section view shows it hanging about 2 mm down from the lid, leaving
**5.5 mm** to the top of the MCP2515 — no interference.

| | |
|---|---|
| TTP-223 module | 15 × 11 × 2 mm (measure yours) |
| Remaining material | 1.2 mm |
| Outer dimple | ⌀16, depth 1.8, 45° chamfers |
| Clearance to MCP2515 | 5.5 mm |
| Nano pin | D3, reserved in `include/pins.h` |

### If It Does Not Trigger

Steps in order from simplest to most involved:

1. Verify that the touch pad actually sits flush against the plastic with no
   gap.
2. Thin down to 1.0 mm. Do not go below 0.8 mm — at a 0.2 mm layer height that
   is two lines, and the lid becomes flimsy in that spot.
3. Stick a 12 × 12 mm piece of copper or aluminum foil onto the pad — the
   larger electrode picks up capacitance over a wider area. This is a known
   trick and works better than thinning further.

By default, the module is configured as momentary active-high — which is
exactly what `lib/Buttons` expects, where `digitalRead(...) == HIGH` means
pressed. Leave the mode jumpers on the board untouched.

---

## Assembly Order

![Exploded assembly diagram](enclosure/04-assembly.svg)

Install the display into the pocket from the inside **before** mounting the
modules: once the floor is populated, you can no longer reach it.

---

## Bill of Materials

Dimensions are typical — boards vary between batches, so measure yours. The
MCP2515 comes in both 40 × 28 and 51 × 28; the Mini360 comes in 17 × 11 and
18 × 12.

| Component | Dimensions, mm | Location | Notes |
|---|---|---|---|
| MCP2515 + TJA1050 | 40 × 28 × 14 | floor, rear left | CAN terminal block facing rear wall |
| Arduino Nano | 45 × 18 × 12 | floor, along right wall | USB-C exits through rear wall |
| OLED 0.96″ | 27 × 27 × 4 | pocket in lid | solder wires directly |
| Mini360 | 17 × 11 × 4 | floor, front left | adjust to 5 V before connecting |
| KY-006 | 19 × 15 × 9 | floor, front center | under grille in lid |
| WS2812B | 10 × 10 × 3 | lid, next to window | under ⌀5 hole |
| TTP-223 | 15 × 11 × 2 | lid, left of window | no hole, under ⌀16 dimple |

---

## Model

Parametric model — [cad/enclosure.scad](../cad/enclosure.scad). The source is
plain text: editable in any editor, with all dimensions exposed as parameters
at the top of the file.

```bash
brew install --cask openscad          # if not installed yet

openscad -D 'part="shell"' -o shell.stl cad/enclosure.scad
openscad -D 'part="base"'  -o base.stl  cad/enclosure.scad
```

With no arguments, the file opens in the GUI and shows both parts side by side.

Measure your boards and adjust the parameters before printing. The most
critical ones are `win_dx` / `win_dy` — the window offset relative to the
display PCB center — and `usb_x` / `usb_z0` — the USB port position, which
varies across Nano clones.

**Print the lid first and by itself.** It carries all the critical dimensions:
window, pocket, dimple, and USB cutout. Verifying them on a single one-hour
part is cheaper than finding a mismatch after printing the whole enclosure.

---

## Printing

### PLA Is Not Suitable Here

A dashboard in the summer sun goes past 70 °C, and PLA softens around 55–60 °C.
The enclosure will warp and stop holding the display in its pocket. Print in
**PETG** — good enough and easy to work with — or **ASA** if the enclosure
will sit in direct sun and you want extra UV headroom.

### Bed Orientation

Place the housing **lid-face down**. The front surface then comes out smooth
straight off the build plate, the display window prints without supports, and
the walls rise vertically. The bottom plate prints flat.

The only spot that needs attention is the cable-entry hole in the vertical
rear wall. A round ⌀7 hole will overhang at the top; make it teardrop-shaped,
converging at 45° on top — then no supports are needed there either.

### Settings

| Parameter | Value | Why |
|---|---|---|
| Layer height | 0.2 mm | compromise between speed and front-face finish |
| Perimeters | 3 | a 2 mm wall is exactly three passes with a 0.4 mm nozzle |
| Infill | 25 % | no structural loads; lid stiffness matters more |
| Supports | none | not needed when printed lid-face down |
| Fasteners | M3 × 10 self-tapping | boss hole ⌀2.6, boss ⌀6 |

### Other Details to Include

- **Harness strain relief.** A tie-down post inside, right behind the cable
  entry. Without it, a tug on the cable rips the terminal block off the
  MCP2515.
- **Ventilation.** A few slots in the bottom plate under the Mini360 — it is
  the only component that heats up noticeably.
- **Mounting.** A 3M VHB pad on the bottom or a slot for an air-vent clip.
  Printing the bottom plate flat gives you a smooth underside automatically.
- **Diffuser.** Put a drop of clear hot glue into the ⌀5 hole over the LED.
  Otherwise you see the raw die hotspot instead of an even glow.
- **Sensor dimple.** Printed integrally with the lid; the 45° rim chamfers are
  mandatory, otherwise the edge will droop when printing lid-face down.
- **USB clearance.** On Nano clones the port shifts from batch to batch. Leave
  1 mm of margin on each side of the cutout, or measure your board before
  printing.

### Viewing Angle

The enclosure is drawn flat. If you set it on the dashboard, the screen will
point at the ceiling. It is more practical to print the tilt as a separate
wedge underneath than to build it into the enclosure: different dashboards need
different angles, and reprinting a wedge takes twenty minutes instead of
reworking the entire model.
