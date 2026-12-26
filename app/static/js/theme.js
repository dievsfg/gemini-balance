"use strict";
// Loaded in <head> so the right theme is applied before the first paint.
(function () {
  const KEY = "gb-theme";
  const media = window.matchMedia("(prefers-color-scheme: dark)");

  function preference() {
    const saved = localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  }

  function paintCharts() {
    if (!window.Chart) return;
    const style = getComputedStyle(document.documentElement);
    Chart.defaults.color = style.getPropertyValue("--muted").trim();
    Chart.defaults.borderColor = style.getPropertyValue("--line").trim();
    Object.values(Chart.instances || {}).forEach((chart) => chart.update("none"));
  }

  function apply() {
    const choice = preference();
    const theme = choice === "system" ? (media.matches ? "dark" : "light") : choice;
    document.documentElement.dataset.theme = theme;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme === "dark" ? "#10141b" : "#ffffff";
    document.querySelectorAll("[data-theme-select]").forEach((select) => (select.value = choice));
    paintCharts();
  }

  apply();
  media.addEventListener("change", apply);
  window.addEventListener("storage", (event) => event.key === KEY && apply());
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-theme-select]").forEach((select) => {
      select.addEventListener("change", () => {
        if (select.value === "system") localStorage.removeItem(KEY);
        else localStorage.setItem(KEY, select.value);
        apply();
      });
    });
    apply();
    const logout = document.getElementById("logout");
    if (logout) {
      logout.addEventListener("click", async () => {
        await fetch("/api/security/logout", { method: "POST" });
        location.href = "/";
      });
    }
  });
  window.addEventListener("load", paintCharts);
})();
