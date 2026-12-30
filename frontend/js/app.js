/* Route page initialization to the relevant workspace. */
async function init() {
  const page = document.body.dataset.page || "dashboard";
  if (page.startsWith("ai_")) await AIWorkspace.init(page);
  else if (window.BusinessWorkspace) await BusinessWorkspace.init(page);
}
init().catch(showError);
