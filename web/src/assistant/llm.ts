// The in-browser LLM (Qwen3 through WebLLM, on the device's GPU). It reads the owner's words and returns
// an Intent, which the app checks against the design schema (readIntent) before using it; the app writes
// every reply itself. WebLLM is loaded only when the owner turns the assistant's AI on.
import type { AppConfig, MLCEngineInterface } from "@mlc-ai/web-llm";
import { schema } from "../domain/design";
import { type Intent, intentSchema, readIntent } from "./intent";

export const LLM_MODEL = "Qwen3-1.7B-q4f16_1-MLC";
// The model's files are read from this commit of huggingface.co/mlc-ai/Qwen3-1.7B-q4f16_1-MLC (its latest,
// last modified 2026-04-18), the files the assistant was scored with on 2026-11-23. Without it WebLLM reads
// the repository's main branch, which can change.
export const LLM_REVISION = "80b3abcec6c3b3f5355dc0cc99cc4fb578f192bc";

/**
 * WebLLM's prebuilt model list with LLM_MODEL's files fixed to LLM_REVISION. WebLLM 0.2.87 keeps a model
 * URL that already ends in /resolve/<revision>/ (cleanModelUrl) and reads every file relative to it; the
 * compiled model library (model_lib) stays the prebuilt one.
 */
export function pinned(config: AppConfig): AppConfig {
  return {
    ...config,
    model_list: config.model_list.map((m) =>
      m.model_id === LLM_MODEL ? { ...m, model: `${m.model.replace(/\/+$/, "")}/resolve/${LLM_REVISION}/` } : m,
    ),
  };
}

// Integrated GPUs are reset by Windows when one GPU step runs for more than about 2 seconds, so the prompt
// is kept short and fed to the model in small chunks, with a short context window to save GPU memory.
const PREFILL_CHUNK_TOKENS = 128;
const CONTEXT_TOKENS = 2048;

export const webgpuAvailable = () => typeof navigator !== "undefined" && "gpu" in navigator;

const options = (field: string) => (schema.properties[field].enum ?? []).join(", ");

/** A compact instruction (about 400 tokens): the fields and their allowed values come from the schema; the hints on owners' wording are written by hand. */
export function systemPrompt(): string {
  const p = schema.properties;
  return [
    'Turn a villa owner\'s message into JSON: {"set": {...}, "question": "..."}.',
    'Put in "set" every setting the message states, and nothing it does not mention. Fields and allowed values:',
    `location: ${options("location")} (Ajman and Umm Al Quwain: sharjah; Khor Fakkan: fujairah)`,
    `floor_area_m2: ${p.floor_area_m2.minimum} to ${p.floor_area_m2.maximum}, all floors (square feet x 0.0929, round to 10)`,
    "floors: 1, 2 or 3 (G+1 or ground plus one = 2; bungalow = 1)",
    "upper_floor_pct: 100 (same size), 80 (a bit smaller), 60 (much smaller)",
    `roof_room: ${options("roof_room")}`,
    `shape: ${options("shape")}`,
    `front_faces: ${options("front_faces")}`,
    "glass_front_pct, glass_back_pct, glass_left_pct, glass_right_pct: % of that wall that is glass",
    `glass_type: ${options("glass_type")} (single glazing = single_clear; low-e or solar control = lowe_solar)`,
    `walls, roof (insulation): ${options("walls")}`,
    `wall_colour, roof_colour: ${options("wall_colour")} (white, beige, cool = light)`,
    `shading (window overhangs): ${options("shading")}`,
    `roof_shade: ${options("roof_shade")} (pergola or canopy over part of the roof = half)`,
    `air_tightness: ${options("air_tightness")} (draughty = leaky; well sealed = tight)`,
    '"question": summary unless the message asks something: biggest_source (where the heat comes in, or why',
    "it is high), best_free (free changes), best_paid (upgrades worth paying for), best_overall (what to change,",
    'how to cut heat or bills). Leave "set" empty when the message only asks a question. Examples:',
    '"Our 3-floor courtyard house in Sharjah, 900 sqm, white walls, faces west" gives',
    '{"set": {"floors": 3, "shape": "courtyard", "location": "sharjah", "floor_area_m2": 900, "wall_colour": "light", "front_faces": "W"}, "question": "summary"}',
    '"Why is my villa so hot?" gives {"set": {}, "question": "biggest_source"}',
  ].join("\n");
}

/** The JSON object in a model answer (Qwen3 opens its answers with an empty <think></think> block). */
export function extractJson(text: string): string {
  const t = text.replace(/<think>[\s\S]*?<\/think>/g, "").trim();
  const start = t.indexOf("{");
  const end = t.lastIndexOf("}");
  return start >= 0 && end > start ? t.slice(start, end + 1) : t;
}

/** WebLLM 0.2.87 keeps the compiled prefill chunk (1,024 tokens) on each loaded model; use smaller ones. */
function shortenPrefill(engine: MLCEngineInterface) {
  const pipes = (engine as unknown as { loadedModelIdToPipeline?: Map<string, { prefillChunkSize?: number }> })
    .loadedModelIdToPipeline;
  for (const pipe of pipes?.values() ?? []) {
    if (typeof pipe.prefillChunkSize === "number")
      pipe.prefillChunkSize = Math.min(pipe.prefillChunkSize, PREFILL_CHUNK_TOKENS);
  }
}

export class LlmParser {
  private readonly engine: MLCEngineInterface;
  readonly model: string;

  private constructor(engine: MLCEngineInterface, model: string) {
    this.engine = engine;
    this.model = model;
  }

  /** Download (once; the browser caches it) and start the model. */
  static async load(onProgress: (text: string, fraction: number) => void, model = LLM_MODEL): Promise<LlmParser> {
    const webllm = await import("@mlc-ai/web-llm");
    const engine = await webllm.CreateMLCEngine(
      model,
      { appConfig: pinned(webllm.prebuiltAppConfig), initProgressCallback: (r) => onProgress(r.text, r.progress) },
      { context_window_size: CONTEXT_TOKENS },
    );
    shortenPrefill(engine);
    return new LlmParser(engine, model);
  }

  /** The model's raw answer (for scoring and debugging). */
  async answer(message: string): Promise<string> {
    const res = await this.engine.chat.completions.create({
      messages: [
        { role: "system", content: systemPrompt() },
        { role: "user", content: message },
      ],
      temperature: 0,
      max_tokens: 160,
      // the answer is constrained to the Intent schema while it is generated, then checked again
      response_format: { type: "json_object", schema: JSON.stringify(intentSchema()) },
      extra_body: { enable_thinking: false },
    });
    return res.choices[0]?.message?.content ?? "";
  }

  /** Settings and question type, or null when the answer does not fit the schema (the app then ignores it). */
  async parse(message: string): Promise<Intent | null> {
    return readIntent(extractJson(await this.answer(message)));
  }
}
