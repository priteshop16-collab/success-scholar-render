// Small API helper for the Success Scholar frontend.
// Load this file after the dashboard's HTML. Keep the access token in memory
// for the current tab where possible; use sessionStorage only for a simple demo.
const API_BASE_URL = "http://127.0.0.1:8000";
let successScholarAccessToken = sessionStorage.getItem("ss_access_token") || "";

async function ssApi(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (successScholarAccessToken) headers.Authorization = `Bearer ${successScholarAccessToken}`;

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.detail || `API request failed (${response.status})`);
  }
  return body;
}

async function ssRegister({ full_name, email, password, referral_code = null }) {
  const result = await ssApi("/api/auth/register", {
    method: "POST",
    body: JSON.stringify({ full_name, email, password, referral_code }),
  });
  successScholarAccessToken = result.access_token;
  sessionStorage.setItem("ss_access_token", result.access_token);
  return result.user;
}

async function ssLogin({ email, password }) {
  const result = await ssApi("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  successScholarAccessToken = result.access_token;
  sessionStorage.setItem("ss_access_token", result.access_token);
  return result.user;
}

async function ssLoadDashboard() {
  return ssApi("/api/me/dashboard");
}

async function ssSetActiveCourse(course_id) {
  return ssApi("/api/me/active-course", {
    method: "PUT",
    body: JSON.stringify({ course_id }),
  });
}

async function ssLoadWeeks(course_id) {
  return ssApi(`/api/courses/${encodeURIComponent(course_id)}/weeks`);
}

async function ssLoadWeek(course_id, week_number) {
  return ssApi(`/api/courses/${encodeURIComponent(course_id)}/weeks/${week_number}`);
}

async function ssSubmitQuiz(course_id, week_number, answers) {
  return ssApi(`/api/courses/${encodeURIComponent(course_id)}/weeks/${week_number}/submit`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  });
}

async function ssClaimReward(course_id, milestone_week) {
  return ssApi(`/api/courses/${encodeURIComponent(course_id)}/rewards/${milestone_week}/claim`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

async function ssSetNotifications(enabled) {
  return ssApi("/api/me/notifications", {
    method: "PUT",
    body: JSON.stringify({ enabled }),
  });
}

function ssLogout() {
  successScholarAccessToken = "";
  sessionStorage.removeItem("ss_access_token");
}
