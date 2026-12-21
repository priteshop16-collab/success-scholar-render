// Success Scholar deployment configuration.
// Keep localhost for local development. After deploying the API to Render,
// replace the Render placeholder with the API service's actual onrender.com URL.
(() => {
  const host = window.location.hostname;
  const isLocal = host === "localhost" || host === "127.0.0.1";
  window.SUCCESS_SCHOLAR_API_BASE = isLocal
    ? "http://127.0.0.1:8000"
    : "https://REPLACE-WITH-YOUR-API-SERVICE.onrender.com";
})();
