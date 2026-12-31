(function () {
  "use strict";
  if (location.protocol === "file:") return;
  var nodes = document.querySelectorAll("[data-seo-summary]");
  if (!nodes.length || !window.fetch) return;
  fetch("/api/summary.json", {cache: "no-cache"}).then(function (r) {
    if (!r.ok) throw new Error("summary unavailable");
    return r.json();
  }).then(function (s) {
    if (!s || typeof s.total !== "number" || !s.latest_flight) return;
    var l = s.latest_flight;
    nodes.forEach(function (n) {
      var text = document.createDocumentFragment();
      function span(value, cls) {
        var e = document.createElement("span");
        e.textContent = value;
        if (cls) e.className = cls;
        return e;
      }
      var count = document.createElement("strong");
      count.dataset.seoTotal = "1";
      count.textContent = s.total + " flights";
      text.appendChild(count);
      text.appendChild(document.createTextNode(": " + s.webcast_read + " webcast-read flights, " + s.nasa_flight_report + " NASA flight-report replays and " + s.shuttle_planned + " Space Shuttle planned-ascent replays. Latest flight: "));
      var a = document.createElement("a");
      a.href = "/flights/" + encodeURIComponent(l.id) + "/";
      a.style.color = "inherit";
      a.textContent = l.name;
      text.appendChild(a);
      text.appendChild(document.createTextNode(" on " + l.date + " UTC. Site build date: "));
      var time = document.createElement("time");
      var b = String(s.build || "");
      var date = b.slice(0, 4) + "-" + b.slice(4, 6) + "-" + b.slice(6, 8);
      time.setAttribute("data-seo-build", "");
      time.textContent = date;
      text.appendChild(time);
      text.appendChild(document.createTextNode("."));
      var p = n.querySelector("[data-seo-text]");
      if (p) { p.textContent = ""; p.appendChild(text); }
    });
  }).catch(function () { /* Keep the statistics already present in the HTML. */ });
})();
