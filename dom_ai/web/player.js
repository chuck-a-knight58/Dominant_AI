// Plays the speech made by the server. Shared by the main page and the Settings page.
//
// Browsers (Safari above all) only allow sound that follows a click or key press, and a reply
// can take much longer than they remember the click for. So the first click or key press opens
// one audio channel, and everything is played through it from then on.
const player = (() => {
  let ctx = null;
  const open = () => {
    if (!ctx) ctx = new AudioContext();
    if (ctx.state !== "running") ctx.resume().catch(() => {});
  };
  for (const ev of ["pointerdown", "click", "keydown"]) document.addEventListener(ev, open, true);

  return {
    // Starts playing a WAV blob. Resolves to { stop, ended } once it has started.
    async play(blob) {
      open();
      for (let i = 0; i < 10 && ctx.state !== "running"; i++) await new Promise(r => setTimeout(r, 50));
      if (ctx.state !== "running") {
        throw Object.assign(new Error("the browser blocked the sound. Click anywhere on the page, then press ▶ Play."), { blocked: true });
      }
      const source = ctx.createBufferSource();
      source.buffer = await ctx.decodeAudioData(await blob.arrayBuffer());
      source.connect(ctx.destination);
      const ended = new Promise(r => { source.onended = r; });
      source.start();
      return { stop: () => source.stop(), ended };
    },
  };
})();
