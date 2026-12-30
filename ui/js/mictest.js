/* Mic picker + Discord-style "Let's check": pick the mic Waver always records, talk, hear it back. */
"use strict";

const MT = { timer: null, running: false };

function micTestStopPolling() { clearInterval(MT.timer); MT.timer = null; }

async function openMicTest() {
  const s = S.state.settings;
  let device = s.mic_device || "";
  const sel = h("select", { "aria-label": "Microphone", "data-mt": "select" }, h("option", { value: "" }, "Windows default mic"));
  if (device) sel.append(h("option", { value: device }, device));
  sel.value = device;
  api("microphones").then((m) => {
    put(sel, h("option", { value: "" }, "Windows default mic"), m.map((x) => h("option", { value: x }, x)));
    if (device && !m.includes(device)) sel.append(h("option", { value: device }, device + " (not connected)"));
    sel.value = device;
  }).catch(() => {});
  const bar = h("b", { "data-mt": "level" });
  const meter = h("div", { class: "mt-meter" }, bar);
  const status = h("p", { class: "hint", "data-mt": "status" }, "Press Let's check, then talk normally. Waver records up to 10 seconds and plays it back so you hear exactly what goes in your clips.");
  const player = h("div", { class: "mt-player", "data-mt": "player" });
  const go = h("button", { class: "btn primary", "data-mt": "go" }, ic("record"), "Let's check");
  const use = h("button", { class: "btn", "data-mt": "use" }, "Always record with this mic");
  const saved = () => (S.state.settings.mic_device || "") === device;
  const refreshUse = () => { use.disabled = saved(); use.textContent = saved() ? "Waver records this mic" : "Always record with this mic"; };

  async function stop() {
    micTestStopPolling(); MT.running = false;
    go.disabled = true;
    let r;
    try { r = await api("mic_test_stop"); } catch (e) { r = { ok: false, detail: String(e.message || e) }; }
    go.disabled = false; put(go, ic("record"), "Check again");
    bar.style.width = "0%";
    if (!r.ok) { status.textContent = r.detail || "Nothing came in from this mic."; status.className = "hint bad"; put(player); return; }
    const quiet = r.peak < 0.01;
    status.className = "hint " + (quiet || r.fallback ? "bad" : "good");
    status.textContent = r.fallback ? `${r.detail}. Pick a mic that's plugged in.`
      : quiet ? `We didn't hear anything from ${r.device}. Try the other mic in the list, or check it isn't muted.`
      : `Heard you on ${r.device}. Listen back below, this is what your clips will sound like.`;
    const a = h("audio", { controls: true, src: `${BASE}${r.url}?t=${Date.now()}` });
    put(player, a);
    a.play().catch(() => {});
  }

  async function start() {
    put(player); status.className = "hint"; status.textContent = "Talk now...";
    try { await api("mic_test_start", { device }); } catch (e) { status.textContent = String(e.message || e); status.className = "hint bad"; return; }
    MT.running = true; put(go, ic("x"), "Stop");
    MT.timer = setInterval(async () => {
      if (!document.body.contains(go)) { micTestStopPolling(); api("mic_test_stop").catch(() => {}); return; }
      try {
        const l = await api("mic_test_level");
        bar.style.width = Math.min(100, Math.round(Math.sqrt(l.level) * 100)) + "%";
        if (l.state === "error") { status.textContent = l.detail || "This mic isn't working."; status.className = "hint bad"; }
        else status.textContent = `Talk now... ${l.seconds.toFixed(0)}s of 10`;
        if (l.full && MT.running) stop();
      } catch {}
    }, 100);
  }

  go.onclick = () => (MT.running ? stop() : start());
  sel.onchange = () => { device = sel.value; refreshUse(); if (MT.running) stop(); put(player); status.className = "hint"; status.textContent = "Press Let's check to hear this mic."; };
  use.onclick = async () => { await saveSettings({ mic_device: device, audio_mic: true }); refreshUse(); toast("Mic saved", device || "Windows default mic"); };
  refreshUse();
  modal("Microphone", "Pick the mic Waver records into every clip and recording.",
    h("div", { class: "mt" }, h("div", { class: "mt-row" }, sel, use), meter, status, player),
    [h("button", { class: "btn ghost", onclick: () => { if (MT.running) { micTestStopPolling(); MT.running = false; api("mic_test_stop").catch(() => {}); } closeLayer(); } }, "Done"), go], { sticky: true });
}
