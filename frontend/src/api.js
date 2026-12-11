
// frontend/src/api.js

// Это только маркер состояния авторизации, НЕ JWT.
let sessionMarker = "";

export function getToken() {
    return sessionMarker;
}

export function setSessionActive(active) {
    sessionMarker = active ? "authenticated" : "";
}

function getCsrfToken() {
    const item = document.cookie
        .split("; ")
        .find(row => row.startsWith("csrf_token="));

    return item ? decodeURIComponent(item.split("=").slice(1).join("=")) : "";
}

function buildHeaders(options = {}) {
    const headers = new Headers(options.headers);
    const method = (options.method || "GET").toUpperCase();

    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
        const csrf = getCsrfToken();
        if (csrf) headers.set("X-CSRF-Token", csrf);
    }

    return headers;
}

let refreshPromise = null;

async function refreshSession() {
    if (!refreshPromise) {
        refreshPromise = fetch("/api/v1/auth/refresh", {
            method: "POST",
            credentials: "include",
            headers: buildHeaders({ method: "POST" }),
        })
            .then(response => response.ok)
            .catch(() => false)
            .finally(() => {
                refreshPromise = null;
            });
    }

    return refreshPromise;
}

export async function apiFetch(url, options = {}) {
    const request = () => fetch(url, {
        ...options,
        credentials: "include",
        headers: buildHeaders(options),
    });

    let response = await request();

    const isAuthEndpoint =
        url.includes("/api/v1/auth/token") ||
        url.includes("/api/v1/auth/register") ||
        url.includes("/api/v1/auth/showcase") ||
        url.includes("/api/v1/auth/refresh") ||
        url.includes("/api/v1/auth/logout");

    if (
        response.status === 401 &&
        !isAuthEndpoint &&
        !options.signal?.aborted
    ) {
        const refreshed = await refreshSession();

        if (refreshed) {
            response = await request();
        } else if (sessionMarker) {
            setSessionActive(false);
            window.location.reload();
        }
    }

    return response;
}
