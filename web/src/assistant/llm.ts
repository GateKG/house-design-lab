// The in-browser LLM (Qwen3 through WebLLM, on the device's GPU). It reads the owner's words and
// returns an Intent whose shape is enforced while it is generated (JSON schema) and checked again
// afterwards (readIntent). WebLLM is loaded only when the owner turns the assistant's AI on.
import type { MLCEngineInterface } from "@mlc-ai/web-llm";
import { type Design, schema } from "../domain/design";
import { type Intent, intentSchema, readIntent } from "./intent";
import { valueText } from "./reply";

export const LLM_MODEL = "Qwen3-1.7B-q4f16_1-MLC";

export const webgpuAvailable = () => typeof navigator !== "undefined" && "gpu" in navigator;

export function systemPrompt(design: Design): string {
  const fields = Object.entries(schema.properties).map(([name, p]) => {
    if (!p.enum) return `- ${name}: whole number from ${p.minimum} to ${p.maximum} (${p.title})`;
    const options = p.enum.map((v) => `${JSON.stringify(v)} = ${valueText(name, v)}`).join("; ");
    return `- ${name} (${p.title}): ${options}`;
  });
  const current = Object.keys(schema.properties)
    .map((k) => `${k}=${JSON.stringify(design[k])}`)
    .join(", ");
  return [
    "You read a villa owner's message for a tool that estimates the heat entering UAE villas.",
    'Answer with JSON only: {"set": {...}, "question": "..."}.',
    '"set" holds only the settings the owner states or clearly implies about their villa, with these names and values:',
    ...fields,
    "floor_area_m2 counts every floor and the roof room; convert square feet by multiplying by 0.0929 and round to 10.",
    'Ground plus one (G+1) is floors 2; a bungalow is floors 1. Ajman and Umm Al Quwain use "sharjah"; Khor Fakkan uses "fujairah".',
    'Leave "set" empty when the owner only asks a question. Never add settings they did not mention.',
    '"question": "biggest_source" if they ask where most heat comes in; "best_free" for free or no-cost ideas;',
    '"best_paid" for upgrades worth paying for; "best_overall" if they ask what to change or how to cut heat or bills; otherwise "summary".',
    `The villa now: ${current}.`,
  ].join("\n");
}

export class LlmParser {
  private readonly engine: MLCEngineInterface;

  private constructor(engine: MLCEngineInterface) {
    this.engine = engine;
  }

  /** Download (once; the browser caches it) and start the model. */
  static async load(onProgress: (text: string, fraction: number) => void): Promise<LlmParser> {
    const webllm = await import("@mlc-ai/web-llm");
    const engine = await webllm.CreateMLCEngine(LLM_MODEL, {
      initProgressCallback: (r) => onProgress(r.text, r.progress),
    });
    return new LlmParser(engine);
  }

  async parse(message: string, design: Design): Promise<Intent | null> {
    const res = await this.engine.chat.completions.create({
      messages: [
        { role: "system", content: systemPrompt(design) },
        { role: "user", content: message },
      ],
      temperature: 0,
      max_tokens: 400,
      response_format: { type: "json_object", schema: JSON.stringify(intentSchema()) },
      extra_body: { enable_thinking: false },
    });
    return readIntent(res.choices[0]?.message?.content ?? "");
  }
}
