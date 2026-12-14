/* Connection config pre-bundled in native desktop installers; floating import pill removed for retail UX. */
(function () {
  var el = typeof document !== "undefined" && document.getElementById("desktopConfigImportWrap");
  if (el && el.parentNode) {
    el.parentNode.removeChild(el);
  }
})();
