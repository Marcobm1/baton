// "Huo does not answer". The shell looks again by itself and brings the page back; here he can hurry it.
(async () => {
  const at = (id) => document.getElementById(id);
  const { words, lang, address, here } = await HuoOwn.ask("away");
  document.documentElement.lang = lang;
  document.title = words.away_title;
  at("title").textContent = words.away_title;
  at("text").textContent = words[here ? "away_here" : "away_there"].replace("%s", () => address.replace(/^https?:\/\//, ""));
  at("start").textContent = words.away_start;
  at("again").textContent = words.away_again;
  at("other").textContent = words.away_other;
  at("said").textContent = words.away_auto;
  at("start").hidden = !here;
  at("again").classList.toggle("plain", here);

  at("start").addEventListener("click", async () => {
    at("start").disabled = true;
    at("said").className = "muted small";
    at("said").textContent = words.away_starting;
    if (await HuoOwn.ask("start")) return; // the page goes away when Huo answers
    at("start").disabled = false;
    at("said").className = "bad small";
    at("said").textContent = words.away_no_task;
  });
  at("again").addEventListener("click", async () => {
    at("again").disabled = true;
    await HuoOwn.ask("again");
    at("again").disabled = false;
  });
  at("other").addEventListener("click", () => HuoOwn.ask("options"));
  (here ? at("start") : at("again")).focus({ focusVisible: false });
})();
