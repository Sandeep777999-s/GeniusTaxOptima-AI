// Shared desktop UI helpers for delete confirmation modal, tooltips, and INR formatting.

function formatINR(value) {
  const num = Math.round(Number(value) || 0);
  return "₹" + num.toLocaleString("en-IN");
}

document.addEventListener("DOMContentLoaded", () => {
  // Enable Bootstrap tooltips everywhere they are declared
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((el) => {
    new bootstrap.Tooltip(el);
  });

  // Wire history delete confirmation modal
  const deleteModalEl = document.getElementById("deleteConfirmModal");
  if (deleteModalEl) {
    deleteModalEl.addEventListener("show.bs.modal", (event) => {
      const trigger = event.relatedTarget;
      if (!trigger) return;
      const actionUrl = trigger.getAttribute("data-delete-url");
      const label = trigger.getAttribute("data-delete-label") || "this calculation";
      const form = document.getElementById("deleteConfirmForm");
      const text = document.getElementById("deleteConfirmLabel");
      if (form && actionUrl) form.action = actionUrl;
      if (text) text.textContent = label;
    });
  }

  // Auto-dismiss non-danger flash alerts after 5 seconds
  document.querySelectorAll(".alert.auto-dismiss").forEach((alertEl) => {
    setTimeout(() => {
      const bsAlert = bootstrap.Alert.getOrCreateInstance(alertEl);
      bsAlert.close();
    }, 5000);
  });
});
