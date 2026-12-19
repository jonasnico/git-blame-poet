const WEBLLM_CDN = "https://esm.run/@mlc-ai/web-llm@0.2.89";

const EXAMPLE_URL =
  "https://github.com/jonasnico/git-blame-poet/blob/main/src/git_blame_poet/poet.py";

const STYLES = {
  shakespeare: {
    label: "Shakespearean",
    note: "Blank verse",
    instruction:
      "Write as William Shakespeare in blank verse (2 short stanzas). Treat authors as tragic rivals and commits as fateful turns.",
  },
  ramsay: {
    label: "Gordon Ramsay",
    note: "Kitchen nightmare",
    instruction:
      "Write as Gordon Ramsay inspecting a disastrous kitchen (2 short, explosive paragraphs). Roast the commits, refactors, and code choices like undercooked dishes.",
  },
  nature: {
    label: "Nature Doc",
    note: "David Attenborough",
    instruction:
      "Write as Sir David Attenborough narrating a wildlife documentary (2 short paragraphs). Observe the authors as curious species in their native repository with quiet British wonder.",
  },
  truecrime: {
    label: "True Crime",
    note: "Podcast narration",
    instruction:
      "Write as a hushed true-crime podcast host (2 short paragraphs) reconstructing a suspicious timeline from dates, commit hashes, and edits.",
  },
  sports: {
    label: "Sports Commentary",
    note: "Live play-by-play",
    instruction:
      "Write as an excitable live sports broadcaster (2 short paragraphs) calling play-by-play as authors ship commits, refactor, and dodge bugs.",
  },
  haiku: {
    label: "Haiku Sequence",
    note: "3–4 haikus",
    instruction:
      "Write 3 or 4 linked haikus (5-7-5 syllables) chronicling this file's commit history, authors, and code changes.",
  },
};

const WEBLLM_MODELS = [
  { id: "gemma3-1b-it-q4f16_1-MLC", label: "Gemma 3 1B (~710 MB · Fast & sharp)" },
  { id: "Hermes-3-Llama-3.2-3B-q4f16_1-MLC", label: "Hermes 3 Llama 3.2 3B (~2.2 GB · Best roleplay)" },
  { id: "gemma-4-E2B-it-q4f16_1-MLC", label: "Gemma 4 E2B (~3.4 GB · Latest Google)" },
];

let loadedModelId = null;
let mlcEngine = null;
let webllmModule = null;
let activeController = null;
let elapsedTimerId = null;
let phaseStartMs = 0;

// --- DOM refs ---
const runtimeBadge = document.getElementById("runtime-badge");
const form = document.getElementById("poet-form");
const githubUrlInput = document.getElementById("github-url");
const styleGrid = document.getElementById("style-grid");
const customStyleWrap = document.getElementById("custom-style-wrap");
const customStyleInput = document.getElementById("custom-style-input");
const modelSelect = document.getElementById("model-select");
const generateBtn = document.getElementById("generate-btn");
const cancelBtn = document.getElementById("cancel-btn");
const progressArea = document.getElementById("progress-area");
const progressBar = document.getElementById("model-progress");
const progressLabel = document.getElementById("progress-label");
const progressElapsed = document.getElementById("progress-elapsed");
const progressDetail = document.getElementById("progress-detail");
const composingSkeleton = document.getElementById("composing-skeleton");
const errorBanner = document.getElementById("error-banner");
const outputKicker = document.getElementById("output-kicker");
const outputTitle = document.getElementById("output-title");
const outputMeta = document.getElementById("output-meta");
const narrativeOutput = document.getElementById("narrative-output");

// --- Init UI ---
function initStyles() {
  Object.entries(STYLES).forEach(([key, cfg], idx) => {
    const wrapper = document.createElement("div");
    wrapper.className = "style-option";
    const id = `style-${key}`;
    wrapper.innerHTML = `
      <input type="radio" name="style" id="${id}" value="${key}" ${idx === 0 ? "checked" : ""}>
      <label for="${id}">${cfg.label}<span>${cfg.note}</span></label>
    `;
    styleGrid.append(wrapper);
  });

  const customWrapper = document.createElement("div");
  customWrapper.className = "style-option style-option-full";
  customWrapper.innerHTML = `
    <input type="radio" name="style" id="style-custom" value="custom">
    <label for="style-custom">Custom voice<span>Describe any persona, genre, or tone</span></label>
  `;
  styleGrid.append(customWrapper);

  styleGrid.addEventListener("change", () => {
    const selected = form.querySelector('input[name="style"]:checked')?.value;
    const isCustom = selected === "custom";
    customStyleWrap.hidden = !isCustom;
    if (isCustom) customStyleInput.focus();
  });
}

async function initModels() {
  let hasBuiltin = false;
  if ("LanguageModel" in window) {
    try {
      const avail = await window.LanguageModel.availability({
        expectedOutputs: [{ type: "text", languages: ["en"] }],
      });
      if (avail && avail !== "unavailable") {
        hasBuiltin = true;
        const opt = document.createElement("option");
        opt.value = "chrome-builtin";
        opt.textContent =
          avail === "available"
            ? "Chrome Built-in AI (Gemini Nano · 0 MB)"
            : "Chrome Built-in AI (downloads Gemini Nano once)";
        modelSelect.append(opt);
      }
    } catch {
      // Ignore if Prompt API is disabled
    }
  }

  for (const m of WEBLLM_MODELS) {
    const opt = document.createElement("option");
    opt.value = m.id;
    opt.textContent = m.label;
    modelSelect.append(opt);
  }

  if (hasBuiltin) {
    runtimeBadge.textContent = "Chrome Built-in AI ready";
  } else if ("gpu" in navigator) {
    runtimeBadge.textContent = "WebGPU local ready";
  } else {
    runtimeBadge.textContent = "WebGPU unavailable";
  }
}

document.getElementById("try-example").addEventListener("click", () => {
  githubUrlInput.value = EXAMPLE_URL;
  githubUrlInput.focus();
});

// --- GitHub commit history fetching ---
function parseGitHubUrl(rawUrl) {
  let url;
  try {
    url = new URL(rawUrl.trim());
  } catch {
    throw new Error("Please enter a valid GitHub file URL.");
  }
  if (!["github.com", "www.github.com"].includes(url.hostname.toLowerCase())) {
    throw new Error("URL must point to github.com.");
  }
  const parts = url.pathname.split("/").filter(Boolean);
  if (parts.length < 5 || !["blob", "blame"].includes(parts[2])) {
    throw new Error(
      "Expected a GitHub file URL like https://github.com/owner/repo/blob/main/path/to/file.py"
    );
  }
  const owner = parts[0];
  const repo = parts[1];
  const identRe = /^[A-Za-z0-9._-]+$/;
  if (!identRe.test(owner) || !identRe.test(repo) || owner === "." || owner === ".." || repo === "." || repo === "..") {
    throw new Error("Invalid GitHub repository owner or name.");
  }
  const pathSegments = parts.slice(4).map((seg) => decodeURIComponent(seg));
  if (pathSegments.some((seg) => !seg || seg === "." || seg === ".." || seg.includes("/") || seg.includes("\\"))) {
    throw new Error("Invalid file path in GitHub URL.");
  }
  return {
    owner,
    repo,
    ref: parts[3],
    path: pathSegments.join("/"),
  };
}

async function readExcerptFromResponse(res, maxLines = 15, maxBytes = 65536) {
  if (!res.ok) return [];
  if (!res.body?.getReader) {
    const text = (await res.text()).slice(0, maxBytes);
    return text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
      .slice(0, maxLines);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  const excerpt = [];
  let bytesRead = 0;
  let carry = "";
  try {
    while (excerpt.length < maxLines && bytesRead < maxBytes) {
      const { value, done } = await reader.read();
      if (done) break;
      bytesRead += value.byteLength;
      carry += decoder.decode(value, { stream: true });
      const parts = carry.split(/\r?\n/);
      carry = parts.pop() || "";
      for (const line of parts) {
        const trimmed = line.trim();
        if (trimmed) {
          excerpt.push(trimmed);
          if (excerpt.length >= maxLines) break;
        }
      }
    }
    if (excerpt.length < maxLines) {
      carry += decoder.decode();
      const trimmed = carry.trim();
      if (trimmed) excerpt.push(trimmed);
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  return excerpt;
}

async function fetchGitHubBlame(rawUrl, signal) {
  const { owner, repo, ref, path } = parseGitHubUrl(rawUrl);

  // Public GitHub REST API (no token required)
  const commitsUrl = `https://api.github.com/repos/${owner}/${repo}/commits?path=${encodeURIComponent(
    path
  )}&sha=${encodeURIComponent(ref)}&per_page=30`;
  const rawFileUrl = `https://raw.githubusercontent.com/${owner}/${repo}/${encodeURIComponent(
    ref
  )}/${path.split("/").map(encodeURIComponent).join("/")}`;

  const [commitsRes, rawRes] = await Promise.all([
    fetch(commitsUrl, { headers: { Accept: "application/vnd.github+json" }, signal }),
    fetch(rawFileUrl, { signal }),
  ]);

  if (commitsRes.status === 404 || rawRes.status === 404) {
    throw new Error(
      `File not found on GitHub: ${owner}/${repo}@${ref}:${path}. If the branch name contains '/', use a commit SHA URL instead.`
    );
  }
  if (commitsRes.status === 403) {
    throw new Error(
      "GitHub API rate limit reached or repository is private. Use the local CLI (gbp) for private repos."
    );
  }
  if (!commitsRes.ok) {
    throw new Error(`GitHub API returned HTTP ${commitsRes.status}.`);
  }

  const commits = await commitsRes.json();
  if (!Array.isArray(commits) || commits.length === 0) {
    throw new Error("No commits found for this file.");
  }
  const fileExcerpt = await readExcerptFromResponse(rawRes);

  const lines = commits.map((entry) => {
    const sha = (entry.sha || "00000000").slice(0, 8);
    const author = entry.commit?.author?.name || "Unknown";
    const date = (entry.commit?.author?.date || "1970-01-01").slice(0, 10);
    const msg = (entry.commit?.message || "").split(/\r?\n/)[0];
    return {
      commit: sha,
      author,
      date,
      lineNumber: 0,
      content: msg || "(no commit message)",
    };
  });

  return { filePath: `${owner}/${repo}/${path}`, sourceType: "commits", lines, fileExcerpt };
}

function summarizeBlame(blame) {
  const authors = new Set(blame.lines.map((l) => l.author));
  const commits = new Set(blame.lines.map((l) => l.commit));
  const a = authors.size;
  const c = commits.size;
  return `${c} commit${c === 1 ? "" : "s"}, ${a} author${a === 1 ? "" : "s"} (commit history)`;
}

function sampleEvenly(items, limit) {
  if (items.length <= limit) return items;
  if (limit <= 1) return items.slice(0, limit);
  const step = (items.length - 1) / (limit - 1);
  return Array.from({ length: limit }, (_, i) => items[Math.round(i * step)]);
}

function formatBlameForPrompt(blame) {
  const out = [`File: ${blame.filePath}`, `Stats: ${summarizeBlame(blame)}`, ""];
  const byAuthor = new Map();
  for (const bl of blame.lines) {
    const trimmed = bl.content.trim();
    if (!trimmed) continue;
    if (!byAuthor.has(bl.author)) byAuthor.set(bl.author, []);
    byAuthor
      .get(bl.author)
      .push(`  Commit ${bl.commit.slice(0, 8)} (${bl.date}): ${trimmed}`);
  }
  const perAuthor = Math.max(1, Math.min(20, Math.floor(100 / Math.max(1, byAuthor.size))));
  for (const [author, items] of byAuthor.entries()) {
    out.push(`Author: ${author}`);
    const sampled = sampleEvenly(items, perAuthor);
    out.push(...sampled);
    if (items.length > sampled.length) {
      out.push(`  ... and ${items.length - sampled.length} more commits`);
    }
    out.push("");
  }
  if (blame.fileExcerpt?.length) {
    out.push("Current file excerpt (not attributed per line):");
    for (const line of blame.fileExcerpt) {
      out.push(`  ${line}`);
    }
    out.push("");
  }
  return out.join("\n");
}

// --- Progress, timer & error helpers ---
function startTimer() {
  stopTimer();
  phaseStartMs = performance.now();
  progressElapsed.textContent = "0.0s";
  elapsedTimerId = window.setInterval(() => {
    const sec = (performance.now() - phaseStartMs) / 1000;
    progressElapsed.textContent = `${sec.toFixed(1)}s`;
  }, 100);
}

function stopTimer() {
  if (elapsedTimerId !== null) {
    window.clearInterval(elapsedTimerId);
    elapsedTimerId = null;
  }
}

function showProgress(label, fraction = null, detail = "") {
  progressArea.hidden = false;
  progressLabel.textContent = label;
  progressDetail.textContent = detail;
  if (fraction === null) {
    progressBar.removeAttribute("value");
  } else {
    const pct = Math.max(0, Math.min(100, Math.round(fraction * 100)));
    progressBar.value = pct;
    progressDetail.textContent = detail ? `${pct}% · ${detail}` : `${pct}%`;
  }
}

function hideProgress() {
  stopTimer();
  progressArea.hidden = true;
  composingSkeleton.hidden = true;
}

function showError(msg) {
  errorBanner.textContent = msg;
  errorBanner.hidden = false;
}

function clearError() {
  errorBanner.hidden = true;
  errorBanner.textContent = "";
}

cancelBtn.addEventListener("click", () => {
  activeController?.abort();
});

// --- Inference engines ---
async function generateWithChromeBuiltin(systemPrompt, userPrompt, onToken, signal) {
  showProgress(
    "Starting Chrome Built-in AI…",
    null,
    "Initializing on-device Gemini Nano session."
  );
  const session = await window.LanguageModel.create({
    initialPrompts: [{ role: "system", content: systemPrompt }],
    expectedOutputs: [{ type: "text", languages: ["en"] }],
    signal,
    monitor(m) {
      m.addEventListener("downloadprogress", (e) => {
        if (typeof e.loaded === "number" && e.loaded >= 1) {
          showProgress(
            "Loading Gemini Nano into memory…",
            null,
            "Model is cached — warming up on device."
          );
        } else {
          showProgress(
            "Downloading Gemini Nano…",
            typeof e.loaded === "number" ? e.loaded : null,
            "Cached by Chrome after first download."
          );
        }
      });
    },
  });
  try {
    showProgress(
      "Composing with Gemini Nano…",
      null,
      "Processing prompt on device — first words typically appear in 5–15 seconds."
    );
    const stream = session.promptStreaming(userPrompt, { signal });
    let full = "";
    let gotFirst = false;
    for await (const chunk of stream) {
      if (signal.aborted) break;
      if (!gotFirst) {
        gotFirst = true;
        showProgress("Streaming narrative…", null, "Generating locally with Chrome Built-in AI");
      }
      full = chunk.startsWith(full) ? chunk : full + chunk;
      onToken(full);
    }
  } finally {
    session.destroy?.();
  }
}

function stripThinking(text) {
  let cleaned = text.replace(/<think>[\s\S]*?<\/think>\s*/g, "");
  const openIdx = cleaned.indexOf("<think>");
  if (openIdx !== -1) {
    cleaned = cleaned.slice(0, openIdx);
  }
  return cleaned.trimStart();
}

async function generateWithWebLLM(modelId, systemPrompt, userPrompt, onToken, signal) {
  if (!("gpu" in navigator)) {
    throw new Error(
      "WebGPU is not available in this browser. Try Chrome, Edge, or Safari 26+, or use the `gbp` CLI with Ollama."
    );
  }

  if (!webllmModule) {
    showProgress("Loading WebLLM runtime…", null, "Fetching in-browser WebGPU engine.");
    webllmModule = await import(WEBLLM_CDN);
  }

  if (!mlcEngine || loadedModelId !== modelId) {
    showProgress(
      `Downloading ${modelId}…`,
      0,
      "Cached in browser storage after first load."
    );
    mlcEngine = await webllmModule.CreateMLCEngine(modelId, {
      initProgressCallback: (report) => {
        showProgress(
          `Loading ${modelId}…`,
          typeof report.progress === "number" ? report.progress : null,
          report.text || ""
        );
      },
    });
    loadedModelId = modelId;
  }

  const isQwen3 = modelId.startsWith("Qwen3");
  const effectiveUserPrompt = isQwen3 ? `${userPrompt}\n\n/no_think` : userPrompt;

  showProgress("Composing narrative…", null, `Running ${modelId} on WebGPU`);
  const chunks = await mlcEngine.chat.completions.create({
    messages: [
      { role: "system", content: systemPrompt },
      { role: "user", content: effectiveUserPrompt },
    ],
    ...(isQwen3 ? { extra_body: { enable_thinking: false } } : {}),
    temperature: 0.85,
    max_tokens: 380,
    frequency_penalty: 0.25,
    presence_penalty: 0.2,
    stream: true,
  });

  let full = "";
  let gotFirst = false;
  for await (const chunk of chunks) {
    if (signal.aborted) break;
    const delta = chunk.choices?.[0]?.delta?.content || "";
    if (!delta) continue;
    full += delta;
    const cleaned = stripThinking(full);
    if (cleaned) {
      if (!gotFirst) {
        gotFirst = true;
        showProgress("Streaming narrative…", null, `Generating locally with ${modelId}`);
      }
      onToken(cleaned);
    }
  }
}

// --- Form submission ---
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();

  activeController?.abort();
  activeController = new AbortController();
  const { signal } = activeController;

  generateBtn.disabled = true;
  cancelBtn.hidden = false;
  startTimer();

  const previousTitle = outputTitle.textContent;
  const previousMeta = outputMeta.textContent;
  const previousKicker = outputKicker.textContent;
  const previousText = narrativeOutput.textContent;

  try {
    const styleKey = form.querySelector('input[name="style"]:checked')?.value || "shakespeare";
    let styleTitle;
    let styleInstruction;
    if (styleKey === "custom") {
      const customVoice = customStyleInput.value.trim();
      if (!customVoice) {
        customStyleInput.focus();
        throw new Error("Describe your custom voice or persona first.");
      }
      styleTitle = customVoice;
      styleInstruction = `Write 2 short, theatrical paragraphs in the voice and style of: ${customVoice}.`;
    } else {
      const styleCfg = STYLES[styleKey];
      styleTitle = `${styleCfg.label} · ${styleCfg.note}`;
      styleInstruction = styleCfg.instruction;
    }
    const modelId = modelSelect.value;

    const url = githubUrlInput.value.trim();
    if (!url) throw new Error("Paste a public GitHub file URL first, or click Load example.");
    showProgress("Fetching commit history…", null, url);
    const blame = await fetchGitHubBlame(url, signal);

    if (signal.aborted) throw new DOMException("Aborted", "AbortError");

    const systemPrompt =
      `${styleInstruction}\n\n` +
      "Stay completely in character and keep it brief.\n" +
      "Weave in the real author names, dates, commit hashes, and commit messages for comedic drama.\n" +
      "Jump straight into the performance and end on a punchy closing line.\n";

    const userPrompt =
      "Turn this git blame history into the requested piece:\n\n" +
      formatBlameForPrompt(blame);

    outputKicker.textContent = "Composing";
    outputTitle.textContent = styleTitle;
    outputMeta.textContent = `${blame.filePath} · ${summarizeBlame(blame)}`;
    narrativeOutput.textContent = "";
    composingSkeleton.hidden = false;

    const onToken = (text) => {
      composingSkeleton.hidden = true;
      narrativeOutput.textContent = text;
    };

    if (modelId === "chrome-builtin") {
      await generateWithChromeBuiltin(systemPrompt, userPrompt, onToken, signal);
    } else {
      await generateWithWebLLM(modelId, systemPrompt, userPrompt, onToken, signal);
    }

    outputKicker.textContent = signal.aborted ? "Cancelled" : "Generated folio";
    hideProgress();
  } catch (err) {
    hideProgress();
    if (err?.name === "AbortError") {
      outputKicker.textContent = previousKicker;
      outputTitle.textContent = previousTitle;
      outputMeta.textContent = previousMeta;
      if (!narrativeOutput.textContent.trim()) {
        narrativeOutput.textContent = previousText;
      }
    } else {
      outputKicker.textContent = previousKicker;
      outputTitle.textContent = previousTitle;
      outputMeta.textContent = previousMeta;
      if (!narrativeOutput.textContent.trim()) {
        narrativeOutput.textContent = previousText;
      }
      showError(err instanceof Error ? err.message : String(err));
    }
  } finally {
    generateBtn.disabled = false;
    cancelBtn.hidden = true;
  }
});

// --- Accessible copy button (Invoker Commands + click fallback, modern-web-guidance) ---
const copyTimers = new WeakMap();
let lastCopyMessage = "";

function reportCopy(button, ok) {
  const tip = button.nextElementSibling;
  clearTimeout(copyTimers.get(button));
  button.removeAttribute("data-copied");
  button.removeAttribute("data-failed");
  let message = ok ? "Copied" : "Copy failed";
  if (message === lastCopyMessage) message += "\u00A0";
  lastCopyMessage = message;
  tip.textContent = "";
  void button.offsetWidth;
  button.setAttribute(ok ? "data-copied" : "data-failed", "");
  requestAnimationFrame(() => {
    tip.textContent = message;
  });
  copyTimers.set(
    button,
    setTimeout(() => {
      button.removeAttribute("data-copied");
      button.removeAttribute("data-failed");
      tip.textContent = "";
    }, 2000)
  );
}

async function copyTarget(button, target) {
  const text = target.matches("input, textarea")
    ? target.value
    : target.innerText.trim();
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    reportCopy(button, true);
  } catch {
    reportCopy(button, false);
  }
}

document.addEventListener(
  "command",
  (event) => {
    if (event.command === "--copy") copyTarget(event.source, event.target);
  },
  true
);

if (!("CommandEvent" in window)) {
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented) return;
    const button = event.target.closest('button[command="--copy"]');
    if (!button) return;
    const target = document.getElementById(button.getAttribute("commandfor"));
    if (target) copyTarget(button, target);
  });
}

initStyles();
initModels();
