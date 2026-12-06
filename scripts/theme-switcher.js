(function () {
  "use strict";
  var root = document.documentElement;
  var storageKey = "kvb-site-theme";
  var themes = ["seedling", "winter-white", "trusted-green"];
  var labels = {
    "seedling": "Seedling",
    "winter-white": "Winter White",
    "trusted-green": "Trusted Green"
  };
  function applyTheme(theme, persist) {
    if (themes.indexOf(theme) === -1) theme = "seedling";
    root.setAttribute("data-theme", theme);
    document.querySelectorAll("[data-theme-select]").forEach(function (select) {
      select.value = theme;
    });
    document.querySelectorAll("[data-apply-theme]").forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.getAttribute("data-apply-theme") === theme));
    });
    if (persist) {
      try { window.localStorage.setItem(storageKey, theme); } catch (error) { /* Storage may be unavailable. */ }
    }
  }
  var initial = "seedling";
  try {
    var saved = window.localStorage.getItem(storageKey);
    if (saved && themes.indexOf(saved) !== -1) initial = saved;
  } catch (error) { /* Use the Seedling default when storage is unavailable. */ }
  applyTheme(initial, false);
  document.addEventListener("change", function (event) {
    if (event.target.matches("[data-theme-select]")) applyTheme(event.target.value, true);
  });
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-apply-theme]");
    if (button) applyTheme(button.getAttribute("data-apply-theme"), true);
  });
  document.querySelectorAll("[data-theme-label]").forEach(function (node) {
    node.textContent = labels[root.getAttribute("data-theme")] || labels.seedling;
  });
}());
