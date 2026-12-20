// Tiny translation helper for the static scripts. The server writes the Spanish translations of the
// texts used by these scripts into window.I18N (it is empty in English), so t("English text")
// returns the translation when there is one and the English text otherwise.
function t(text) {
  return (window.I18N && window.I18N[text]) || text;
}
