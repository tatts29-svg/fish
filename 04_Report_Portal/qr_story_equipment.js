/* The company preview keeps asset rows and their actions together under the product they identify. */
window.QRStoryEquipment = (() => {
  "use strict";

  function productGroups(items, images) {
    const groups = new Map();
    for (const asset of items) {
      // An identical description alone may cover different variants. A published photo
      // or explicit variant must agree before two labels can share a product heading.
      const image = images?.[asset.item] || "";
      const variant = asset.variant || asset.product_variant || "";
      const key = asset.name && (image || variant)
        ? JSON.stringify([asset.name, variant, Boolean(asset.mmg_owned), image]) : asset;
      if (!groups.has(key)) groups.set(key, {name:asset.name || "Equipment", items:[]});
      groups.get(key).items.push(asset);
    }
    return [...groups.values()];
  }

  function mount(holder, group, report, gearTable) {
    const products = productGroups(group.items, report.product_art);
    if (!products.some(product => product.items.length > 1)) {
      gearTable(holder, group, report, true);
      return;
    }
    // The existing text search indexes asset rows in DOM order. Reorder only this
    // holder's display projection, preserving the full original report and PDF.
    group.items = products.flatMap(product => product.items);
    for (const product of products) {
      const section = document.createElement("section");
      section.className = "sp-holder-product";
      const heading = document.createElement("h3");
      const title = document.createElement("span");
      title.textContent = product.name;
      const count = document.createElement("span");
      count.className = "badge sp-product-count";
      count.textContent = product.items.length + (product.items.length === 1 ? " asset" : " assets");
      heading.append(title, count);
      section.append(heading);
      gearTable(section, product, report, false, true);
      holder.append(section);
    }
  }

  return {mount};
})();
