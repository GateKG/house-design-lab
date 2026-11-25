// The UAE heat model in the browser: one ONNX file per heat element, run with onnxruntime-web.
// The files come from models/uae_heat (gzip-compressed by scripts/sync-model.mjs); Python checks that ONNX
// matches LightGBM and src/test/model.test.ts checks this code reproduces Python's golden cases.
import * as ort from "onnxruntime-web/wasm";

// Static hosting (GitHub Pages) cannot send the headers that multi-threaded WebAssembly needs.
ort.env.wasm.numThreads = 1;

export interface ModelInfo {
  inputs: string[]; // column order of the model matrix
  categories: Record<string, string[]>; // category -> integer code is the position in this list
  ranges: Record<string, [number, number]>; // training range of each numeric input
  elements: string[]; // one ONNX file per element, e.g. heat_windows_m2.onnx
  per_m2: boolean; // outputs are kWh per m2 of floor a year
  peak?: string; // optional model of the design-day peak cooling load, kW per m2 (AC size)
}

export type Row = Record<string, number | string>;

/** Model matrix as Python's HeatModel.encode builds it: single-precision numbers, category codes. */
export function encode(info: ModelInfo, rows: Row[]): Float32Array {
  const n = info.inputs.length;
  const x = new Float32Array(rows.length * n);
  rows.forEach((row, i) => {
    info.inputs.forEach((name, j) => {
      const cats = info.categories[name];
      if (cats) {
        const code = cats.indexOf(String(row[name]));
        x[i * n + j] = code < 0 ? Number.NaN : code;
      } else {
        x[i * n + j] = Number(row[name]);
      }
    });
  });
  return x;
}

export interface OutOfRange {
  input: string;
  value: number;
  min: number;
  max: number;
}

/** Inputs of a design that fall outside what the model saw in training (its answers are guesses there). */
export function outOfRange(info: ModelInfo, row: Row): OutOfRange[] {
  const out: OutOfRange[] = [];
  for (const [input, [min, max]] of Object.entries(info.ranges)) {
    const value = Number(row[input]);
    const slack = 1e-6 * Math.max(1, Math.abs(min), Math.abs(max));
    if (value < min - slack || value > max + slack) out.push({ input, value, min, max });
  }
  return out;
}

export class HeatModel {
  readonly info: ModelInfo;
  private readonly sessions: Record<string, ort.InferenceSession>;

  private constructor(info: ModelInfo, sessions: Record<string, ort.InferenceSession>) {
    this.info = info;
    this.sessions = sessions;
  }

  static async load(info: ModelInfo, bytes: (element: string) => Promise<Uint8Array>): Promise<HeatModel> {
    const names = info.peak ? [...info.elements, info.peak] : info.elements;
    const pairs = await Promise.all(
      names.map(async (e) => [e, await ort.InferenceSession.create(await bytes(e))] as const),
    );
    return new HeatModel(info, Object.fromEntries(pairs));
  }

  /** Model outputs per row: kWh per m2 a year for each element (what the ONNX files return). */
  async predictRaw(rows: Row[]): Promise<Record<string, number>[]> {
    const x = new ort.Tensor("float32", encode(this.info, rows), [rows.length, this.info.inputs.length]);
    const out = rows.map(() => ({}) as Record<string, number>);
    for (const [element, session] of Object.entries(this.sessions)) {
      const result = await session.run({ [session.inputNames[0]]: x });
      const data = result[session.outputNames[0]].data as Float32Array;
      rows.forEach((_, i) => {
        out[i][element] = data[i];
      });
    }
    return out;
  }

  /** Heat per element in kWh a year for each row (and the peak load in kW, when the model has one). */
  async predict(rows: Row[]): Promise<Record<string, number>[]> {
    const raw = await this.predictRaw(rows);
    if (!this.info.per_m2) return raw;
    return raw.map((r, i) => {
      const area = Number(rows[i].floor_area_m2);
      return Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v * area]));
    });
  }
}

/**
 * A shipped model file's bytes, decompressed with the browser's own DecompressionStream. Only bytes that
 * start with the gzip magic number (1f 8b) are decompressed: a server that sends .gz files with
 * Content-Encoding: gzip (Vite's dev and preview servers do) has the browser decompress them on the way in.
 */
export async function unpack(file: ArrayBuffer): Promise<Uint8Array> {
  const bytes = new Uint8Array(file);
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) return bytes;
  const stream = new Blob([file]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

/** Load the model files that the site serves next to the page (public/model/, ONNX files as .onnx.gz). */
export async function loadFromSite(base = `${import.meta.env.BASE_URL}model/`): Promise<HeatModel> {
  const get = async (name: string) => {
    const res = await fetch(`${base}${name}`);
    if (!res.ok) throw new Error(`Could not load ${name} (${res.status}). Run "npm run sync-model" first.`);
    return res;
  };
  const info = (await (await get("inputs.json")).json()) as ModelInfo;
  return HeatModel.load(info, async (e) => unpack(await (await get(`${e}.onnx.gz`)).arrayBuffer()));
}
