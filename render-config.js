(() => {
  const host = window.location.hostname;
  const isLocal = host === "localhost" || host === "127.0.0.1";

  window.SUCCESS_SCHOLAR_API_BASE = isLocal
    ? "http://127.0.0.1:8000"
    : "https://success-scholar-render.onrender.com";
})();
