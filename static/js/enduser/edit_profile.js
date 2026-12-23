(function () {
  "use strict";

  const form = document.getElementById("patientProfileForm");
  if (!form) return;

  const submitButton = document.getElementById("saveProfile");
  const status = document.getElementById("profileSaveStatus");
  const pictureInput = form.querySelector("#id_profile_picture");
  const picturePreview = document.getElementById("profilePhotoPreview");
  const picturePlaceholder = document.getElementById("profilePhotoPlaceholder");
  const pictureStatus = document.getElementById("profilePhotoStatus");
  const removePictureInput = form.querySelector("#id_remove_profile_picture");
  const removePictureButton = document.getElementById("removeProfilePhoto");
  let previewUrl = null;

  if (
    pictureInput &&
    picturePreview &&
    picturePlaceholder &&
    pictureStatus &&
    removePictureInput &&
    removePictureButton
  ) {
    const originalSrc = picturePreview.dataset.originalSrc || "";
    const showDefaultPreview = statusText => {
      picturePreview.removeAttribute("src");
      picturePreview.hidden = true;
      picturePlaceholder.hidden = false;
      pictureStatus.textContent = statusText;
    };
    const restoreSavedPreview = () => {
      if (removePictureInput.value.toLowerCase() === "true") {
        showDefaultPreview("Photo will be removed when you save.");
        return;
      }
      if (originalSrc) {
        picturePreview.src = originalSrc;
        picturePreview.hidden = false;
        picturePlaceholder.hidden = true;
        pictureStatus.textContent = "Current photo";
      } else {
        showDefaultPreview("No photo selected");
      }
    };

    removePictureButton.hidden = !originalSrc;
    if (removePictureInput.value.toLowerCase() === "true") {
      restoreSavedPreview();
    }

    pictureInput.addEventListener("change", () => {
      const file = pictureInput.files && pictureInput.files[0];
      if (!file) {
        if (previewUrl) {
          URL.revokeObjectURL(previewUrl);
          previewUrl = null;
        }
        restoreSavedPreview();
        removePictureButton.hidden = !originalSrc;
        return;
      }

      if (file.type && !file.type.startsWith("image/")) {
        pictureStatus.textContent = "Select an image file.";
        return;
      }

      if (previewUrl) URL.revokeObjectURL(previewUrl);
      removePictureInput.value = "false";
      previewUrl = URL.createObjectURL(file);
      picturePreview.src = previewUrl;
      picturePreview.hidden = false;
      picturePlaceholder.hidden = true;
      pictureStatus.textContent = file.name;
      removePictureButton.hidden = false;
    });

    removePictureButton.addEventListener("click", () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = null;
      }
      pictureInput.value = "";
      removePictureInput.value = "true";
      showDefaultPreview("Photo will be removed when you save.");
      removePictureButton.hidden = !originalSrc;
    });

    window.addEventListener("pagehide", () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    });
  }

  form.addEventListener("submit", event => {
    if (!form.reportValidity()) {
      event.preventDefault();
      return;
    }

    submitButton.disabled = true;
    submitButton.textContent = "Saving…";
    status.hidden = false;
    form.setAttribute("aria-busy", "true");
  });
})();
