// The shell's options. Each tick is kept as it is pressed; the address, once Huo has answered there.
(async () => {
  const at = (id) => document.getElementById(id);
  const { words, lang, options, version, update } = await HuoOwn.ask("read");
  const TICKS = ["notices", "short", "tray", "login"];
  let now = update;

  document.documentElement.lang = lang;
  document.title = `Huo: ${words.op_title}`;
  at("title").textContent = words.op_title;
  document.querySelectorAll("[data-say]").forEach((one) => { one.textContent = words[one.dataset.say]; });
  at("version").textContent = words.op_version.replace("%s", () => version);

  function say(key, kind = "muted") {
    at("said").textContent = words[key];
    at("said").className = `said small ${kind}`;
  }
  function show(options) {
    TICKS.forEach((name) => { at(name).checked = options[name]; });
    at("short").disabled = !options.notices;
  }

  at("address").value = options.address;
  say("op_address_hint");
  show(options);
  TICKS.forEach((name) => at(name).addEventListener("change", async () => show(await HuoOwn.ask("set", { name, value: at(name).checked }))));

  at("place").addEventListener("submit", async (event) => {
    event.preventDefault();
    at("save").disabled = true;
    say("op_looking");
    const { address, why } = await HuoOwn.ask("address", at("address").value);
    at("save").disabled = false;
    at("address").toggleAttribute("aria-invalid", !!why);
    if (why) { say(`bad_${why}`, "bad"); at("address").focus(); return; }
    at("address").value = address;
    say("op_saved", "ok");
  });

  function draw() {
    const doing = { available: "download", ready: "install" }[now.state] || (now.state === "failed" ? now.next : "check");
    const put = (text) => text.replace("%s", () => now.version).replace("%p", () => now.percent);
    const still = ["checking", "downloading", "installing", "off"].includes(now.state);
    at("state").textContent = now.state === "failed" ? now.error : still || now.state === "current" ? put(words[`up_${now.state}`]) : "";
    at("state").className = now.state === "failed" ? "small bad" : "small muted";
    at("update").hidden = still;
    at("update").textContent = put(words[now.state === "current" ? "up_check" : `up_${now.state}`]);
    at("update").onclick = () => HuoOwn.ask("update", doing);
  }
  draw();
  HuoOwn.addEventListener("message", ({ data }) => { if (data.update) { now = data.update; draw(); } });
  addEventListener("keydown", (event) => { if (event.key === "Escape") close(); });
  at("address").focus({ focusVisible: false });
})();
