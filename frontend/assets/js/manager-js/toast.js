/* ============================
   Premium Toast System
   ============================ */

window.showToast = function (message, type = "info") {
  const container = document.getElementById("toastContainer");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;

  const icons = {
    success: "✅",
    error: "❌",
    info: "ℹ️"
  };

  toast.innerHTML = `
    <span>${icons[type] || "ℹ️"}</span>
    <span style="flex:1;">${message}</span>
    <button class="toast-close">&times;</button>
  `;

  container.appendChild(toast);

  // Auto remove
  const autoRemove = setTimeout(() => {
    removeToast(toast);
  }, 4000);

  // Manual close
  toast.querySelector(".toast-close").addEventListener("click", () => {
    clearTimeout(autoRemove);
    removeToast(toast);
  });
};

function removeToast(toast) {
  toast.style.opacity = "0";
  toast.style.transform = "translateY(10px)";
  setTimeout(() => toast.remove(), 300);
}