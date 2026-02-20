document.addEventListener("DOMContentLoaded", async () => {
  try {
    await loadProfile(); // from global.js
  } catch (err) {
    console.warn("Profile load skipped", err);
  }
});

document.addEventListener("DOMContentLoaded", () => {
  console.log("Hamburger:", document.getElementById("hamburgerBtn"));
  console.log("ThemeSwitch:", document.getElementById("themeSwitch"));
});

document.addEventListener("DOMContentLoaded", async () => {
  if (window.AppLayout) {
    AppLayout.initLayout();
  }

  if (typeof loadProfile === "function") {
    await loadProfile();
  }
});