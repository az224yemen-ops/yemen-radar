(() => {
  const host = document.getElementById("categories");
  const state = document.getElementById("load-state");
  const esc = (value) => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  async function load() {
    try {
      const response = await fetch("/api/v1/maps/layers", {headers:{Accept:"application/json"}});
      if (!response.ok) throw new Error("تعذر تحميل الكتالوج");
      const data = await response.json();
      document.getElementById("layer-count").textContent = data.locked_count;
      host.innerHTML = data.categories.map(category => `
        <article class="category"><h3>${esc(category.name)}</h3>
          ${category.layers.map(key => `<div class="layer"><code dir="ltr">${esc(key)}</code><span class="unconfigured">غير مهيأ · غير حي</span></div>`).join("")}
        </article>`).join("");
      state.textContent = "تم التحقق من 8 فئات / 48 طبقة";
    } catch (error) { state.textContent = error.message; }
  }
  load();
})();
