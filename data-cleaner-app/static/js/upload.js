const ACCEPTED_EXTENSIONS = [".csv", ".xlsx"];
const MAX_UPLOAD_MB = 10; // same as in main.py

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const dropTitle = document.getElementById("dz-title");
const fileLabel = document.getElementById("dz-file");
const progressBar = document.getElementById("dz-bar");
const statusEl = document.getElementById("status");

const errorBox = document.getElementById("upload-error");
const errorMsg = errorBox.querySelector(".upload-error-message");

let uploading = false;

function showUploadError(message) {
  errorMsg.textContent =
    message ||
    t("The file could not be processed. Check the format and try again.");
  errorBox.classList.remove("hidden");
}

function hideUploadError() {
  errorBox.classList.add("hidden");
}

function wait(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function formatSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setProgress(percent, text) {
  progressBar.style.width = `${percent}%`;
  statusEl.textContent = text;
}

function resetDropzone() {
  uploading = false;
  fileInput.value = "";
  dropzone.dataset.state = "idle";
}

/* ======================
   PICK A FILE
   ====================== */
function pickFile(files) {
  if (uploading || !files.length) return;

  if (files.length > 1) {
    showUploadError(t("Upload one file at a time."));
    return;
  }

  const file = files[0];
  const name = file.name.toLowerCase();

  if (!ACCEPTED_EXTENSIONS.some(ext => name.endsWith(ext))) {
    showUploadError(t("That format is not supported. Upload a CSV or Excel (.xlsx) file."));
    return;
  }

  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    showUploadError(t("The file is larger than {mb} MB. Upload a smaller one.").replace("{mb}", MAX_UPLOAD_MB));
    return;
  }

  uploadFile(file);
}

/* ======================
   UPLOAD (XMLHttpRequest makes it possible to show the real upload progress)
   ====================== */
function sendFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");

    xhr.upload.addEventListener("progress", e => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    });

    xhr.addEventListener("load", () => {
      let data = {};
      try {
        data = JSON.parse(xhr.responseText);
      } catch {}
      resolve({ ok: xhr.status >= 200 && xhr.status < 300, status: xhr.status, data });
    });

    xhr.addEventListener("error", () => reject(new Error("network")));

    const formData = new FormData();
    formData.append("file", file);
    xhr.send(formData);
  });
}

async function uploadFile(file) {
  uploading = true;
  hideUploadError();

  fileLabel.textContent = `${file.name} · ${formatSize(file.size)}`;
  setProgress(0, t("Uploading file…"));
  dropzone.dataset.state = "uploading";

  try {
    const res = await sendFile(file, fraction => {
      // The upload fills up to 90%; the rest is the column check on the server
      if (fraction < 1) {
        setProgress(fraction * 90, `${t("Uploading file…")} ${Math.round(fraction * 100)}%`);
      } else {
        setProgress(90, t("Checking columns…"));
      }
    });

    /* Backend error */
    if (!res.ok) {
      resetDropzone();
      if (res.status === 401) {
        window.location.href = "/login?next=/";
        return;
      }
      showUploadError(res.data.detail);
      return;
    }

    /* Unexpected response */
    if (!res.data.session_id) {
      resetDropzone();
      showUploadError(t("Unexpected response from the server."));
      return;
    }

    /* Success */
    setProgress(100, t("✔ File uploaded"));
    await wait(600);
    window.location.href = `/map/${res.data.session_id}`;

  } catch (err) {
    resetDropzone();
    showUploadError(t("Connection error. Try again."));
  }
}

/* ======================
   SAMPLE DATA (the server loads static/demo_sales.csv)
   ====================== */
const demoBtn = document.getElementById("demo-btn");

async function loadDemo() {
  if (uploading) return;
  uploading = true;
  demoBtn.disabled = true;
  hideUploadError();

  fileLabel.textContent = t("demo_sales.csv · sample data");
  setProgress(40, t("Loading sample data…"));
  dropzone.dataset.state = "uploading";

  try {
    const res = await fetch("/api/demo", { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.session_id) {
      throw new Error(data.detail || t("The sample data could not be loaded."));
    }
    setProgress(100, t("✔ Sample data loaded"));
    await wait(500);
    window.location.href = `/map/${data.session_id}`;
  } catch (err) {
    resetDropzone();
    demoBtn.disabled = false;
    showUploadError(err.message === "Failed to fetch" ? t("Connection error. Try again.") : err.message);
  }
}

demoBtn.addEventListener("click", loadDemo);

/* ======================
   CLICK AND BUTTON (the button is inside the zone: its click arrives here)
   ====================== */
dropzone.addEventListener("click", () => {
  if (!uploading) fileInput.click();
});

fileInput.addEventListener("change", () => pickFile(fileInput.files));

/* ======================
   DRAG AND DROP
   ====================== */
function setDragover(active) {
  dropzone.classList.toggle("is-dragover", active && !uploading);
  dropTitle.textContent = active && !uploading ? t("Drop the file here") : t("Drag your file here");
}

dropzone.addEventListener("dragenter", e => {
  e.preventDefault();
  setDragover(true);
});

dropzone.addEventListener("dragover", e => {
  e.preventDefault();
  e.dataTransfer.dropEffect = uploading ? "none" : "copy";
  setDragover(true);
});

dropzone.addEventListener("dragleave", e => {
  if (!dropzone.contains(e.relatedTarget)) setDragover(false);
});

dropzone.addEventListener("drop", e => {
  e.preventDefault();
  setDragover(false);
  pickFile(e.dataTransfer.files);
});

// If the file is dropped outside the zone, the browser does not open it in the tab
window.addEventListener("dragover", e => e.preventDefault());
window.addEventListener("drop", e => e.preventDefault());
