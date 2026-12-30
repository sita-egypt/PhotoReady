const folderInput = document.getElementById("folder");
const nameInput = document.getElementById("name");
const widthInput = document.getElementById("width");
const heightInput = document.getElementById("height");
const qualityInput = document.getElementById("quality");
const browseBtn = document.getElementById("browse-btn");
const startBtn = document.getElementById("start-btn");
const statusBox = document.getElementById("status");
const statusText = document.getElementById("status-text");
const progressFill = document.getElementById("progress-fill");
const summaryBox = document.getElementById("summary");
const logBox = document.getElementById("log");
const filesInput = document.getElementById("files");
const resultsBox = document.getElementById("results");
const zipLink = document.getElementById("zip-link");
const deleteBtn = document.getElementById("delete-btn");
const resultList = document.getElementById("result-list");
const SERVER_MODE = window.SERVER_MODE === true;
let currentJob = null;

let eventSource = null;

function formatKB(bytes) {
  return (bytes / 1024).toFixed(0);
}

function formatMB(bytes) {
  return (bytes / 1024 / 1024).toFixed(1);
}

function addLogLine(text, isError) {
  const line = document.createElement("div");
  line.className = isError ? "log-line error" : "log-line";
  line.textContent = text;
  logBox.appendChild(line);
  logBox.scrollTop = logBox.scrollHeight;
}

function resetOutputs() {
  statusBox.hidden = true;
  summaryBox.hidden = true;
  summaryBox.className = "summary";
  summaryBox.textContent = "";
  logBox.hidden = true;
  logBox.innerHTML = "";
  progressFill.style.width = "0%";
  if (resultsBox) { resultsBox.hidden = true; resultList.innerHTML = ""; }
}

if (SERVER_MODE) {
  browseBtn.addEventListener("click", () => filesInput.click());
  filesInput.addEventListener("change", () => {
    const n = filesInput.files.length;
    folderInput.value = n ? `${n} photo${n === 1 ? "" : "s"} chosen` : "";
    startBtn.disabled = n === 0;
    currentJob = null;
  });
}

if (!SERVER_MODE) browseBtn.addEventListener("click", async () => {
  browseBtn.disabled = true;
  browseBtn.textContent = "Waiting for dialog…";
  try {
    const res = await fetch("/api/browse-folder", { method: "POST" });
    const data = await res.json();
    if (data.folder) {
      folderInput.value = data.folder;
      startBtn.disabled = false;
    }
  } catch (err) {
    alert("Could not open the folder picker: " + err);
  } finally {
    browseBtn.disabled = false;
    browseBtn.textContent = "Browse…";
  }
});

async function uploadPhotos() {
  const form = new FormData();
  for (const f of filesInput.files) form.append("files", f, f.name);
  statusText.textContent = `Uploading ${filesInput.files.length} photo(s)…`;
  const res = await fetch("/api/upload", { method: "POST", body: form });
  let data = {};
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (!res.ok) throw new Error(data.error || (res.status === 413 ? "The photos are too big for one conversion." : "Upload failed (" + res.status + ")."));
  return data.job;
}

startBtn.addEventListener("click", async () => {
  if (!folderInput.value) return;

  resetOutputs();
  statusBox.hidden = false;
  logBox.hidden = false;
  startBtn.disabled = true;
  browseBtn.disabled = true;
  statusText.textContent = "Starting…";

  if (SERVER_MODE) {
    try {
      if (currentJob) await fetch(`/api/job/${currentJob}/delete`, { method: "POST" });
      currentJob = await uploadPhotos();
    } catch (err) {
      summaryBox.hidden = false;
      summaryBox.className = "summary error";
      summaryBox.textContent = err.message;
      finish();
      return;
    }
  }

  const params = new URLSearchParams({
    ...(SERVER_MODE ? { job: currentJob } : { folder: folderInput.value }),
    name: nameInput.value,
    width: widthInput.value,
    height: heightInput.value,
    quality: qualityInput.value,
  });

  eventSource = new EventSource("/api/convert?" + params.toString());

  eventSource.onmessage = (evt) => {
    const event = JSON.parse(evt.data);

    if (event.type === "empty") {
      statusText.textContent = "No supported images found in " + event.folder;
      finish();
    } else if (event.type === "fatal") {
      summaryBox.hidden = false;
      summaryBox.className = "summary error";
      summaryBox.textContent = event.error;
      finish();
    } else if (event.type === "start") {
      statusText.textContent = `Found ${event.count} image(s). Cropping to ${event.width}x${event.height}, quality ${event.quality}...`;
    } else if (event.type === "progress") {
      const pct = Math.round((event.index / event.total) * 100);
      progressFill.style.width = pct + "%";
      statusText.textContent = `Processing ${event.index} / ${event.total}…`;
      addLogLine(
        `[${event.index}/${event.total}] ${event.src} -> ${event.dest}: ${formatKB(event.before)}KB -> ${formatKB(event.after)}KB (${event.saved_pct.toFixed(0)}% smaller)`
      );
    } else if (event.type === "error") {
      addLogLine(`[${event.index}/${event.total}] FAILED: ${event.src} (${event.error})`, true);
    } else if (event.type === "done") {
      progressFill.style.width = "100%";
      summaryBox.hidden = false;
      summaryBox.className = "summary ok";
      if (event.total_before) {
        const savedPct = Math.round((1 - event.total_after / event.total_before) * 100);
        summaryBox.textContent = `Done! ${formatMB(event.total_before)}MB -> ${formatMB(event.total_after)}MB (${savedPct}% smaller). Saved to ${event.output_dir}`;
      } else {
        summaryBox.textContent = `Done! Saved to ${event.output_dir}`;
      }
      statusText.textContent = "Complete.";
      if (SERVER_MODE) showResults();
      finish();
    }
  };

  eventSource.onerror = () => {
    if (summaryBox.hidden) {
      summaryBox.hidden = false;
      summaryBox.className = "summary error";
      summaryBox.textContent = "Connection to the server was lost.";
    }
    finish();
  };
});

function finish() {
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  startBtn.disabled = false;
  browseBtn.disabled = false;
}

async function showResults() {
  const res = await fetch(`/api/job/${currentJob}/results`);
  const data = await res.json();
  zipLink.href = `/api/job/${currentJob}/zip`;
  resultList.innerHTML = "";
  for (const name of data.files) {
    const a = document.createElement("a");
    a.href = `/files/${currentJob}/${encodeURIComponent(name)}`;
    a.textContent = name;
    a.download = name;
    resultList.appendChild(a);
  }
  resultsBox.hidden = data.files.length === 0;
}

if (deleteBtn) {
  deleteBtn.addEventListener("click", async () => {
    if (!currentJob) return;
    await fetch(`/api/job/${currentJob}/delete`, { method: "POST" });
    currentJob = null;
    resultsBox.hidden = true;
    resultList.innerHTML = "";
    summaryBox.hidden = false;
    summaryBox.className = "summary ok";
    summaryBox.textContent = "Deleted from the server.";
  });
}
