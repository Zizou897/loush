/* Formulaire de bien : aperçu, progression, miniatures et géolocalisation. */
(function () {
  "use strict";
  var form = document.getElementById("form-bien");
  if (!form) return;

  var $ = function (sel) { return document.querySelector(sel); };
  var value = function (name) {
    var field = form.elements[name];
    return field ? String(field.value || "").trim() : "";
  };
  var photoInput = form.elements.photos;
  var mandateInput = form.elements.mandat;
  var previews = $("[data-previews]");
  var urls = [];

  function photoCount() {
    var existing = Number(form.dataset.existing);
    var removed = form.querySelectorAll('input[name="remove_photo"]:checked').length;
    return existing - removed + (photoInput.files ? photoInput.files.length : 0);
  }

  function refresh() {
    var price = value("prix_propriete").replace(/\D/g, "");
    $("[data-preview-price]").textContent = price ? Number(price).toLocaleString("fr-FR") : "—";
    $("[data-preview-period]").textContent = value("status") === "à vendre" ? "FCFA" : "FCFA / mois";
    $("[data-preview-title]").textContent = value("titre_annonce") || "Titre de l’annonce";
    var locality = form.elements.localite;
    $("[data-preview-place]").textContent = locality.value ? locality.options[locality.selectedIndex].text : "Quartier";

    var count = photoCount();
    var steps = {
      bien: Boolean(value("type_propriete") && value("titre_annonce")),
      lieu: Boolean(locality.value),
      prix: Boolean(price),
      photos: count >= Number(form.dataset.min),
      mandat: form.dataset.mandate === "1" || mandateInput.files.length > 0
    };
    var done = 0;
    Object.keys(steps).forEach(function (key) {
      var item = $('[data-step="' + key + '"]');
      item.classList.toggle("done", steps[key]);
      if (steps[key]) done += 1;
    });
    var percent = done * 20;
    $("[data-photo-count]").textContent = count;
    $("[data-progress-bar]").style.width = percent + "%";
    $("[data-progress-label]").textContent = "Annonce complète à " + percent + " %";
  }

  photoInput.addEventListener("change", function () {
    urls.forEach(URL.revokeObjectURL);
    urls = [];
    previews.textContent = "";
    Array.prototype.forEach.call(photoInput.files, function (file) {
      var url = URL.createObjectURL(file);
      urls.push(url);
      var item = document.createElement("li");
      var image = document.createElement("img");
      image.src = url;
      image.alt = file.name;
      item.appendChild(image);
      previews.appendChild(item);
    });
    if (urls.length && Number(form.dataset.existing) === 0) {
      var media = $("[data-preview-media]");
      var cover = document.createElement("img");
      cover.src = urls[0];
      cover.alt = "";
      media.textContent = "";
      media.appendChild(cover);
    }
  });

  var locate = $("[data-locate]");
  locate.addEventListener("click", function () {
    var status = $("[data-locate-status]");
    if (!navigator.geolocation) {
      status.textContent = "La géolocalisation n’est pas disponible sur cet appareil.";
      return;
    }
    status.textContent = "Recherche de la position…";
    navigator.geolocation.getCurrentPosition(function (position) {
      form.elements.latitude.value = position.coords.latitude.toFixed(6);
      form.elements.longitude.value = position.coords.longitude.toFixed(6);
      status.textContent = "Position ajoutée.";
    }, function () {
      status.textContent = "Position refusée ou introuvable.";
    });
  });

  form.addEventListener("input", refresh);
  form.addEventListener("change", refresh);
  refresh();
})();
