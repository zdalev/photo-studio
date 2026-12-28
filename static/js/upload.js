// Disable the button and show progress text while the photos upload.
document.addEventListener("DOMContentLoaded", function () {
  var form = document.getElementById("order-form");
  var button = document.getElementById("submit-button");
  if (!form || !button) return;
  form.addEventListener("submit", function () {
    button.disabled = true;
    button.textContent = "Качване, моля изчакайте...";
  });
});
