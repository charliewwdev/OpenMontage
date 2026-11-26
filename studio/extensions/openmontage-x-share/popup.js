const el = document.getElementById("autoPost");
chrome.storage.sync.get({ autoPost: true }, (v) => {
  el.checked = v.autoPost !== false;
});
el.addEventListener("change", () => {
  chrome.storage.sync.set({ autoPost: el.checked });
});
