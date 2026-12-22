// Live client-side preview & guided section navigation for the Income & Deductions forms.
// Official tax calculations ALWAYS run deterministically on the Python Flask backend.

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("taxCalculatorForm");
  if (!form) return;

  const num = (id) => {
    const el = document.getElementById(id);
    if (!el) return 0;
    const val = parseFloat(el.value);
    return Number.isFinite(val) && val > 0 ? val : 0;
  };

  function getActiveLimits() {
    const fy = document.getElementById("financial_year")?.value;
    if (window.FY_LIMITS && fy && window.FY_LIMITS[fy]) {
      return window.FY_LIMITS[fy];
    }
    return {
      section_80c: 150000,
      section_80ccd_1b: 50000,
      section_80d_self_normal: 25000,
      section_80d_self_senior: 50000,
      section_80d_parents_normal: 25000,
      section_80d_parents_senior: 50000,
      section_24b_self_occupied: 200000,
      nps_80ccd_2_old_private_pct: 0.1,
      nps_80ccd_2_old_govt_pct: 0.14,
      nps_80ccd_2_new_private_pct: 0.14,
      nps_80ccd_2_new_govt_pct: 0.14,
    };
  }

  function updateCapBadges() {
    const limits = getActiveLimits();
    const age = document.getElementById("age_category")?.value || "below_60";
    const emp = document.getElementById("employment_type")?.value || "private";
    const parentsSenior = document.getElementById("parents_senior")?.checked || false;
    const isSelfSenior = age === "60_to_80" || age === "above_80";

    const setBadge = (id, txt) => {
      const el = document.getElementById(id);
      if (el) el.textContent = txt;
    };

    setBadge("cap80c", `Max ${formatINR(limits.section_80c)}`);
    setBadge("cap80ccd1b", `Max ${formatINR(limits.section_80ccd_1b)}`);
    setBadge("cap24b", `Max ${formatINR(limits.section_24b_self_occupied)}`);
    setBadge("cap80dSelf", `Max ${formatINR(isSelfSenior ? limits.section_80d_self_senior : limits.section_80d_self_normal)}`);
    setBadge("cap80dParents", `Max ${formatINR(parentsSenior ? limits.section_80d_parents_senior : limits.section_80d_parents_normal)}`);

    const oldPct = Math.round((emp === "govt" ? limits.nps_80ccd_2_old_govt_pct : limits.nps_80ccd_2_old_private_pct) * 100);
    const newPct = Math.round((emp === "govt" ? limits.nps_80ccd_2_new_govt_pct : limits.nps_80ccd_2_new_private_pct) * 100);
    setBadge("cap80ccd2", `Old: ${oldPct}% | New: ${newPct}%`);
  }

  function updateLivePreview() {
    const limits = getActiveLimits();
    const basic = num("basic_salary");
    const da = num("da_salary");
    const hra = num("hra_received");
    const special = num("special_allowance");
    const bonus = num("bonus_other_salary");
    const rentPaid = num("annual_rent_paid");
    const isMetro = document.getElementById("is_metro")?.checked || false;

    const grossSalary = basic + da + hra + special + bonus;
    const business = num("business_income");
    const netRental = num("rental_income") * 0.7;
    const savingsInt = num("savings_interest");
    const fdInt = num("fd_interest");
    const otherInc = num("other_income");
    const otherTotal = business + netRental + savingsInt + fdInt + otherInc;
    const grossTotal = grossSalary + otherTotal;

    // Live HRA exemption estimate (Section 10(13A))
    const basicPlusDa = basic + da;
    let hraExemption = 0;
    if (basicPlusDa > 0 && hra > 0 && rentPaid > 0) {
      const cond1 = hra;
      const cond2 = Math.max(0, rentPaid - 0.1 * basicPlusDa);
      const cond3 = (isMetro ? 0.5 : 0.4) * basicPlusDa;
      hraExemption = Math.min(cond1, cond2, cond3);
    }

    const deductionsEntered =
      Math.min(num("deduction_80c"), limits.section_80c) +
      Math.min(num("deduction_80ccd_1b"), limits.section_80ccd_1b) +
      num("employer_nps") +
      num("deduction_80d_self") +
      num("deduction_80d_parents") +
      Math.min(num("home_loan_interest_24b"), limits.section_24b_self_occupied) +
      num("deduction_80e") +
      num("deduction_80g");

    const setTxt = (id, text) => {
      const el = document.getElementById(id);
      if (el) el.textContent = text;
    };

    setTxt("previewGrossSalary", formatINR(grossSalary));
    setTxt("previewOtherIncome", formatINR(otherTotal));
    setTxt("previewGrossTotal", formatINR(grossTotal));
    setTxt("previewHraExemption", formatINR(hraExemption));
    setTxt("previewDeductions", formatINR(deductionsEntered));

    // Update FY rule note & standard deductions
    const fySelect = document.getElementById("financial_year");
    const fy = fySelect?.value;
    if (fy && window.FY_NOTES) {
      setTxt("fyRulesNote", window.FY_NOTES[fy] || "");
    }
    if (fy && window.FY_STD_DED && window.FY_STD_DED[fy]) {
      setTxt("previewStdOld", formatINR(window.FY_STD_DED[fy].old));
      setTxt("previewStdNew", formatINR(window.FY_STD_DED[fy].new));
    }

    updateCapBadges();
  }

  // Smooth step navigation tabs
  document.querySelectorAll("[data-step-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-step-target");
      const targetEl = document.getElementById(targetId);
      if (targetEl) {
        targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      document.querySelectorAll("[data-step-target]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
    });
  });

  // Update active tab pill on manual scroll
  const sections = ["section-profile", "section-salary", "section-other-income", "section-deductions"];
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          document.querySelectorAll("[data-step-target]").forEach((b) => {
            b.classList.toggle("active", b.getAttribute("data-step-target") === entry.target.id);
          });
        }
      });
    },
    { rootMargin: "-25% 0px -60% 0px" }
  );
  sections.forEach((id) => {
    const el = document.getElementById(id);
    if (el) observer.observe(el);
  });

  // Sample data quick-fill button (explicitly triggered by user for demos/testing)
  const demoFillBtn = document.getElementById("fillDemoBtn");
  if (demoFillBtn) {
    demoFillBtn.addEventListener("click", () => {
      const sample = {
        label: "Sample Salaried Plan",
        basic_salary: 720000,
        da_salary: 0,
        hra_received: 360000,
        special_allowance: 300000,
        bonus_other_salary: 120000,
        annual_rent_paid: 300000,
        professional_tax: 2400,
        business_income: 0,
        rental_income: 0,
        savings_interest: 12000,
        fd_interest: 18000,
        other_income: 0,
        deduction_80c: 150000,
        deduction_80ccd_1b: 50000,
        employer_nps: 50000,
        deduction_80d_self: 25000,
        deduction_80d_parents: 30000,
        home_loan_interest_24b: 0,
        deduction_80e: 0,
        deduction_80g: 0,
      };
      Object.entries(sample).forEach(([id, val]) => {
        const el = document.getElementById(id);
        if (el) el.value = val;
      });
      const metro = document.getElementById("is_metro");
      if (metro) metro.checked = true;
      updateLivePreview();
    });
  }

  // Ensure Reset button also refreshes live preview back to zero
  form.addEventListener("reset", () => {
    setTimeout(updateLivePreview, 0);
  });

  form.addEventListener("input", updateLivePreview);
  form.addEventListener("change", updateLivePreview);
  updateLivePreview();
});
