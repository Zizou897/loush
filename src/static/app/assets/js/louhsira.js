/* LouhSira — interactions légères, sans dépendance. */
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  /* Menu mobile et menu latéral */
  $$("[data-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var target = $(button.dataset.toggle);
      if (!target) return;
      var open = target.classList.toggle("is-open");
      button.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });

  /* Menu mobile du site : panneau déroulant par-dessus la page */
  var menuButton = $("[data-menu]");
  var menuNav = menuButton && menuButton.closest(".nav");
  var menuScrim = $(".nav-scrim");
  function setMenu(open) {
    if (!menuNav) return;
    menuNav.classList.toggle("is-open", open);
    document.documentElement.classList.toggle("menu-open", open);
    menuButton.setAttribute("aria-expanded", open ? "true" : "false");
    menuButton.setAttribute("aria-label", open ? "Fermer le menu" : "Ouvrir le menu");
    if (menuScrim) menuScrim.hidden = !open;
  }
  if (menuButton) {
    menuButton.addEventListener("click", function () { setMenu(!menuNav.classList.contains("is-open")); });
    if (menuScrim) menuScrim.addEventListener("click", function () { setMenu(false); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && menuNav.classList.contains("is-open")) { setMenu(false); menuButton.focus(); }
    });
    window.matchMedia("(min-width: 901px)").addEventListener("change", function (mq) { if (mq.matches) setMenu(false); });
  }

  /* Messages */
  $$(".flash button").forEach(function (button) {
    button.addEventListener("click", function () { button.parentElement.remove(); });
  });

  /* Menus déroulants : un seul ouvert, fermeture au clic extérieur et à Échap */
  document.addEventListener("click", function (event) {
    $$("details.drop[open]").forEach(function (drop) {
      if (!drop.contains(event.target)) drop.removeAttribute("open");
    });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    $$("details.drop[open]").forEach(function (drop) { drop.removeAttribute("open"); });
  });

  /* Envoi automatique (tri, onglets) */
  $$("[data-autosubmit]").forEach(function (input) {
    input.addEventListener("change", function () { input.form.requestSubmit(); });
  });

  /* Favoris, conservés sur l'appareil */
  var KEY = "louhsira:favoris";
  function readFavorites() {
    try {
      var value = JSON.parse(localStorage.getItem(KEY) || "[]");
      return Array.isArray(value) ? value.filter(Number.isInteger) : [];
    } catch (error) { return []; }
  }
  function paintFavorites() {
    var favorites = readFavorites();
    $$("[data-fav]").forEach(function (button) {
      var on = favorites.indexOf(Number(button.dataset.fav)) !== -1;
      button.setAttribute("aria-pressed", on ? "true" : "false");
      button.setAttribute("aria-label", on ? "Retirer des favoris" : "Ajouter aux favoris");
    });
    $$("[data-fav-count]").forEach(function (badge) {
      badge.textContent = favorites.length;
      badge.hidden = favorites.length === 0;
    });
    $$("[data-fav-link]").forEach(function (link) {
      var base = link.getAttribute("data-fav-link");
      link.href = favorites.length ? base + "?ids=" + favorites.join(",") : base;
    });
  }
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-fav]");
    if (!button) return;
    event.preventDefault();
    var id = Number(button.dataset.fav);
    var favorites = readFavorites();
    var index = favorites.indexOf(id);
    if (index === -1) favorites.push(id); else favorites.splice(index, 1);
    localStorage.setItem(KEY, JSON.stringify(favorites));
    paintFavorites();
  });
  paintFavorites();

  /* Page favoris ouverte sans identifiants : les ajouter à l'adresse */
  var favoritesPage = $("[data-favorites-page]");
  if (favoritesPage && !location.search && readFavorites().length) {
    location.replace(location.pathname + "?ids=" + readFavorites().join(","));
  }

  /* Partage */
  $$("[data-share]").forEach(function (button) {
    button.addEventListener("click", function () {
      var url = button.dataset.share;
      var label = $("span", button);
      if (navigator.share) {
        navigator.share({ title: document.title, url: url }).catch(function () {});
      } else if (navigator.clipboard) {
        navigator.clipboard.writeText(url).then(function () {
          if (label) label.textContent = "Lien copié";
        });
      } else {
        window.prompt("Copiez le lien de l’annonce :", url);
      }
    });
  });

  /* Visionneuse de photos */
  var lightbox = $("#lightbox");
  if (lightbox) {
    var sources = $$("[data-src]", lightbox).map(function (node) {
      return { src: node.dataset.src, alt: node.dataset.alt };
    });
    var image = $("img", lightbox);
    var counter = $("[data-counter]", lightbox);
    var current = 0;
    var show = function (index) {
      current = (index + sources.length) % sources.length;
      image.src = sources[current].src;
      image.alt = sources[current].alt;
      counter.textContent = (current + 1) + " / " + sources.length;
    };
    $$("[data-photo]").forEach(function (button) {
      button.addEventListener("click", function () {
        show(Number(button.dataset.photo));
        lightbox.showModal();
      });
    });
    $("[data-prev]", lightbox).addEventListener("click", function () { show(current - 1); });
    $("[data-next]", lightbox).addEventListener("click", function () { show(current + 1); });
    $("[data-close]", lightbox).addEventListener("click", function () { lightbox.close(); });
    lightbox.addEventListener("keydown", function (event) {
      if (event.key === "ArrowLeft") show(current - 1);
      if (event.key === "ArrowRight") show(current + 1);
    });
  }

  /* Cartes (Leaflet). Deux fonds sans clé d'accès : le plan OpenStreetMap (le plus détaillé pour
     Ouagadougou) et l'imagerie satellite Esri. Pour changer de fournisseur (MapTiler, Mapbox...
     avec une clé), il suffit de modifier BASES. */
  var BASES = {
    plan: {
      label: "Plan",
      layers: [{ url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", options: { maxZoom: 19, attribution: "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a>" } }]
    },
    satellite: {
      label: "Satellite",
      layers: [
        { url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", options: { maxZoom: 19, attribution: "Imagerie &copy; Esri" } },
        { url: "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", options: { maxZoom: 19, pane: "shadowPane" } }
      ]
    }
  };
  function baseMap(element, options) {
    var map = L.map(element, Object.assign({ zoomControl: false, scrollWheelZoom: false, attributionControl: true }, options));
    map.attributionControl.setPrefix(false);
    L.control.zoom({ position: "bottomright", zoomInTitle: "Zoom avant", zoomOutTitle: "Zoom arrière" }).addTo(map);
    L.control.scale({ position: "bottomleft", imperial: false }).addTo(map);

    var groups = {};
    Object.keys(BASES).forEach(function (key) {
      // OpenStreetMap refuse (403 « Access blocked ») les requêtes de tuiles sans Referer. Le site envoie
      // « Referrer-Policy: same-origin » (réglage Django) : on envoie donc l'origine, pour les tuiles seulement.
      groups[key] = L.layerGroup(BASES[key].layers.map(function (layer) {
        return L.tileLayer(layer.url, Object.assign({ referrerPolicy: "origin" }, layer.options));
      }));
    });
    var active = "plan";
    groups[active].addTo(map);

    // Bascule Plan / Satellite
    var Switch = L.Control.extend({
      options: { position: "topright" },
      onAdd: function () {
        var box = L.DomUtil.create("div", "map-switch");
        box.setAttribute("role", "group");
        box.setAttribute("aria-label", "Type de carte");
        Object.keys(BASES).forEach(function (key) {
          var button = L.DomUtil.create("button", "", box);
          button.type = "button";
          button.textContent = BASES[key].label;
          button.setAttribute("aria-pressed", key === active ? "true" : "false");
          L.DomEvent.on(button, "click", function (event) {
            L.DomEvent.stop(event);
            if (key === active) return;
            map.removeLayer(groups[active]);
            active = key;
            groups[active].addTo(map);
            box.classList.toggle("is-satellite", key === "satellite");
            Array.prototype.forEach.call(box.children, function (other) {
              other.setAttribute("aria-pressed", other.textContent === BASES[key].label ? "true" : "false");
            });
          });
        });
        L.DomEvent.disableClickPropagation(box);
        return box;
      }
    });
    new Switch().addTo(map);

    // La molette ne zoome qu'après un clic dans la carte : on ne bloque pas le défilement de la page
    map.on("click focus", function () { map.scrollWheelZoom.enable(); });
    map.on("mouseout blur", function () { map.scrollWheelZoom.disable(); });
    return map;
  }
  var resultsMap = $("#results-map");
  var pinsData = $("#map-pins");
  if (resultsMap && pinsData && window.L) {
    var pins = JSON.parse(pinsData.textContent);
    var map = baseMap(resultsMap, { scrollWheelZoom: false });
    var bounds = [];
    var seen = {};
    pins.forEach(function (pin) {
      // Plusieurs biens d'un même quartier : on les écarte légèrement
      var key = pin.lat + "," + pin.lng;
      var rank = seen[key] || 0;
      seen[key] = rank + 1;
      var position = [pin.lat + rank * 0.0018 * Math.cos(rank * 2.4), pin.lng + rank * 0.0022 * Math.sin(rank * 2.4)];
      var tag = document.createElement("span");
      tag.className = "pin";
      tag.textContent = pin.label;
      var link = document.createElement("a");
      link.href = pin.url;
      link.textContent = pin.title;
      L.marker(position, {
        icon: L.divIcon({ className: "pin-wrap", html: tag, iconSize: [0, 0] }),
        title: pin.title
      }).bindPopup(link).addTo(map);
      bounds.push(position);
    });
    if (bounds.length) map.fitBounds(bounds, { padding: [60, 60], maxZoom: 14 });
    else map.setView([12.3714, -1.5197], 12);
  }
  var locationMap = $("#location-map");
  if (locationMap && window.L) {
    var center = [Number(locationMap.dataset.lat), Number(locationMap.dataset.lng)];
    var local = baseMap(locationMap, {}).setView(center, 15);
    // Zone approximative : un disque léger (on ne donne pas l'adresse exacte) et un repère au centre
    L.circle(center, { radius: 400, color: "#c43e14", weight: 2, dashArray: "6 6", fillColor: "#f15b29", fillOpacity: 0.1, interactive: false }).addTo(local);
    var spot = document.createElement("span");
    spot.className = "map-spot";
    spot.innerHTML = "<i></i><b></b>";
    spot.querySelector("b").textContent = locationMap.dataset.label || "";
    L.marker(center, { icon: L.divIcon({ className: "map-spot-wrap", html: spot, iconSize: [0, 0] }), interactive: false, keyboard: false }).addTo(local);
  }
})();
