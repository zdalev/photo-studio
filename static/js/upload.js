// Upload helpers: a Bulgarian "choose photos" button over the file input, and progress text.
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".file-field").forEach(function (field) {
    var input = field.querySelector("input[type=file]");
    var status = field.querySelector(".file-status");
    field.classList.add("file-custom"); // without JavaScript the native input stays visible
    input.addEventListener("change", function () {
      var n = input.files.length;
      status.textContent = n === 0 ? "Не са избрани снимки" : n === 1 ? "1 избрана снимка" : n + " избрани снимки";
    });
  });
  document.querySelectorAll("form.upload-form").forEach(function (form) {
    var button = form.querySelector("button[type=submit]");
    form.addEventListener("submit", function () {
      button.disabled = true;
      button.textContent = "Качване, моля изчакайте...";
    });
  });
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
});
