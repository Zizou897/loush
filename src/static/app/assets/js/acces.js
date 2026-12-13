/* Connexion et activation : afficher le mot de passe, vérifier la confirmation,
   éviter le double envoi. Sans dépendance. */
(function () {
  "use strict";

  var form = document.querySelector("[data-access-form]");
  if (!form) return;

  /* Œil : un par champ mot de passe */
  Array.prototype.forEach.call(form.querySelectorAll("[data-reveal]"), function (button) {
    var input = button.parentElement.querySelector("input");
    if (!input) return;
    button.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", show ? "true" : "false");
      button.setAttribute("aria-label", show ? "Masquer le mot de passe" : "Afficher le mot de passe");
      input.focus();
    });
  });

  /* Confirmation : signalée quand on quitte le champ, pas à chaque frappe */
  var first = form.querySelector("input[name=new_password1]");
  var second = form.querySelector("input[name=new_password2]");
  var hint = form.querySelector("[data-match-error]");
  function mismatch() { return second.value !== "" && first.value !== second.value; }
  if (first && second && hint) {
    var serverError = !hint.hidden;
    second.addEventListener("blur", function () {
      if (!mismatch()) return;
      hint.hidden = false;
      second.setAttribute("aria-invalid", "true");
    });
    [first, second].forEach(function (input) {
      input.addEventListener("input", function () {
        if (mismatch()) return;
        if (!serverError) hint.hidden = true;
        second.removeAttribute("aria-invalid");
      });
    });
    form.addEventListener("submit", function (event) {
      if (!mismatch()) return;
      event.preventDefault();
      hint.hidden = false;
      second.setAttribute("aria-invalid", "true");
      second.focus();
    });
  }

  /* Envoi : bouton occupé, une seule fois */
  var submit = form.querySelector("[type=submit]");
  var label = submit ? submit.textContent : "";
  form.addEventListener("submit", function (event) {
    if (!submit || event.defaultPrevented || !form.checkValidity()) return;
    submit.disabled = true;
    submit.setAttribute("aria-busy", "true");
    submit.textContent = submit.dataset.busy || label;
  });

  /* Retour arrière du navigateur : le formulaire doit être de nouveau utilisable */
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted || !submit) return;
    submit.disabled = false;
    submit.removeAttribute("aria-busy");
    submit.textContent = label;
  });
})();
