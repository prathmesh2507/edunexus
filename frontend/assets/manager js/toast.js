window.showToast = function (msg, type = "info") {
  console.log(`[${type.toUpperCase()}]`, msg);
  alert(msg);
};
