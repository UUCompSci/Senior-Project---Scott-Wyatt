const state = { files: [], source: "", lastOutput: "" };
const $ = (selector) => document.querySelector(selector);

const repoSource = $("#repo-source");
const folderInput = $("#folder-input");
const dropzone = $("#dropzone");
const runButtons = [...document.querySelectorAll("[data-agent]")];
const toast = $("#toast");
let toastTimer;

function showToast(message, isError = false) {
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), 3800);
}

function selectedRepository() {
  const typedSource = repoSource.value.trim();
  if (state.files.length && typedSource === state.source) return { files: state.files };
  if (typedSource) {
    state.files = [];
    state.source = typedSource;
    return { source: typedSource };
  }
  if (state.files.length) return { files: state.files };
  throw new Error("Choose a local path, enter a GitHub URL, or drop a repository folder first.");
}

function updateRepository(fileList) {
  const files = [...fileList].filter((file) => !/(^|\/)(\.git|node_modules|\.venv|venv|__pycache__)(\/|$)/.test(file.webkitRelativePath || file.name));
  if (!files.length) {
    showToast("No repository files were found in that selection.", true);
    return;
  }
  state.files = files;
  state.source = "";
  repoSource.value = "";
  const firstPath = files[0].webkitRelativePath || files[0].name;
  const folderName = firstPath.split("/")[0] || "Dropped repository";
  $("#repo-name").textContent = folderName;
  $("#repo-details").textContent = `${files.length.toLocaleString()} files · uploaded temporarily for this run`;
  $("#repo-selection").hidden = false;
  $("#ready-indicator").classList.add("ready");
  $("#ready-indicator").innerHTML = '<span class="status-dot"></span> Repository ready';
  dropzone.classList.add("selected");
}

function uploadPath(file) {
  const path = file.webkitRelativePath || file.name;
  const root = path.split("/")[0];
  const allUnderSameRoot = state.files.every((item) => (item.webkitRelativePath || item.name).startsWith(`${root}/`));
  return allUnderSameRoot ? path.slice(root.length + 1) : path;
}

function filesFromEntry(entry, prefix = "") {
  return new Promise((resolve, reject) => {
    if (entry.isFile) {
      entry.file((file) => {
        Object.defineProperty(file, "webkitRelativePath", { value: `${prefix}${file.name}` });
        resolve([file]);
      }, reject);
      return;
    }
    if (!entry.isDirectory) {
      resolve([]);
      return;
    }
    const reader = entry.createReader();
    const entries = [];
    const readBatch = () => reader.readEntries(async (batch) => {
      if (!batch.length) {
        try {
          const nested = await Promise.all(entries.map((item) => filesFromEntry(item, `${prefix}${entry.name}/`)));
          resolve(nested.flat());
        } catch (error) {
          reject(error);
        }
        return;
      }
      entries.push(...batch);
      readBatch();
    }, reject);
    readBatch();
  });
}

async function droppedFiles(dataTransfer) {
  const items = [...(dataTransfer.items || [])];
  if (!items.some((item) => item.webkitGetAsEntry?.())) return [...dataTransfer.files];
  const found = await Promise.all(items.map((item) => {
    const entry = item.webkitGetAsEntry?.();
    return entry ? filesFromEntry(entry) : Promise.resolve([]);
  }));
  return found.flat();
}

async function postAgent(agent, extra = {}) {
  const button = runButtons.find((item) => item.dataset.agent === agent) || $("#apply-patch");
  const original = button.innerHTML;
  button.disabled = true;
  button.innerHTML = 'Running… <span class="spinner"></span>';
  try {
    const repo = selectedRepository();
    const payload = {
      ...repo,
      agent,
      ...extra,
      uploaded_repository: Boolean(repo.files),
    };
    let response;
    if (repo.files) {
      const form = new FormData();
      for (const [key, value] of Object.entries(payload)) {
        if (key !== "files") form.append(key, typeof value === "object" ? JSON.stringify(value) : String(value));
      }
      for (const file of repo.files) form.append("files", file, uploadPath(file));
      response = await fetch("/api/run", { method: "POST", body: form });
    } else {
      delete payload.uploaded_repository;
      response = await fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
    renderResult(data);
    showToast("Agent finished successfully.");
    return data.result;
  } catch (error) {
    showToast(error.message || "The agent could not complete the request.", true);
    return null;
  } finally {
    button.innerHTML = original;
    button.disabled = false;
    $("#apply-patch").disabled = !$("#approve-patch").checked || !$("#patch-input").value.trim();
  }
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderResult(response) {
  const section = $("#result-section");
  const content = $("#result-content");
  const result = response.result;
  $("#result-title").textContent = {
    analysis: "Repository analysis",
    review: "Code review",
    "change-plan": "Change plan",
    "change-apply": "Patch applied",
  }[response.agent] || "Agent results";
  content.replaceChildren();
  state.lastOutput = JSON.stringify(result, null, 2);

  if (response.agent === "analysis") {
    const stats = [
      [result.file_count, "Files scanned"],
      [result.languages.length, "Languages"],
      [result.technologies.length, "Technologies"],
      [result.test_file_count, "Test files"],
    ];
    const cards = element("div", "result-cards");
    stats.forEach(([value, label]) => {
      const card = element("div", "result-stat");
      card.append(element("strong", "", String(value)), element("span", "", label));
      cards.append(card);
    });
    content.append(cards, element("p", "", result.architecture_summary));
    const lists = [
      ["Languages", result.languages],
      ["Technologies", result.technologies],
      ["Top-level folders", result.top_level_folders],
      ["Key files", result.key_files],
    ];
    for (const [title, items] of lists) {
      if (!items?.length) continue;
      const heading = element("h3", "", title);
      const list = element("ul", "result-list");
      items.forEach((item) => list.append(element("li", "", item)));
      content.append(heading, list);
    }
  } else if (response.agent === "review") {
    const summary = element("div", "result-stat");
    summary.append(element("strong", "", String(result.length)), element("span", "", "Findings"));
    content.append(summary);
    if (!result.length) content.append(element("p", "", "No issues matched the configured checks. This is not proof that the repository is defect-free."));
    result.forEach((finding) => {
      const card = element("article", "finding");
      card.append(
        element("span", "severity", `${finding.severity} · ${finding.confidence} confidence`),
        element("h3", "", finding.title),
        element("p", "", `${finding.path}${finding.line ? `:${finding.line}` : ""} · ${finding.rule_id}`),
        element("p", "", finding.evidence),
        element("p", "", finding.recommendation),
      );
      content.append(card);
    });
  } else {
    content.append(element("pre", "", JSON.stringify(result, null, 2)));
  }

  $("#change-apply").hidden = response.agent !== "change-plan" || state.files.length > 0;
  if (response.agent === "change-plan" && state.files.length > 0) {
    content.append(element("p", "", "To apply a patch, reopen this repository using its local Git path. Uploaded folders do not include Git history."));
  }
  section.hidden = false;
  section.scrollIntoView({ behavior: "smooth", block: "start" });
}

$("#browse-folder").addEventListener("click", () => folderInput.click());
dropzone.addEventListener("click", () => folderInput.click());
dropzone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") folderInput.click();
});
folderInput.addEventListener("change", () => updateRepository(folderInput.files));
for (const type of ["dragenter", "dragover"]) {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.add("drag-over");
  });
}
for (const type of ["dragleave", "drop"]) {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.remove("drag-over");
  });
}
dropzone.addEventListener("drop", async (event) => {
  try {
    updateRepository(await droppedFiles(event.dataTransfer));
  } catch {
    showToast("Could not read that folder. Try the Choose folder button instead.", true);
  }
});
repoSource.addEventListener("input", () => {
  if (repoSource.value.trim()) {
    state.files = [];
    state.source = repoSource.value.trim();
    $("#repo-selection").hidden = true;
    $("#ready-indicator").classList.add("ready");
    $("#ready-indicator").innerHTML = '<span class="status-dot"></span> Repository path entered';
  } else {
    state.source = "";
    $("#ready-indicator").classList.remove("ready");
    $("#ready-indicator").innerHTML = '<span class="status-dot"></span> Awaiting repository';
  }
});
$("#clear-repo").addEventListener("click", () => {
  state.files = [];
  state.source = "";
  repoSource.value = "";
  folderInput.value = "";
  $("#repo-selection").hidden = true;
  $("#ready-indicator").classList.remove("ready");
  $("#ready-indicator").innerHTML = '<span class="status-dot"></span> Awaiting repository';
});
runButtons.forEach((button) => button.addEventListener("click", async () => {
  const agent = button.dataset.agent;
  const extra = {};
  if (agent === "change-plan") {
    extra.request = $("#change-request").value;
    extra.affected_files = $("#affected-files").value.split(",").map((file) => file.trim()).filter(Boolean);
  }
  await postAgent(agent, extra);
}));
$("#approve-patch").addEventListener("change", () => {
  $("#apply-patch").disabled = !$("#approve-patch").checked || !$("#patch-input").value.trim();
});
$("#patch-input").addEventListener("input", () => {
  $("#apply-patch").disabled = !$("#approve-patch").checked || !$("#patch-input").value.trim();
});
$("#apply-patch").addEventListener("click", async () => {
  if (!$("#approve-patch").checked) return;
  const testCommands = $("#test-commands").value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const tests = testCommands.map((line) => line.match(/(?:[^\s"]+|"[^"]*")+/g)?.map((arg) => arg.replace(/^"|"$/g, "")) || []);
  await postAgent("change-apply", {
    request: $("#change-request").value,
    affected_files: $("#affected-files").value.split(",").map((file) => file.trim()).filter(Boolean),
    patch: $("#patch-input").value,
    approved: true,
    tests,
  });
});
$("#copy-result").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(state.lastOutput);
    showToast("Agent output copied.");
  } catch {
    showToast("Clipboard access is unavailable in this browser.", true);
  }
});
