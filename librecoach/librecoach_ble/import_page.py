"""The LibreCoach configuration import page.

Home Assistant serves this page from its own origin, where the frontend keeps
the owner's tokens in localStorage. A script injected into the page could take
over the account, so the page never writes a value it did not author through
innerHTML: everything from the uploaded file or the server is set with
textContent. The Content-Security-Policy in `content_security_policy` allows
only the page's own nonce-tagged style and script.
"""
from __future__ import annotations

import json

SUBMIT_URL = "/api/librecoach/import/submit"
CODE_HEADER = "X-LibreCoach-Import-Code"


def content_security_policy(nonce: str) -> str:
    return (
        "default-src 'none'; "
        f"script-src 'nonce-{nonce}'; "
        f"style-src 'nonce-{nonce}'; "
        "connect-src 'self'; "
        "base-uri 'none'; "
        "form-action 'none'; "
        "frame-ancestors 'none'"
    )


def _script_literal(value: str) -> str:
    """Encode a string as a JavaScript literal that cannot close the script."""
    return (
        json.dumps(value)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def render(code: str, nonce: str) -> str:
    return (
        _PAGE.replace("__NONCE__", nonce)
        .replace("__CODE__", _script_literal(code))
        .replace("__SUBMIT_URL__", _script_literal(SUBMIT_URL))
        .replace("__CODE_HEADER__", _script_literal(CODE_HEADER))
    )


_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="referrer" content="no-referrer">
<title>LibreCoach - Import Configuration</title>
<style nonce="__NONCE__">
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #1a1a2e; color: #e0e0e0; padding: 2rem;
    display: flex; justify-content: center; min-height: 100vh;
  }
  .container { max-width: 560px; width: 100%; }
  h1 { color: #4fc3f7; margin-bottom: 0.5rem; font-size: 1.5rem; }
  .subtitle { color: #888; margin-bottom: 1.5rem; font-size: 0.9rem; }
  .upload-area {
    border: 2px dashed #444; border-radius: 8px; padding: 2rem;
    text-align: center; margin-bottom: 1rem; transition: border-color 0.2s;
  }
  .upload-area.has-file { border-color: #4fc3f7; }
  input[type="file"] { margin: 0.5rem 0; font-size: 1rem; color: #e0e0e0; }
  input[type="file"]::file-selector-button {
    background: #4fc3f7; color: #1a1a2e; border: none; border-radius: 6px;
    padding: 0.6rem 1.25rem; font-size: 1rem; font-weight: 600;
    cursor: pointer; margin-right: 0.75rem;
  }
  input[type="file"]::file-selector-button:hover { opacity: 0.85; }
  .preview {
    background: #16213e; border-radius: 8px; padding: 1rem;
    margin-bottom: 1rem; display: none;
  }
  .preview.visible { display: block; }
  .preview h3 { color: #4fc3f7; margin-bottom: 0.5rem; font-size: 1rem; }
  .preview-row { display: flex; justify-content: space-between; padding: 0.25rem 0; }
  .preview-label { color: #888; }
  .preview-value { color: #e0e0e0; font-weight: 500; }
  .error-text { color: #ef5350; }
  .error-text.spaced { margin-top: 0.5rem; }
  button {
    background: #4fc3f7; color: #1a1a2e; border: none; border-radius: 6px;
    padding: 0.75rem 1.5rem; font-size: 1rem; font-weight: 600;
    cursor: pointer; width: 100%; transition: opacity 0.2s;
  }
  button:disabled { opacity: 0.4; cursor: not-allowed; }
  /* The finished button carries the page's closing instruction, so it reads at
     full strength in the same green as the success heading. It stays disabled
     because the import is done, not because it is unavailable. */
  button.done, button.done:disabled {
    background: #66bb6a; opacity: 1; cursor: default;
  }
  button:hover:not(:disabled) { opacity: 0.85; }
  .results {
    background: #16213e; border-radius: 8px; padding: 1rem;
    margin-top: 1rem; display: none;
  }
  .results.visible { display: block; }
  .results h3 { margin-bottom: 0.5rem; font-size: 1rem; }
  .results.success h3 { color: #66bb6a; }
  .results.failure h3 { color: #ef5350; }
  .spinner { display: inline-block; width: 18px; height: 18px;
    border: 2px solid #4fc3f7; border-top-color: transparent;
    border-radius: 50%; animation: spin 0.8s linear infinite;
    vertical-align: middle; margin-right: 0.5rem;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
</head>
<body>
<div class="container">
  <h1>Import Configuration</h1>
  <p class="subtitle">Restore customized entity names from a LibreCoach export file.</p>

  <div class="upload-area" id="uploadArea">
    <p>Select a LibreCoach export JSON file</p>
    <input type="file" id="fileInput" accept=".json">
  </div>

  <div class="preview" id="preview">
    <h3>File Preview</h3>
    <div id="previewContent"></div>
  </div>

  <button id="importBtn" disabled>Import</button>

  <div class="results" id="results">
    <h3 id="resultsTitle"></h3>
    <div id="resultsContent"></div>
  </div>
</div>

<script nonce="__NONCE__">
  const importCode = __CODE__;
  const submitUrl = __SUBMIT_URL__;
  const codeHeader = __CODE_HEADER__;
  const fileInput = document.getElementById("fileInput");
  const uploadArea = document.getElementById("uploadArea");
  const preview = document.getElementById("preview");
  const previewContent = document.getElementById("previewContent");
  const importBtn = document.getElementById("importBtn");
  const results = document.getElementById("results");
  const resultsTitle = document.getElementById("resultsTitle");
  const resultsContent = document.getElementById("resultsContent");

  let parsedConfig = null;

  function row(label, value) {
    const line = document.createElement("div");
    line.className = "preview-row";
    const labelEl = document.createElement("span");
    labelEl.className = "preview-label";
    labelEl.textContent = label;
    const valueEl = document.createElement("span");
    valueEl.className = "preview-value";
    valueEl.textContent = String(value);
    line.append(labelEl, valueEl);
    return line;
  }

  function errorLine(text, extraClass) {
    const p = document.createElement("p");
    p.className = extraClass ? "error-text " + extraClass : "error-text";
    p.textContent = text;
    return p;
  }

  function setButton(label, busy) {
    importBtn.replaceChildren();
    if (busy) {
      const spinner = document.createElement("span");
      spinner.className = "spinner";
      importBtn.append(spinner);
    }
    importBtn.append(document.createTextNode(label));
  }

  function showPreviewError(text) {
    previewContent.replaceChildren(errorLine(text));
    preview.classList.add("visible");
    importBtn.disabled = true;
    importBtn.classList.remove("done");
    setButton("Import", false);
    parsedConfig = null;
  }

  fileInput.addEventListener("change", function () {
    const file = this.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = function (e) {
      let data;
      try {
        data = JSON.parse(e.target.result);
      } catch (err) {
        showPreviewError("Could not parse JSON: " + err.message);
        return;
      }
      if (!data || typeof data !== "object" ||
          !data.entities || typeof data.entities !== "object") {
        showPreviewError("Invalid file: missing 'entities' key.");
        return;
      }

      parsedConfig = data;
      const entityCount = Object.keys(data.entities).length;
      const rows = [row("Export Date", data.export_date || "Unknown")];
      if (data.rv_info && typeof data.rv_info === "object") {
        const rv = data.rv_info;
        const rvLabel = [rv.manufacturer, rv.model, rv.year, rv.other]
          .filter(Boolean).join(" ");
        if (rvLabel) rows.push(row("Vehicle", rvLabel));
      }
      rows.push(row("Customized Names", entityCount));
      if (entityCount === 0) {
        rows.push(errorLine("No customized names found - nothing to import.", "spaced"));
      }

      previewContent.replaceChildren(...rows);
      preview.classList.add("visible");
      uploadArea.classList.add("has-file");
      importBtn.disabled = entityCount === 0;
      importBtn.classList.remove("done");
      setButton("Import", false);
      results.classList.remove("visible");
    };
    reader.readAsText(file);
  });

  function showFailure(text) {
    resultsTitle.textContent = "Import Failed";
    results.classList.remove("success");
    results.classList.add("failure", "visible");
    resultsContent.replaceChildren(errorLine(text));
    setButton("Import", false);
    importBtn.disabled = false;
    importBtn.classList.remove("done");
  }

  importBtn.addEventListener("click", function () {
    if (!parsedConfig) return;
    importBtn.disabled = true;
    setButton("Importing...", true);
    results.classList.remove("visible", "success", "failure");

    const headers = { "Content-Type": "application/json" };
    headers[codeHeader] = importCode;

    fetch(submitUrl, {
      method: "POST",
      headers: headers,
      credentials: "omit",
      body: JSON.stringify(parsedConfig),
    })
    .then(function (res) { return res.json(); })
    .then(function (data) {
      if (!data || data.error) {
        showFailure(data && data.error ? String(data.error) : "Unknown error.");
        return;
      }
      resultsTitle.textContent = "Import Complete";
      results.classList.remove("failure");
      results.classList.add("success", "visible");
      resultsContent.replaceChildren(
        row("Updated", data.updated || 0),
        row("Skipped (not in HA)", data.skipped || 0),
        row("Failed", data.failed || 0),
      );
      setButton("Import complete - you can close this tab", false);
      importBtn.disabled = true;
      importBtn.classList.add("done");
    })
    .catch(function (err) {
      showFailure(err.message);
    });
  });
</script>
</body>
</html>
"""
