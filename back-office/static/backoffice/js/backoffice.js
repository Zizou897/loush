/* Back-office : petites aides, sans dépendance. */
(function () {
  "use strict";
  var $$ = function (sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); };

  $$("[data-reveal]").forEach(function (button) {
    button.addEventListener("click", function () {
      var input = document.getElementById(button.dataset.reveal);
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", show ? "Masquer le mot de passe" : "Afficher le mot de passe");
    });
  });

  /* Code à 6 chiffres : envoi dès qu'il est complet */
  $$(".code-input").forEach(function (input) {
    input.addEventListener("input", function () {
      input.value = input.value.replace(/\D/g, "").slice(0, 6);
      if (input.value.length === 6) input.form.requestSubmit();
    });
  });

  $$("[data-check-all]").forEach(function (master) {
    master.addEventListener("change", function () {
      $$(master.dataset.checkAll).forEach(function (box) { box.checked = master.checked; });
    });
  });

  $$("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  $$("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var text = document.getElementById(button.dataset.copy).textContent.trim();
      navigator.clipboard.writeText(text).then(function () {
        button.querySelector("span").textContent = "Copié";
      });
    });
  });

  $$("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });
})();
