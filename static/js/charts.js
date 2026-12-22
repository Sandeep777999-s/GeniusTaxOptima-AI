// Animated Chart.js visualisations tailored for the Dark AI Glassmorphism dashboard.
// Strictly renders real Flask backend JSON data.

const GLASS_TOOLTIP = {
  backgroundColor: "rgba(17, 11, 31, 0.94)",
  titleColor: "#f8fafc",
  bodyColor: "#e1d7ed",
  borderColor: "rgba(124, 230, 255, 0.45)",
  borderWidth: 1,
  padding: 11,
  cornerRadius: 10,
  displayColors: true,
};

const GLASS_GRID = { color: "rgba(193, 166, 235, 0.12)" };
const GLASS_TICK = { color: "#bdb0d2", font: { size: 11, family: "DM Sans, Segoe UI, sans-serif" } };

function makeVerticalGradient(ctx, topColor, bottomColor) {
  const grad = ctx.createLinearGradient(0, 0, 0, 280);
  grad.addColorStop(0, topColor);
  grad.addColorStop(1, bottomColor);
  return grad;
}

function renderRegimeComparisonChart(canvasId, oldTax, newTax, oldTakeHome, newTakeHome) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === "undefined") return;
  const ctx2d = canvas.getContext("2d");

  const taxGrad = makeVerticalGradient(ctx2d, "rgba(124, 230, 255, 0.90)", "rgba(158, 99, 238, 0.35)");
  const homeGrad = makeVerticalGradient(ctx2d, "rgba(139, 92, 246, 0.85)", "rgba(158, 99, 238, 0.25)");

  new Chart(canvas, {
    type: "bar",
    data: {
      labels: ["Old Tax Regime", "New Tax Regime"],
      datasets: [
        {
          label: "Total Annual Tax (₹)",
          data: [oldTax, newTax],
          backgroundColor: taxGrad,
          borderColor: "rgba(124, 230, 255, 0.85)",
          borderWidth: 1,
          borderRadius: 10,
          maxBarThickness: 62,
        },
        ...(oldTakeHome !== undefined && newTakeHome !== undefined
          ? [
              {
                label: "Net Take-Home Income (₹)",
                data: [oldTakeHome, newTakeHome],
                backgroundColor: homeGrad,
                borderColor: "rgba(167, 139, 250, 0.85)",
                borderWidth: 1,
                borderRadius: 10,
                maxBarThickness: 62,
              },
            ]
          : []),
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: {
        duration: 1050,
        easing: "easeOutQuart",
        delay: (context) => context.dataIndex * 110 + context.datasetIndex * 70,
      },
      plugins: {
        legend: {
          position: "top",
          labels: { color: "#e1d7ed", usePointStyle: true, boxWidth: 10, font: { size: 12 } },
        },
        tooltip: {
          ...GLASS_TOOLTIP,
          callbacks: {
            label: (item) => `${item.dataset.label}: ${formatINR(item.raw)}`,
          },
        },
      },
      scales: {
        y: {
          beginAtZero: true,
          ticks: { ...GLASS_TICK, callback: (val) => formatINR(val) },
          grid: GLASS_GRID,
          border: { display: false },
        },
        x: {
          ticks: { ...GLASS_TICK, color: "#e1d7ed", font: { weight: "600", size: 12 } },
          grid: { display: false },
          border: { display: false },
        },
      },
    },
  });
}

function renderDoughnutBreakdown(canvasId, labels, values, colors) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === "undefined") return;

  const filteredLabels = [];
  const filteredValues = [];
  const filteredColors = [];

  labels.forEach((lbl, idx) => {
    if (Number(values[idx]) > 0) {
      filteredLabels.push(lbl);
      filteredValues.push(Number(values[idx]));
      filteredColors.push(colors[idx % colors.length]);
    }
  });

  if (filteredValues.length === 0) return;

  new Chart(canvas, {
    type: "doughnut",
    data: {
      labels: filteredLabels,
      datasets: [
        {
          data: filteredValues,
          backgroundColor: filteredColors,
          borderWidth: 2,
          borderColor: "rgba(18, 11, 35, 0.9)",
          hoverOffset: 10,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "66%",
      animation: {
        animateRotate: true,
        animateScale: true,
        duration: 1150,
        easing: "easeOutQuart",
      },
      plugins: {
        legend: {
          position: "bottom",
          labels: { color: "#e1d7ed", usePointStyle: true, boxWidth: 10, padding: 14, font: { size: 11 } },
        },
        tooltip: {
          ...GLASS_TOOLTIP,
          callbacks: {
            label: (item) => `${item.label}: ${formatINR(item.raw)}`,
          },
        },
      },
    },
  });
}

function renderTaxComponentsChart(canvasId, oldRegime, newRegime) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === "undefined") return;
  const ctx2d = canvas.getContext("2d");

  new Chart(canvas, {
    type: "bar",
    data: {
      labels: ["Slab Tax", "87A Rebate", "Surcharge", "Cess (4%)", "Final Tax"],
      datasets: [
        {
          label: "Old Regime",
          data: [
            oldRegime.slab_tax,
            oldRegime.rebate_87a + oldRegime.rebate_marginal_relief,
            oldRegime.surcharge,
            oldRegime.cess,
            oldRegime.total_tax,
          ],
          backgroundColor: makeVerticalGradient(ctx2d, "rgba(167, 139, 250, 0.85)", "rgba(109, 40, 217, 0.30)"),
          borderColor: "rgba(167, 139, 250, 0.9)",
          borderWidth: 1,
          borderRadius: 7,
        },
        {
          label: "New Regime",
          data: [
            newRegime.slab_tax,
            newRegime.rebate_87a + newRegime.rebate_marginal_relief,
            newRegime.surcharge,
            newRegime.cess,
            newRegime.total_tax,
          ],
          backgroundColor: makeVerticalGradient(ctx2d, "rgba(124, 230, 255, 0.90)", "rgba(152, 89, 222, 0.35)"),
          borderColor: "rgba(124, 230, 255, 0.9)",
          borderWidth: 1,
          borderRadius: 7,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: {
        duration: 1000,
        easing: "easeOutQuart",
        delay: (context) => context.dataIndex * 80,
      },
      plugins: {
        legend: { position: "top", labels: { color: "#e1d7ed", usePointStyle: true, boxWidth: 10 } },
        tooltip: {
          ...GLASS_TOOLTIP,
          callbacks: { label: (item) => `${item.dataset.label}: ${formatINR(item.raw)}` },
        },
      },
      scales: {
        y: { beginAtZero: true, ticks: { ...GLASS_TICK, callback: (val) => formatINR(val) }, grid: GLASS_GRID, border: { display: false } },
        x: { ticks: GLASS_TICK, grid: { display: false }, border: { display: false } },
      },
    },
  });
}

function renderDeductionsComparisonChart(canvasId, oldDeductions, newDeductions) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === "undefined") return;
  const ctx2d = canvas.getContext("2d");

  new Chart(canvas, {
    type: "bar",
    data: {
      labels: ["Std. Ded.", "HRA & PT", "VI-A & 24(b)", "Total"],
      datasets: [
        {
          label: "Old Regime",
          data: [
            oldDeductions.standard_deduction,
            oldDeductions.salary_exemptions,
            oldDeductions.chapter_via_deductions,
            oldDeductions.total_deductions,
          ],
          backgroundColor: makeVerticalGradient(ctx2d, "rgba(139, 92, 246, 0.85)", "rgba(91, 33, 182, 0.28)"),
          borderColor: "rgba(167, 139, 250, 0.9)",
          borderWidth: 1,
          borderRadius: 7,
        },
        {
          label: "New Regime",
          data: [
            newDeductions.standard_deduction,
            newDeductions.salary_exemptions,
            newDeductions.chapter_via_deductions,
            newDeductions.total_deductions,
          ],
          backgroundColor: makeVerticalGradient(ctx2d, "rgba(158, 99, 238, 0.90)", "rgba(124, 230, 255, 0.30)"),
          borderColor: "rgba(96, 165, 250, 0.9)",
          borderWidth: 1,
          borderRadius: 7,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: {
        duration: 1000,
        easing: "easeOutQuart",
        delay: (context) => context.dataIndex * 85,
      },
      plugins: {
        legend: { position: "top", labels: { color: "#e1d7ed", usePointStyle: true, boxWidth: 10 } },
        tooltip: {
          ...GLASS_TOOLTIP,
          callbacks: { label: (item) => `${item.dataset.label}: ${formatINR(item.raw)}` },
        },
      },
      scales: {
        y: { beginAtZero: true, ticks: { ...GLASS_TICK, callback: (val) => formatINR(val) }, grid: GLASS_GRID, border: { display: false } },
        x: { ticks: GLASS_TICK, grid: { display: false }, border: { display: false } },
      },
    },
  });
}

function renderHistoryTrendChart(canvasId, trendData) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === "undefined" || !Array.isArray(trendData) || trendData.length === 0) return;
  const ctx2d = canvas.getContext("2d");

  new Chart(canvas, {
    type: "line",
    data: {
      labels: trendData.map((d) => (d.label.length > 18 ? d.label.slice(0, 18) + "…" : d.label)),
      datasets: [
        {
          label: "Old Regime Tax",
          data: trendData.map((d) => d.old_tax),
          borderColor: "#a78bfa",
          backgroundColor: makeVerticalGradient(ctx2d, "rgba(139, 92, 246, 0.28)", "rgba(139, 92, 246, 0.0)"),
          tension: 0.36,
          fill: true,
          pointRadius: 4,
          pointHoverRadius: 7,
          pointBackgroundColor: "#a78bfa",
          borderWidth: 2.2,
        },
        {
          label: "New Regime Tax",
          data: trendData.map((d) => d.new_tax),
          borderColor: "#7ce6ff",
          backgroundColor: makeVerticalGradient(ctx2d, "rgba(124, 230, 255, 0.28)", "rgba(124, 230, 255, 0.0)"),
          tension: 0.36,
          fill: true,
          pointRadius: 4,
          pointHoverRadius: 7,
          pointBackgroundColor: "#7ce6ff",
          borderWidth: 2.2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 1150, easing: "easeOutQuart" },
      plugins: {
        legend: { position: "top", labels: { color: "#e1d7ed", usePointStyle: true, boxWidth: 10 } },
        tooltip: {
          ...GLASS_TOOLTIP,
          callbacks: { label: (item) => `${item.dataset.label}: ${formatINR(item.raw)}` },
        },
      },
      scales: {
        y: { beginAtZero: true, ticks: { ...GLASS_TICK, callback: (val) => formatINR(val) }, grid: GLASS_GRID, border: { display: false } },
        x: { ticks: GLASS_TICK, grid: { display: false }, border: { display: false } },
      },
    },
  });
}
