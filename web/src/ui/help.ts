// One plain line for each setting, and for each option of the technical ones: what it is and which way is
// cooler. The figures come from the schema's x-values (sun heat let in, heat let through), rounded.

interface Help {
  what?: string;
  options?: Record<string, string>;
}

export const HELP: Record<string, Help> = {
  location: { what: "Sets the weather and the electricity tariff." },
  floor_area_m2: { what: "All floors added together, including a room on the roof." },
  upper_floor_pct: {
    what: "If the upper floors are smaller than the ground floor, part of the ground floor has a roof of its own.",
  },
  roof_room: { what: "A small room built on the roof, about 15% of the size of the ground floor." },
  front_faces: { what: "The direction the front wall (the orange triangle) looks out to." },
  glass_front_pct: {
    what: "How much of each wall is window. Windows let in the most heat, so less glass is cooler.",
  },
  glass_type: {
    what: "How much of the sun's heat the glass lets in, and how well it holds back the outside heat.",
    options: {
      single_clear: "One clear pane: lets in about 80% of the sun's heat. The hottest choice.",
      single_tinted: "One tinted pane: lets in about 37% of the sun's heat, but holds back little outside heat.",
      double_clear: "Two clear panes: holds back outside heat better, but still lets in about 76% of the sun's heat.",
      estidama_double:
        "Double glass that meets Estidama, Abu Dhabi's green-building code: lets in about 40% of the sun's heat.",
      safat_silver:
        "Double glass that meets Al Sa'fat, Dubai's green-building code (Silver level): lets in about 35% of the sun's heat.",
      lowe_solar:
        "Double glass with a thin coating that reflects the sun's heat: lets in about 30%. The coolest choice here.",
    },
  },
  walls: {
    what: "Insulation is a layer in the wall that slows heat getting through. Coolest first: Estidama, Al Sa'fat, none.",
    options: {
      none: "Plain concrete block: heat passes through easily.",
      safat: "Meets Al Sa'fat, Dubai's green-building code: lets through about a quarter of the heat of plain block.",
      estidama:
        "Meets Estidama, Abu Dhabi's green-building code, the stricter of the two: lets through about a seventh of the heat of plain block.",
    },
  },
  roof: {
    what: "Insulation is a layer in the roof that slows the sun's heat reaching the rooms below. Coolest first: Estidama, Al Sa'fat, none.",
    options: {
      none: "No insulation: the heat of the hot roof passes into the rooms below.",
      safat: "Meets Al Sa'fat, Dubai's green-building code: lets through about a quarter of the heat.",
      estidama:
        "Meets Estidama, Abu Dhabi's green-building code, the stricter of the two: lets through about a tenth of the heat.",
    },
  },
  wall_colour: {
    what: "Light walls reflect sunlight; dark walls soak it up and heat up. Light is cooler.",
    options: {
      dark: "A dark wall soaks up about 60% of the sunlight that hits it.",
      light: "A light wall soaks up about 30% of the sunlight that hits it, half as much as a dark one.",
    },
  },
  roof_colour: {
    what: "A light roof reflects sunlight; a dark roof soaks it up and heats up. Light is cooler.",
    options: {
      dark: "A dark roof soaks up about 70% of the sunlight that hits it.",
      light: "A light roof soaks up about 30% of the sunlight that hits it, less than half as much as a dark one.",
    },
  },
  shading: {
    what: "A ledge above each window that shades it from the high summer sun. Deeper is cooler.",
    options: {
      small: "A ledge a quarter as deep as the window is tall, over every window.",
      deep: "A ledge half as deep as the window is tall, over every window.",
    },
  },
  roof_shade: {
    what: "A canopy or pergola over the roof keeps the sun off it.",
    options: {
      half: "A canopy or pergola over half the roof keeps the sun off that half.",
      full: "A canopy or pergola over the whole roof keeps the sun off it.",
    },
  },
  air_tightness: {
    what: "How much hot outside air leaks in through gaps around doors, windows and walls. Tighter is cooler.",
    options: {
      leaky: "An older build: the air inside is swapped for outside air about every 2 hours.",
      typical: "The air inside is swapped for outside air about every 3 hours.",
      tight: "Well sealed: the air inside is swapped for outside air about every 5 hours.",
    },
  },
};

/** The plain explanation of one option of a setting alone, or an empty string. */
export const optionHelp = (field: string, value: string | number) => HELP[field]?.options?.[String(value)] ?? "";

/** The plain explanation of a setting and of its chosen option, or an empty string. */
export function helpText(field: string, value: string | number): string {
  const h = HELP[field];
  if (!h) return "";
  return [h.what, h.options?.[String(value)]].filter(Boolean).join(" ");
}
