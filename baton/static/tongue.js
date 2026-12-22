// HX-93: the language of this device, in a cookie the server reads with every page (tongue.py). A choice of the
// browser, like its colours: nothing is saved in Huo, so a page before signing in can offer it too.
(function () {
  function choose(lang) {
    document.cookie = "huo_lang=" + lang + "; path=/; samesite=lax; max-age=" + (lang ? 31536000 : 0) + (location.protocol === "https:" ? "; secure" : "");
    document.dispatchEvent(new Event("huo:tongue"));      // who took something out of the address puts it back
    location.reload();
  }
  document.querySelectorAll("[data-tongue]").forEach(function (one) {
    if (one.tagName === "SELECT") one.addEventListener("change", function () { choose(one.value); });
    else one.addEventListener("click", function () { choose(one.dataset.tongue); });
  });
})();
