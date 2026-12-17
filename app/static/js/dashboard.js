async function refreshStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) return;

    const data = await response.json();
    const output = data.output || {};
    const source = document.getElementById("output-source");
    const outputElement = document.getElementById("output");

    if (source) source.textContent = output.source || "";
    if (outputElement) outputElement.textContent = (output.lines || []).join("\n");
  } catch (_) {
    // Keep the current page visible if a refresh request fails.
  }
}

refreshStatus();
setInterval(refreshStatus, 2000);
