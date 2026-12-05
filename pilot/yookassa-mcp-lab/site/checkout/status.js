const pending = document.querySelector("#mcp-pending");
if (pending) {
  const url = new URL(location.href);
  url.searchParams.set("format", "status");
  const status = document.querySelector("#checkout-status");
  let checking = false;
  let completed = false;
  let nextCheck = 0;

  async function check() {
    if (document.hidden || completed || checking || Date.now() < nextCheck) return;
    checking = true;
    try {
      const response = await fetch(url, {cache: "no-store", signal: AbortSignal.timeout(20000)});
      if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) return;
      const result = await response.json();
      status.textContent = result.message;
      if (result.status === "succeeded" && result.return_to_cart) {
        location.replace(result.return_to_cart);
        return;
      }
      if (result.status === "succeeded" || result.status === "canceled") {
        completed = true;
        pending.hidden = true;
        clearInterval(timer);
      }
    } catch {
      // The order stays visible and can be checked again.
    } finally {
      nextCheck = Date.now() + 5000;
      checking = false;
    }
  }

  const timer = setInterval(check, 8000);
  document.addEventListener("visibilitychange", check);
  window.addEventListener("focus", check);
}
