/** A process that writes notes: `node memory-writer.ts <base> <name> <count>`. */
import { openMemoryBase } from "../src/node/index.ts";

const [base, name, count] = process.argv.slice(2) as [string, string, string];
const memory = await openMemoryBase({ manifest: base });
console.log("ready");
for (let number = 0; number < Number(count); number++) {
  const { notes } = await memory.remember({
    notes: [
      {
        text: `The writer ${name} gives the number ${number}.`,
        title: `${name} ${number}`,
        kind: "semantic",
        keywords: [name, "writer", "number"],
        tags: ["test"],
        context: `The note ${number} of ${name}.`,
      },
    ],
  });
  console.log(JSON.stringify(notes[0]));
}
