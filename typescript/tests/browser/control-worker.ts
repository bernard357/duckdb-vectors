/** What the SDK downloads, without the SDK: a pause that it gives is not ours. */
const nap = () => new Promise((resolve) => setTimeout(resolve, 1000));
const read = async (address: string) => (await fetch(address)).arrayBuffer();

self.onmessage = async ({ data }: MessageEvent<{ engine: string; tokenizer: string }>) => {
  const say = (step: string) => self.postMessage(step);
  try {
    say("control: nothing");
    await nap();
    say("control: download the engine");
    const engine = await read(data.engine);
    await nap();
    say("control: compile the engine");
    await WebAssembly.compile(engine);
    await nap();
    say("control: download the tokenizer");
    const tokenizer = await read(data.tokenizer);
    await nap();
    say("control: parse the tokenizer");
    const parsed = JSON.parse(new TextDecoder().decode(tokenizer));
    await nap();
    say(parsed ? "done" : "empty");
  } catch (error) {
    say(`failed: ${error}`);
  }
};

export {}; // A module, so that its names stay its own.
