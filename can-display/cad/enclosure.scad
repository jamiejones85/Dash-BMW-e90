// BMW E90 / CAN on-board display enclosure — parametric 3D-printable model.
// Printable parts only: shell (lid with walls) and base plate.
//
// Export STL for OrcaSlicer:
//   openscad -D 'part="shell"' -o shell.stl enclosure.scad
//   openscad -D 'part="base"'  -o base.stl  enclosure.scad
//
// Printing: both parts face down (lid outer surface on the build plate),
// PETG or ASA, no supports required. Engraving, dimple, flared window, and
// teardrop cable gland are designed specifically for this orientation.
//
// COORDINATE SYSTEM
//   X — width, 0 at left
//   Y — depth, 0 at front (toward driver), box_d at rear (connectors)
//   Z — height, 0 at the mating plane between shell and base plate
//
// IMPORTANT: module dimensions are nominal. Measure your own boards with calipers.
// In particular: the OLED active area is offset from the PCB center, and the USB
// cutout varies from batch to batch on Nano clones.

part = "both";   // "shell" | "base" | "both"

$fn = 72;
eps = 0.01;
over = 0.5;      // cutout overshoot past surface: coplanar faces cause slicer artifacts

/* ================= MAIN DIMENSIONS ================= */

box_w  = 72;
box_d  = 54;
box_h  = 22;     // total height including base plate
wall   = 2.0;
lid_t  = 3.0;
base_t = 2.0;
corner = 5.0;    // vertical corner radius

shell_h  = box_h - base_t;      // 20
cavity_h = shell_h - lid_t;     // 17

/* ================= FASTENERS ================= */

boss_od    = 6.0;
boss_pilot = 2.6;    // for M3 self-tapping screw
boss_inset = 5.5;
base_clear = 3.2;

boss_pos = [
  [boss_inset,         boss_inset],
  [box_w - boss_inset, boss_inset],
  [boss_inset,         box_d - boss_inset],
  [box_w - boss_inset, box_d - boss_inset]
];

/* ================= BOARDS (reference, for collision checks) =========
   Fastener bosses occupy d=6 circles in the corners (5.5,5.5) (66.5,5.5)
   (5.5,48.5) (66.5,48.5) over the full cavity height — boards clear them.

   Nano      18 x 45, x  9..27, y  4..49, USB toward rear wall
   MCP2515   28 x 40, x 27..55, y  6..46
   Mini360   11 x 15, x 55..66, y 30..45
   KY-006    15 x 18.5, x 52..67, y 10..28.5
   OLED      27.5 x 27.5, against lid, center (34, 28)
   TTP223    15 x 11, against lid, center (11, 16) — x 3.5..18.5, y 10.5..21.5
   WS2812B   10 x 10, against lid, center (45, 8)
   ==================================================================== */

nano_holes = [[10.4, 4.9], [25.6, 4.9], [10.4, 48.1], [25.6, 48.1]];
can_holes  = [[29.75, 8.75], [52.25, 8.75], [29.75, 43.25], [52.25, 43.25]];
pcb_pad_h  = 3.0;    // PCB standoff height
pcb_pad_d  = 5.0;

// glue pads for modules without mounting holes
glue_pads = [[60.5, 32.5], [60.5, 42.5],  // Mini360
             [59.5, 13],  [59.5, 25.5]];  // KY-006

/* ================= DISPLAY ================= */

oled_cx = 34;
oled_cy = 28;
oled_pcb    = 27.6;   // board side plus clearance
oled_pocket = 1.4;    // pocket in lid for PCB thickness

// Flared window: wider outside, sized to active area inside. The ~40° bevel
// clears the lid thickness from view and prints lid-down without supports.
win_w  = 23.0;        // inside, active area 21.7 x 10.9 plus clearance
win_h  = 12.5;
win_flare = 2.5;      // flare per side toward outer surface
win_dy = 1.0;         // active area is offset — MEASURE

// retaining pegs that hold the OLED PCB in the pocket
clamp_d = 3.4;
clamp_h = 2.4;

/* ================= TOUCH BUTTON ================= */

// External finger dimple, also thinning the wall for TTP-223: no through-hole,
// leaving lid_t - dimple_depth = 1.2 mm under the finger. Geometry is a
// truncated cone with a 45° chamfer rather than a sphere: a spherical dimple
// printed lid-down creates a ~70° overhang at the edge and the rim sags.
dimple_d     = 15.0;
dimple_depth = 1.8;
// Center shifted left: dimple X 3.5..18.5, OLED pocket starts at X 20.2 — 1.7 gap.
dimple_x     = 11;     // = TTP223 center
dimple_y     = 16;     // above boss (Y<=8.5): dimple Y 8.5..23.5

touch_text   = "TOUCH";
touch_size   = 3.0;
engrave_d    = 0.4;   // engraving depth

/* ================= LID LABELS ================= */

label_1 = "BMW E90";
label_2 = "CAN BUS";
// Strip between the dimple (right edge X=18.5) and LED hole (left edge X=42.5).
// BMW E90 — X 23.3..40.7, CAN BUS — X 25..39.
label_x = 32;
label_1_y = 12.5;
label_2_y = 6.0;
label_1_size = 4.0;
label_2_size = 3.2;

/* ================= LED AND BUZZER ================= */

led_d = 5.0;
led_x = 45;
led_y = 8;

// Grille: three concentric arcs of holes instead of a scattered cluster.
buzz_x = 61.0;
buzz_y = 20;
buzz_hole_d = 1.6;
buzz_rings  = [[3.4, 6], [6.1, 9], [8.8, 12]];
buzz_span   = 130;    // angular span of fan, degrees
// arc bounds: x 61 +/- 8.0 = 53.0..69.0, y 11.2..20 — inside walls

/* ================= EXTERNAL OPENINGS ================= */

gland_d = 7.0;        // cable gland, rear wall
gland_x = 45;
gland_z = 9;

usb_w  = 12;          // USB-C cutout, rear wall
usb_h  = 7;
usb_x  = 18;
usb_z0 = 3.5;

/* ================= STRAIN RELIEF ================= */

sr_x = 42;
sr_y = 46;
sr_w = 6;
sr_d = 4;
sr_h = 9;

/* ================= VENTILATION ================= */

// Cross-draft through the Mini360 area: intake through bottom, exhaust through
// right wall. Bottom slots alone do not work — air has nowhere to exit.
vent_slot_w = 2.2;    // slots in right wall
vent_slot_h = 8;
vent_slot_z = 6;
vent_wall_ys = [32, 36, 40, 44];

vent_floor_w  = 10;   // slots in floor
vent_floor_h  = 2;
vent_floor_x  = 55;   // slots between Mini360 glue pads
vent_floor_ys = [36.5, 38.5];

/* =====================================================
   HELPERS
   ===================================================== */

// Slab with rounded vertical corners.
module rounded_slab(w, d, h, r) {
  hull() for (x = [r, w - r], y = [r, d - r])
    translate([x, y, 0]) cylinder(h = h, r = r);
}

// Teardrop hole: circle with a 45° peaked top. A plain round hole in a
// vertical wall overhangs at the top and needs supports; a teardrop prints cleanly.
module teardrop_2d(r) {
  union() {
    circle(r = r);
    polygon(points = [
      [-r * 0.7071, r * 0.7071],
      [ r * 0.7071, r * 0.7071],
      [ 0,          r * 1.4142]
    ]);
  }
}

module boss(h) {
  difference() {
    cylinder(h = h, d = boss_od);
    translate([0, 0, -eps]) cylinder(h = h + 2 * eps, d = boss_pilot);
  }
}

module strain_relief() {
  difference() {
    translate([sr_x, sr_y, 0]) cube([sr_w, sr_d, sr_h]);
    translate([sr_x + sr_w / 2 - 1.5, sr_y - 1, 3.5])
      cube([3, sr_d + 2, 4]);
  }
}

// Engraving on outer surface of lid: text recessed by engrave_d.
// Prints lid-down cleanly; raised text would rest on the build plate.
module lid_engrave(txt, size, x, y, z_top) {
  translate([x, y, z_top - engrave_d])
    linear_extrude(height = engrave_d + over)
      text(txt, size = size, halign = "center", valign = "center",
           font = "DejaVu Sans:style=Bold", $fn = 32);
}

/* =====================================================
   SHELL: lid with walls, open at the bottom
   ===================================================== */

module shell() {
  union() {
    difference() {
      rounded_slab(box_w, box_d, shell_h, corner);

      // --- inner cavity, open at bottom ---
      translate([wall, wall, -eps])
        rounded_slab(box_w - 2 * wall, box_d - 2 * wall,
                     cavity_h + eps, max(corner - wall, 0.5));

      // --- display PCB pocket ---
      translate([oled_cx - oled_pcb / 2, oled_cy - oled_pcb / 2, cavity_h - eps])
        cube([oled_pcb, oled_pcb, oled_pocket + eps]);

      // --- display window: flared outward ---
      translate([oled_cx, oled_cy + win_dy, cavity_h - over])
        linear_extrude(height = lid_t + 2 * over, scale = [
          (win_w + 2 * win_flare) / win_w,
          (win_h + 2 * win_flare) / win_h
        ])
          square([win_w, win_h], center = true);

      // --- WS2812B LED hole ---
      translate([led_x, led_y, cavity_h - over])
        cylinder(h = lid_t + 2 * over, d = led_d);

      // --- buzzer grille: concentric arcs ---
      for (ring = buzz_rings)
        for (i = [0 : ring[1] - 1]) {
          a = -buzz_span / 2 + buzz_span * i / (ring[1] - 1);
          translate([buzz_x + sin(a) * ring[0],
                     buzz_y - cos(a) * ring[0],
                     cavity_h - over])
            cylinder(h = lid_t + 2 * over, d = buzz_hole_d);
        }

      // --- finger dimple, outside ---
      translate([dimple_x, dimple_y, shell_h - dimple_depth])
        cylinder(h = dimple_depth + over,
                 d1 = dimple_d - 2 * dimple_depth,   // 45° chamfer
                 d2 = dimple_d + 2 * over);

      // --- engraving ---
      lid_engrave(touch_text, touch_size, dimple_x, dimple_y,
                  shell_h - dimple_depth);
      lid_engrave(label_1, label_1_size, label_x, label_1_y, shell_h);
      lid_engrave(label_2, label_2_size, label_x, label_2_y, shell_h);

      // --- cable gland in rear wall ---
      translate([gland_x, box_d + 2, gland_z])
        rotate([90, 0, 0])
          linear_extrude(height = wall + 4)
            teardrop_2d(gland_d / 2);

      // --- USB-C cutout in rear wall ---
      translate([usb_x - usb_w / 2, box_d - wall - 1, usb_z0])
        cube([usb_w, wall + 2, usb_h]);

      // --- exhaust slots in right wall above Mini360 ---
      for (y = vent_wall_ys)
        translate([box_w - wall - 1, y - vent_slot_w / 2, vent_slot_z])
          cube([wall + 2, vent_slot_w, vent_slot_h]);
    }

    // screw bosses
    for (p = boss_pos)
      translate([p[0], p[1], 0]) boss(cavity_h);

    // pegs holding the OLED PCB in the pocket
    for (dx = [-1, 1], dy = [-1, 1])
      translate([oled_cx + dx * (oled_pcb / 2 - clamp_d / 2 - 0.4),
                 oled_cy + dy * (oled_pcb / 2 - clamp_d / 2 - 0.4),
                 cavity_h - clamp_h])
        cylinder(h = clamp_h, d = clamp_d);

    strain_relief();
  }
}

/* =====================================================
   BASE PLATE
   ===================================================== */

module base_plate() {
  difference() {
    union() {
      translate([0, 0, -base_t])
        rounded_slab(box_w, box_d, base_t, corner);

      for (p = concat(nano_holes, can_holes))
        translate([p[0], p[1], 0]) cylinder(h = pcb_pad_h, d = pcb_pad_d);

      for (p = glue_pads)
        translate([p[0], p[1], 0]) cylinder(h = 1.2, d = 6);
    }

    for (p = boss_pos)
      translate([p[0], p[1], -base_t - eps])
        cylinder(h = base_t + 2 * eps, d = base_clear);

    for (y = vent_floor_ys)
      translate([vent_floor_x, y - vent_floor_h / 2, -base_t - eps])
        cube([vent_floor_w, vent_floor_h, base_t + 2 * eps]);
  }
}

/* =====================================================
   OUTPUT
   ===================================================== */

if (part == "shell") shell();
else if (part == "base") base_plate();
else {
  shell();
  translate([0, box_d + 12, 0]) base_plate();
}
