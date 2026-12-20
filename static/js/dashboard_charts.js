// Dashboard charts (Admin and Employer): time range buttons, charts that slide with arrows and dots,
// and "+N in this period" under each tile.
//
// All numbers come from the page itself (json_script "dashboard-data"), so changing the range needs no reload.
// Each chart is described on its <canvas>:
//   data-kind     line | bar | stacked | hbar (hbar = horizontal bars, one per name, e.g. per vacancy)
//   data-series   the series to draw, e.g. "job_seekers,employers" (for hbar: the list's name, e.g. "by_vacancy")
//   data-names    what each series is called, e.g. "Job seekers|Employers"
//   data-colours  one colour per series, e.g. "#1b6f7f,#6cc9d6"
// A slide can set data-unit to show its own text in the header instead of "per day / week / month".
(function () {
  "use strict";
  var source = document.getElementById("dashboard-data");
  var track = document.getElementById("chart-track");
  if (!source || !track || !window.Chart) return;
  var data = JSON.parse(source.textContent).ranges;

  var INK = "#6c6a64", GRID = "#e7e7e7", AXIS = "#c2c2c2";
  var VIEWING = { all: "Viewing all time", year: "Viewing the last 12 months",
                  month: "Viewing the last 30 days", week: "Viewing the last 7 days" };
  var slides = Array.prototype.slice.call(track.children);

  function options(kind) {
    var stacked = kind === "stacked", sideways = kind === "hbar";
    var valueAxis = { beginAtZero: true, stacked: stacked, grid: { color: GRID }, border: { display: false },
                      ticks: { color: INK, precision: 0 } };
    var nameAxis = { stacked: stacked, grid: { display: false }, border: { color: AXIS },
                     ticks: { color: INK, maxRotation: 0, autoSkip: !sideways } };
    return {
      responsive: true, maintainAspectRatio: false, indexAxis: sideways ? "y" : "x",
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false } },
      scales: sideways ? { x: valueAxis, y: nameAxis } : { x: nameAxis, y: valueAxis }
    };
  }

  function dataset(kind, name, colour, index, count) {
    if (kind === "line") {
      var dashed = index > 0;   // the second line is dashed with diamond points, so it is not told apart by colour alone
      return { label: name, data: [], borderColor: colour, backgroundColor: colour, borderWidth: 2, tension: 0.3,
               pointRadius: 3, pointBackgroundColor: colour, pointStyle: dashed ? "rectRot" : "circle",
               borderDash: dashed ? [4, 3] : [] };
    }
    var set = { label: name, data: [], backgroundColor: colour, borderRadius: 4,
                maxBarThickness: kind === "bar" && count > 1 ? 14 : 24 };
    if (kind === "stacked") {   // a thin white gap between stacked parts; only the top part is rounded
      var top = index === count - 1;
      set.borderRadius = top ? { topLeft: 4, topRight: 4 } : 0;
      if (!top) { set.borderColor = "#fff"; set.borderWidth = { top: 2 }; }
    }
    return set;
  }

  var charts = slides.map(function (slide) {
    var canvas = slide.querySelector("canvas");
    var kind = canvas.dataset.kind;
    var keys = canvas.dataset.series.split(",");
    var names = (canvas.dataset.names || "").split("|");
    var colours = canvas.dataset.colours.split(",");
    var sets = kind === "hbar" ? [dataset(kind, names[0], colours[0], 0, 1)]
             : keys.map(function (key, i) { return dataset(kind, names[i], colours[i], i, keys.length); });
    return { slide: slide, kind: kind, keys: keys, empty: slide.querySelector(".chart-empty"),
             chart: new Chart(canvas, { type: kind === "line" ? "line" : "bar",
                                        data: { labels: [], datasets: sets }, options: options(kind) }) };
  });

  // ---- Time range ----
  var buttons = document.querySelectorAll(".range-seg button");
  var rangeName = "all";
  function unitText(index) {
    return slides[index].dataset.unit || data[rangeName].unit;
  }
  function showRange(name) {
    var range = data[name];
    rangeName = name;
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.range === name ? "true" : "false"); });
    document.getElementById("range-viewing").textContent = VIEWING[name];
    document.getElementById("chart-unit").textContent = unitText(current);
    charts.forEach(function (item) {
      var chart = item.chart, total = 0;
      if (item.kind === "hbar") {
        var list = range[item.keys[0]];
        chart.data.labels = list.labels;
        chart.data.datasets[0].data = list.values;
      } else {
        chart.data.labels = range.labels;
        item.keys.forEach(function (key, j) { chart.data.datasets[j].data = range.series[key]; });
      }
      chart.data.datasets.forEach(function (s) { s.data.forEach(function (n) { total += n; }); });
      if (item.empty) item.empty.hidden = total > 0;   // "Nothing in this period yet" over an empty chart
      chart.update();
      chart.canvas.setAttribute("aria-label", item.slide.dataset.title + ", " + VIEWING[name].toLowerCase() + ". " +
        (total ? chart.data.datasets.map(function (s) {
          return s.label + ": " + s.data.map(function (n, i) { return chart.data.labels[i] + " " + n; }).join(", ");
        }).join(". ") : "Nothing in this period yet") + ".");
    });
    document.querySelectorAll("[data-added]").forEach(function (el) {
      var n = range.added[el.dataset.added];
      el.textContent = name === "all" ? "" : "+" + n + " in this period";
    });
  }
  buttons.forEach(function (b) { b.addEventListener("click", function () { showRange(b.dataset.range); }); });

  // ---- Slider: arrows on each side, dots underneath, wraps from the last chart back to the first ----
  var dots = document.getElementById("chart-dots");
  var current = 0;
  track.style.width = (slides.length * 100) + "%";
  slides.forEach(function (slide, i) {
    slide.style.width = (100 / slides.length) + "%";
    var dot = document.createElement("button");
    dot.type = "button";
    dot.className = "chart-dot";
    dot.setAttribute("aria-label", "Show " + slide.dataset.title);
    dot.addEventListener("click", function () { go(i); });
    dots.appendChild(dot);
  });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) track.style.transition = "none";
  function go(index) {
    current = (index + slides.length) % slides.length;
    track.style.transform = "translateX(-" + (current * 100 / slides.length) + "%)";
    document.getElementById("chart-title").textContent = slides[current].dataset.title;
    document.getElementById("chart-unit").textContent = unitText(current);
    slides.forEach(function (slide, i) { slide.setAttribute("aria-hidden", i === current ? "false" : "true"); });
    Array.prototype.forEach.call(dots.children, function (dot, i) {
      dot.setAttribute("aria-current", i === current ? "true" : "false");
    });
  }
  document.getElementById("chart-prev").addEventListener("click", function () { go(current - 1); });
  document.getElementById("chart-next").addEventListener("click", function () { go(current + 1); });

  showRange("all");
  go(0);
})();
