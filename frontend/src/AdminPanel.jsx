import { useEffect, useState } from "react";
import { Panel } from "./ui";
import { apiFetch } from "./api.js";
import InvitePanel from "./InvitePanel.jsx";

const roles = {
    viewer: "Наблюдатель",
    analyst: "Аналитик",
    admin: "Администратор",
};

async function requestUsers(path = "", options = {}) {
    const response = await apiFetch(`/api/v1/admin/users${path}`, {
        ...options,
        headers: { "Content-Type": "application/json" },
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
        if (typeof data?.detail === "string") throw new Error(data.detail);
        if (response.status === 422) {
            const passwordIssue = data?.error?.issues?.some(issue => issue.loc?.includes("password"));
            throw new Error(passwordIssue ? "Пароль должен содержать от 12 символов и занимать до 72 байт."
                : "Проверьте поля формы.");
        }
        throw new Error("Не удалось выполнить действие. Попробуйте ещё раз.");
    }
    return data;
}

export default function AdminPanel({ currentUserId }) {
    const [users, setUsers] = useState(null);
    const [listError, setListError] = useState("");
    const [createError, setCreateError] = useState("");
    const [notice, setNotice] = useState("");
    const [creating, setCreating] = useState(false);
    const [updating, setUpdating] = useState(null);
    const [confirming, setConfirming] = useState(null);

    async function loadUsers(signal) {
        setListError("");
        try {
            setUsers(await requestUsers("", { signal }));
        } catch (error) {
            if (!signal?.aborted) setListError(error.message);
        }
    }

    useEffect(() => {
        const controller = new AbortController();
        loadUsers(controller.signal);
        return () => controller.abort();
    }, []);

    async function create(event) {
        event.preventDefault();
        const form = event.currentTarget;
        setCreating(true);
        setCreateError("");
        setNotice("");
        try {
            const user = await requestUsers("", {
                method: "POST",
                body: JSON.stringify(Object.fromEntries(new FormData(form))),
            });
            form.reset();
            if (users) setUsers(previous => [...previous, user].sort((a, b) => a.id - b.id));
            else await loadUsers();
            setNotice(`Учётная запись для ${user.email} создана.`);
        } catch (error) {
            setCreateError(error.message === "Failed to fetch" ? "Сервер недоступен. Попробуйте ещё раз." : error.message);
        } finally {
            setCreating(false);
        }
    }

    async function update(user, endpoint, body) {
        setUpdating(user.id);
        setListError("");
        setNotice("");
        try {
            const saved = await requestUsers(`/${user.id}/${endpoint}`, {
                method: "PATCH",
                body: JSON.stringify(body),
            });
            setUsers(previous => previous.map(item => item.id === saved.id ? saved : item));
            setConfirming(null);
            const action = endpoint === "role" ? "Роль обновлена" : saved.is_active ? "Доступ восстановлен" : "Доступ отозван";
            setNotice(`${action} для ${saved.email}.`);
        } catch (error) {
            setListError(error.message === "Failed to fetch" ? "Сервер недоступен. Попробуйте ещё раз." : error.message);
        } finally {
            setUpdating(null);
        }
    }

    return (
        <div className="admin-workspace">
            <InvitePanel />

            <Panel title="Пользователи системы" hint="Назначайте роли и управляйте доступом к рабочему пространству.">
                {notice && <p className="admin-notice" role="status">{notice}</p>}
                {listError && <p className="error" role="alert">{listError}</p>}
                {users === null ? (listError
                    ? <button className="ghost-btn" type="button" onClick={() => loadUsers()}>Загрузить снова</button>
                    : <p className="muted" role="status">Загружаем пользователей…</p>)
                    : users.length === 0 ? <p className="empty">Пригласите коллегу или создайте учётную запись.</p>
                        : <ul className="admin-users">
                            {users.map(user => {
                                const own = user.id === currentUserId;
                                const busy = updating !== null;
                                return <li className="admin-user" key={user.id}>
                                    <div className="admin-identity">
                                        <strong>{user.full_name}{own ? " · вы" : ""}</strong>
                                        <span>{user.email}</span>
                                        <small>№ {user.id} · {new Date(user.created_at).toLocaleDateString("ru-RU")}</small>
                                    </div>
                                    <select aria-label={`Роль: ${user.email}`} value={user.role} disabled={own || busy}
                                        onChange={event => update(user, "role", { role: event.target.value })}>
                                        {Object.entries(roles).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                                    </select>
                                    <div className="admin-access">
                                        <span className={`status ${user.is_active ? "ready" : "blocked"}`}>{user.is_active ? "Активен" : "Заблокирован"}</span>
                                        {!own && <button type="button" className="ghost-btn" disabled={busy}
                                            aria-expanded={user.is_active ? confirming === user.id : undefined}
                                            onClick={() => user.is_active
                                                ? setConfirming(confirming === user.id ? null : user.id)
                                                : update(user, "access", { is_active: true })}>
                                            {updating === user.id ? "Сохраняем…" : user.is_active ? "Заблокировать" : "Восстановить доступ"}
                                        </button>}
                                    </div>

                                    {confirming === user.id && <div className="admin-confirm">
                                        <p>{user.full_name} потеряет доступ. При восстановлении потребуется войти заново.</p>
                                        <div>
                                            <button type="button" className="ghost-btn" disabled={busy} onClick={() => setConfirming(null)}>Отмена</button>
                                            <button type="button" className="primary-btn" disabled={busy}
                                                onClick={() => update(user, "access", { is_active: false })}>Подтвердить блокировку</button>
                                        </div>
                                    </div>}
                                </li>;
                            })}
                        </ul>}
            </Panel>

            <Panel title="Создать учётную запись вручную" hint="Для коллег, которым вы передадите пароль напрямую.">
                {createError && <p className="error" role="alert">{createError}</p>}
                <form className="admin-create" onSubmit={create} aria-busy={creating}>
                    <label className="login-field">Рабочая почта<input className="search" type="email" name="email" maxLength={255} required /></label>
                    <label className="login-field">Имя и фамилия<input className="search" name="full_name" maxLength={255} required /></label>
                    <label className="login-field">
                        Пароль
                        <input className="search" type="password" name="password" autoComplete="new-password" minLength={12}
                            maxLength={72} aria-describedby="admin-password-hint" required />
                        <small id="admin-password-hint">От 12 символов.</small>
                    </label>
                    <label className="login-field">Роль<select name="role">
                        {Object.entries(roles).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select></label>
                    <button className="ghost-btn" type="submit" disabled={creating}>{creating ? "Создаём…" : "Создать учётную запись"}</button>
                </form>
            </Panel>
        </div>
    );
}
