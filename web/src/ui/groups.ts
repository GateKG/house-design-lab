// How the villa form groups the schema's fields (every field appears exactly once; src/test/form.test.ts checks it).
export const GROUPS: { title: string; fields: string[]; open: boolean }[] = [
  { title: "The basics", fields: ["location", "floor_area_m2", "floors", "shape", "front_faces"], open: true },
  {
    title: "Windows",
    fields: ["glass_front_pct", "glass_back_pct", "glass_left_pct", "glass_right_pct", "glass_type"],
    open: true,
  },
  { title: "Walls and roof", fields: ["walls", "roof", "wall_colour", "roof_colour"], open: false },
  { title: "Shade and air", fields: ["shading", "roof_shade", "air_tightness"], open: false },
  { title: "Upper floors", fields: ["upper_floor_pct", "roof_room"], open: false },
];
