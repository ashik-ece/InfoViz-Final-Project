// F swaps the map between the shown and the pinned colouring, unless the keystroke belongs to a form control.
document.addEventListener("keydown", (e) => {
  if (e.key.toLowerCase() !== "f" || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.target.closest("input:not([type=radio]), textarea, select, [contenteditable], [role=listbox], [aria-haspopup]")) return;
  document.getElementById("flick")?.click();
});
