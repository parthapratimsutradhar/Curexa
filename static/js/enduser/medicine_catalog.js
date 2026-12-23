(function () {
  "use strict";

  const configNode = document.getElementById("medicineCatalog");
  const config = configNode ? configNode.dataset : null;
  const filters = document.getElementById("medicineFilters");
  if (!config || !filters) return;

  const search = document.getElementById("medicineSearch");
  const category = document.getElementById("medicineCategory");
  const sort = document.getElementById("medicineSort");
  const stock = document.getElementById("medicineStock");
  const prescription = document.getElementById("medicinePrescription");
  const loading = document.getElementById("medicineLoading");
  const error = document.getElementById("medicineError");
  const empty = document.getElementById("medicineEmpty");
  const grid = document.getElementById("medicineGrid");
  const pagination = document.getElementById("medicinePagination");
  const count = document.getElementById("medicineResultCount");
  const pageLabel = document.getElementById("medicinePageLabel");
  let page = 1;
  let lastData = null;
  let debounceTimer;
  search.value = new URLSearchParams(window.location.search).get("search") || "";

  function imageUrl(images) {
    if (!Array.isArray(images) || !images.length) return config.fallbackImage;
    const first = images[0];
    if (typeof first === "string") return first;
    return first.url || first.secure_url || config.fallbackImage;
  }

  function makeBadge(text, className) {
    const badge = document.createElement("span");
    badge.className = "cx-badge " + className;
    badge.textContent = text;
    return badge;
  }

  function productCard(medicine) {
    const card = document.createElement("article");
    card.className = "cx-card cx-product-card";
    const image = document.createElement("img");
    image.className = "cx-product-image";
    image.src = imageUrl(medicine.medicine_images);
    image.alt = medicine.name;
    image.dataset.fallback = config.fallbackImage;
    window.CurexaUI.setImageFallback(image);

    const title = document.createElement("h2");
    title.className = "cx-product-title mt-3";
    title.textContent = medicine.name;

    const description = document.createElement("p");
    description.className = "cx-product-description";
    description.textContent = medicine.description || medicine.salt_composition || "Product details are available on the medicine page.";

    const badges = document.createElement("div");
    badges.className = "cx-product-meta mb-2";
    if (medicine.is_prescription_required) {
      badges.appendChild(makeBadge("Prescription required", "cx-badge-warning"));
    } else {
      badges.appendChild(makeBadge("No prescription required", "cx-badge-neutral"));
    }
    const stockState = medicine.stock_status || (medicine.in_stock ? "IN_STOCK" : "OUT_OF_STOCK");
    const stockLabels = {
      IN_STOCK: ["In stock", "cx-badge-success"],
      LOW_STOCK: ["Low stock", "cx-badge-warning"],
      OUT_OF_STOCK: ["Out of stock", "cx-badge-danger"]
    };
    const stockBadge = stockLabels[stockState] || stockLabels.OUT_OF_STOCK;
    badges.appendChild(makeBadge(stockBadge[0], stockBadge[1]));

    const price = document.createElement("p");
    price.className = "fw-bold mb-2";
    price.textContent = window.CurexaUI.formatINR(medicine.retail_price);

    const actions = document.createElement("div");
    actions.className = "cx-product-actions";
    const details = document.createElement("a");
    details.className = "cx-btn cx-btn-secondary cx-btn-sm";
    details.href = config.detailsUrl + "?id=" + encodeURIComponent(medicine.id);
    details.textContent = "Details";

    const add = document.createElement("button");
    add.type = "button";
    add.className = "cx-btn cx-btn-primary cx-btn-sm";
    add.dataset.action = "add";
    add.dataset.medicineId = medicine.id;
    add.textContent = "Add to cart";
    add.disabled = !medicine.in_stock;
    actions.append(details, add);
    card.append(image, badges, title, description, price, actions);
    return card;
  }

  function requestUrl() {
    const url = new URL(config.apiUrl, window.location.origin);
    url.searchParams.set("page", String(page));
    url.searchParams.set("page_size", "12");
    if (search.value.trim()) url.searchParams.set("search", search.value.trim());
    if (category.value) url.searchParams.set("category", category.value);
    if (prescription.value) url.searchParams.set("prescription_required", prescription.value);
    if (stock.value) url.searchParams.set("stock_status", stock.value);
    if (sort.value === "name") url.searchParams.set("ordering", "name");
    if (sort.value === "price-low") url.searchParams.set("ordering", "retail_price");
    if (sort.value === "price-high") url.searchParams.set("ordering", "-retail_price");
    return url.pathname + url.search;
  }

  async function loadMedicines() {
    loading.hidden = false;
    loading.setAttribute("aria-busy", "true");
    grid.replaceChildren();
    error.hidden = true;
    empty.hidden = true;
    pagination.hidden = true;
    try {
      const data = await window.CurexaUI.api(requestUrl());
      if (!data) return;
      lastData = data;
      loading.hidden = true;
      loading.setAttribute("aria-busy", "false");
      count.textContent = data.count + (data.count === 1 ? " medicine" : " medicines");
      data.results.forEach(medicine => grid.appendChild(productCard(medicine)));
      empty.hidden = data.results.length > 0;
      pagination.hidden = !data.count;
      pageLabel.textContent = "Page " + page + " of " + Math.max(1, Math.ceil(data.count / 12));
      document.getElementById("previousPage").disabled = !data.previous;
      document.getElementById("nextPage").disabled = !data.next;
    } catch (requestError) {
      loading.hidden = true;
      loading.setAttribute("aria-busy", "false");
      error.hidden = false;
      count.textContent = "";
    }
  }

  filters.addEventListener("submit", event => event.preventDefault());
  search.addEventListener("input", () => {
    window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(() => { page = 1; loadMedicines(); }, 250);
  });
  [category, sort, stock, prescription].forEach(input => input.addEventListener("change", () => {
    page = 1;
    loadMedicines();
  }));
  document.getElementById("retryMedicines").addEventListener("click", loadMedicines);
  document.getElementById("clearMedicineFilters").addEventListener("click", () => {
    filters.reset();
    page = 1;
    loadMedicines();
  });
  document.getElementById("previousPage").addEventListener("click", () => {
    if (lastData && lastData.previous && page > 1) {
      page -= 1;
      loadMedicines();
    }
  });
  document.getElementById("nextPage").addEventListener("click", () => {
    if (lastData && lastData.next) {
      page += 1;
      loadMedicines();
    }
  });
  grid.addEventListener("click", async event => {
    const button = event.target.closest("[data-action='add']");
    if (!button) return;
    button.disabled = true;
    try {
      const cart = await window.CurexaUI.addCartItem(button.dataset.medicineId, 1);
      if (cart) window.CurexaUI.toast.success("Medicine added to your cart.");
    } catch (_) {
      // CurexaUI.api reports request errors to the patient.
    } finally {
      button.disabled = false;
    }
  });

  loadMedicines();
})();
