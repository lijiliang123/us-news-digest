(function () {
  "use strict";

  const root = document.documentElement;
  const searchInput = document.getElementById("searchInput");

  function applyLang(lang) {
    const normalized = lang === "en" ? "en" : "zh";
    root.setAttribute("data-lang", normalized);
    root.setAttribute("lang", normalized === "en" ? "en" : "zh-CN");
    if (searchInput) {
      const ph = searchInput.getAttribute(
        normalized === "en" ? "data-placeholder-en" : "data-placeholder-zh"
      );
      if (ph) searchInput.setAttribute("placeholder", ph);
    }
  }

  const urlParams = new URLSearchParams(window.location.search);
  const queryLang = urlParams.get("lang");
  const savedLang = localStorage.getItem("us-news-lang");
  if (queryLang === "en" || queryLang === "zh") {
    applyLang(queryLang);
  } else if (savedLang === "en" || savedLang === "zh") {
    applyLang(savedLang);
  } else {
    applyLang("zh");
  }

  const langToggle = document.getElementById("langToggle");
  if (langToggle) {
    langToggle.addEventListener("click", () => {
      const current = root.getAttribute("data-lang") === "en" ? "en" : "zh";
      const next = current === "en" ? "zh" : "en";
      applyLang(next);
      localStorage.setItem("us-news-lang", next);
    });
  }

  const savedTheme = localStorage.getItem("us-news-theme");
  if (savedTheme === "dark" || savedTheme === "light") {
    root.setAttribute("data-theme", savedTheme);
  } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    root.setAttribute("data-theme", "dark");
  }

  const themeToggle = document.getElementById("themeToggle");
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const current = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
      const next = current === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      localStorage.setItem("us-news-theme", next);
    });
  }

  const dateSelect = document.getElementById("dateSelect");
  if (dateSelect) {
    dateSelect.addEventListener("change", (e) => {
      const targetDate = e.target.value;
      const basePath = dateSelect.getAttribute("data-base-path") || "./";
      if (!targetDate) return;
      if (dateSelect.selectedIndex === 0) {
        window.location.href = basePath + "index.html";
      } else {
        window.location.href = basePath + "archive/" + targetDate + ".html";
      }
    });
  }

  let activeFilter = "all";
  const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));
  const sections = Array.from(document.querySelectorAll(".category-section"));
  const cards = Array.from(document.querySelectorAll(".news-card"));
  const clearBtn = document.getElementById("clearSearch");
  const emptyState = document.getElementById("emptyFilterState");
  const resetBtn = document.getElementById("resetFilters");

  function applyFilters() {
    const keyword = (searchInput ? searchInput.value : "").trim().toLowerCase();
    if (clearBtn) {
      clearBtn.hidden = keyword.length === 0;
    }

    let visibleCardsTotal = 0;

    sections.forEach((sec) => {
      const secCat = sec.getAttribute("data-section-cat");
      const secCards = Array.from(sec.querySelectorAll(".news-card"));
      let visibleInSec = 0;

      secCards.forEach((card) => {
        const cardCat = card.getAttribute("data-cat");
        const imp = card.getAttribute("data-importance");
        const hay = card.getAttribute("data-search") || "";

        const matchTab =
          activeFilter === "all" ||
          (activeFilter === "headline" && imp === "headline") ||
          activeFilter === cardCat;

        const matchSearch = !keyword || hay.includes(keyword);
        const show = matchTab && matchSearch;
        card.hidden = !show;
        if (show) {
          visibleInSec += 1;
          visibleCardsTotal += 1;
        }
      });

      const showSection =
        (activeFilter === "all" || activeFilter === "headline" || activeFilter === secCat) &&
        (visibleInSec > 0 || (secCards.length === 0 && !keyword && activeFilter !== "headline"));
      sec.hidden = !showSection;
    });

    if (emptyState) {
      emptyState.hidden = visibleCardsTotal > 0 || cards.length === 0;
    }
  }

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.getAttribute("data-filter") || "all";
      tabBtns.forEach((b) => b.classList.toggle("active", b === btn));
      applyFilters();
    });
  });

  document.querySelectorAll("[data-jump-cat]").forEach((cardBtn) => {
    cardBtn.addEventListener("click", () => {
      const cat = cardBtn.getAttribute("data-jump-cat");
      const matchingTab = tabBtns.find((b) => b.getAttribute("data-filter") === cat);
      if (matchingTab) {
        matchingTab.click();
        const target = document.getElementById("sec-" + cat);
        if (target) {
          target.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    });
  });

  if (searchInput) {
    searchInput.addEventListener("input", applyFilters);
  }
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      if (searchInput) searchInput.value = "";
      applyFilters();
    });
  }
  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      activeFilter = "all";
      tabBtns.forEach((b) => b.classList.toggle("active", b.getAttribute("data-filter") === "all"));
      if (searchInput) searchInput.value = "";
      applyFilters();
    });
  }
})();
