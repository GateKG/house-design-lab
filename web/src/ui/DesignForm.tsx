// The villa form, generated from schema/design.schema.json: titles, options, labels and limits.
import { Fragment } from "react";
import climate from "../data/climate.json";
import { type Design, label, schema } from "../domain/design";
import { ORIENTATION_LABEL } from "./format";
import { GROUPS } from "./groups";
import { helpText } from "./help";
import { PlanView } from "./PlanView";
import { bounds, setField } from "./rules";

const HAS_WEATHER = new Set(Object.keys(climate));
const COMPASS = ["NW", "N", "NE", "W", "", "E", "SW", "S", "SE"];

function optionLabel(field: string, value: string | number): string {
  const text = label(field, value);
  if (text !== String(value)) return text;
  if (field === "front_faces") return ORIENTATION_LABEL[String(value)] ?? text;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

interface Props {
  design: Design;
  onChange: (d: Design) => void;
}

export function DesignForm({ design, onChange }: Props) {
  const set = (field: string, value: string | number) => onChange(setField(design, field, value));

  const control = (field: string) => {
    const p = schema.properties[field];
    const b = bounds(design, field);
    const id = `f-${field}`;
    if (!p.enum) {
      const unit = p["x-unit"] === "m2" ? " m²" : (p["x-unit"] ?? "");
      return (
        <div className="field" key={field}>
          <label htmlFor={id}>
            {p.title}
            <output htmlFor={id}>
              {design[field]}
              {unit}
            </output>
          </label>
          <input
            id={id}
            type="range"
            min={b.min}
            max={b.max}
            step={field === "floor_area_m2" ? 10 : 1}
            value={Number(design[field])}
            onChange={(e) => set(field, Number(e.target.value))}
          />
        </div>
      );
    }
    if (field === "shape") {
      return (
        <fieldset className="field" key={field}>
          <legend>{p.title}</legend>
          <div className="shape-grid">
            {p.enum.map((v) => (
              <button
                type="button"
                key={String(v)}
                className="shape-option"
                aria-pressed={design.shape === v}
                onClick={() => set(field, v)}
                title={optionLabel(field, v)}
              >
                <PlanView
                  design={{
                    ...design,
                    shape: v,
                    floors: 1,
                    upper_floor_pct: 100,
                    roof_room: "none",
                    floor_area_m2: 400,
                  }}
                  size={56}
                  compact
                />
                <span>{optionLabel(field, v)}</span>
              </button>
            ))}
          </div>
          <p className="note">
            Each shape is drawn with its front at the top, marked by the orange triangle, so each letter stands upright.
            In the drawing of your villa the compass needle shows where north is.
          </p>
        </fieldset>
      );
    }
    if (field === "front_faces") {
      return (
        <fieldset className="field" key={field}>
          <legend>
            {p.title}
            <output>{ORIENTATION_LABEL[String(design.front_faces)]}</output>
          </legend>
          <div className="compass">
            {COMPASS.map((v, i) =>
              v ? (
                <button
                  type="button"
                  key={v}
                  aria-pressed={design.front_faces === v}
                  onClick={() => set(field, v)}
                  title={ORIENTATION_LABEL[v]}
                >
                  {v}
                </button>
              ) : (
                <span key={`c${i}`} className="compass-centre" aria-hidden="true" />
              ),
            )}
          </div>
        </fieldset>
      );
    }
    if (p.enum.length <= 3) {
      return (
        <fieldset className="field" key={field} disabled={b.fixed !== undefined}>
          <legend>{p.title}</legend>
          <div className="segmented">
            {p.enum.map((v) => (
              <button type="button" key={String(v)} aria-pressed={design[field] === v} onClick={() => set(field, v)}>
                {optionLabel(field, v)}
              </button>
            ))}
          </div>
          {b.fixed !== undefined && <p className="note">Only one floor, so nothing to change here.</p>}
        </fieldset>
      );
    }
    return (
      <div className="field" key={field}>
        <label htmlFor={id}>{p.title}</label>
        <select
          id={id}
          value={String(design[field])}
          onChange={(e) =>
            set(
              field,
              p.enum!.find((v) => String(v) === e.target.value)!,
            )
          }
        >
          {p.enum.map((v) => {
            const missing = field === "location" && !HAS_WEATHER.has(String(v));
            return (
              <option key={String(v)} value={String(v)} disabled={missing}>
                {optionLabel(field, v)}
                {missing ? " (weather file not added yet)" : ""}
              </option>
            );
          })}
        </select>
      </div>
    );
  };

  return (
    <form className="design-form" onSubmit={(e) => e.preventDefault()} aria-label="Your villa">
      {GROUPS.map((g) => (
        <details key={g.title} open={g.open}>
          <summary>{g.title}</summary>
          <div className="group">
            {g.fields.map((f) => {
              const help = helpText(f, design[f]);
              return (
                <Fragment key={f}>
                  {control(f)}
                  {help && <p className="help">{help}</p>}
                </Fragment>
              );
            })}
          </div>
        </details>
      ))}
    </form>
  );
}
