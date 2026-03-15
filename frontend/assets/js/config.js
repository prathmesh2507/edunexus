// config.js – Universal API detection

(function () {

  const host = window.location.hostname;

  // If running through VSCode tunnel
  if (host.includes("github.dev") || host.includes("app.github.dev")) {

    // use same origin (VSCode forwards port automatically)
    window.API_BASE = window.location.origin;

  }

  // Local laptop development
  else if (host === "localhost" || host === "127.0.0.1") {

    window.API_BASE = "http://127.0.0.1:5000";

  }

  // Mobile on same WiFi
  else {

    window.API_BASE = `http://${host}:5000`;

  }

})();