// frontend/src/api.js
export function getToken() {
    return localStorage.getItem("alrosa_token") || "";
}

export async function apiFetch(url, options = {}) {
    const token = getToken();
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(url, {
        ...options,
        headers,
    });

    if (res.status === 401 && token && token === getToken() && !options.signal?.aborted) {
        // токен протух — выкидываем на логин
        localStorage.removeItem("alrosa_token");
        window.location.reload();
    }

    return res;
}
