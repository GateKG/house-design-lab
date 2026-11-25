// The villa form shows every design setting once: each schema field sits in exactly one group (ui/groups.ts).
import { expect, test } from "vitest";
import { schema } from "../domain/design";
import { GROUPS } from "../ui/groups";

test("every schema field appears in exactly one group of the villa form", () => {
  const placed = GROUPS.flatMap((g) => g.fields);
  expect([...placed].sort()).toEqual(Object.keys(schema.properties).sort());
});
