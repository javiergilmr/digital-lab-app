// Day / night theme. It is loaded in <head> (without defer) to apply the theme before the page is painted,
// so there is no bright flash when entering at night.
(function () {
  var KEY = "theme";
  var media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function saved() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }

  function current() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }

  function apply(theme) {
    document.documentElement.dataset.theme = theme;
    // The button carries its own (already translated) labels
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      var label = theme === "dark" ? btn.dataset.labelDark : btn.dataset.labelLight;
      btn.setAttribute("aria-label", label);
      btn.title = label;
    });
    // For whoever draws with theme colors (e.g. the report chart)
    document.dispatchEvent(new CustomEvent("themechange", { detail: { theme: theme } }));
  }

  // With no saved choice, it follows the system (also if it changes while the page is open)
  apply(saved() || (media && media.matches ? "dark" : "light"));
  if (media && media.addEventListener) {
    media.addEventListener("change", function (e) {
      if (!saved()) apply(e.matches ? "dark" : "light");
    });
  }

  document.addEventListener("DOMContentLoaded", function () { apply(current()); });

  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("[data-theme-toggle]");
    if (!btn) return;
    var next = current() === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch (err) {}
    apply(next);
  });
})();
