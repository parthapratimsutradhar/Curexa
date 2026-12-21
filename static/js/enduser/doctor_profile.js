(function () {
  "use strict";

  const image = document.getElementById("doctorProfileImage");
  if (image && window.CurexaUI) {
    window.CurexaUI.setImageFallback(image);
  }
})();
