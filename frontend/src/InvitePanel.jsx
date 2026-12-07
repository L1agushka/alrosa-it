import { useState } from "react";
import { apiFetch } from "./api";
import { Panel } from "./ui";

export default function InvitePanel() {
    const [email, setEmail] = useState("");
    const [invitation, setInvitation] = useState(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [copied, setCopied] = useState(false);

    async function issue(event) {
        event.preventDefault();
        setLoading(true);
        setError("");
        setCopied(false);
        setInvitation(null);
        try {
            const response = await apiFetch("/api/v1/admin/invites", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email }),
            });
            if (!response.ok) {
                setError(response.status === 409 ? "Учётная запись с этой почтой уже существует."
                    : response.status === 422 ? "Проверьте рабочую почту."
                    : "Не удалось выпустить приглашение. Попробуйте ещё раз.");
                return;
            }
            const data = await response.json();
            const link = new URL(window.location.pathname, window.location.origin);
            link.hash = new URLSearchParams({ invite: data.code }).toString();
            setInvitation({ link: link.href, expiresAt: data.expires_at });
        } catch {
            setError("Не удалось связаться с сервером. Проверьте подключение.");
        } finally {
            setLoading(false);
        }
    }

    async function copy() {
        try {
            await navigator.clipboard.writeText(invitation.link);
            setCopied(true);
        } catch {
            document.getElementById("invite-link")?.select();
        }
    }

    return (
        <Panel title="Пригласить коллегу" hint="Проверьте рабочую почту и передайте ссылку только её владельцу.">
            <form className="invite-fields" onSubmit={issue} aria-busy={loading}>
                <label className="login-field" htmlFor="invite-email">
                    Рабочая почта
                    <input className="search" id="invite-email" name="email" type="email" maxLength={255}
                        autoComplete="off" required value={email} onChange={event => {
                            setEmail(event.target.value);
                            setInvitation(null);
                            setCopied(false);
                            setError("");
                        }} disabled={loading} />
                </label>
                <button type="submit" className="primary-btn" disabled={loading}>
                    {loading ? "Выпускаем…" : "Выпустить приглашение"}
                </button>
            </form>
            {error && <p className="error" role="alert">{error}</p>}
            {invitation && <div className="invite-result">
                <div className="invite-fields">
                    <label className="login-field" htmlFor="invite-link">
                        Одноразовая ссылка
                        <input className="search" id="invite-link" value={invitation.link} readOnly
                            onFocus={event => event.target.select()} />
                    </label>
                    <button className="ghost-btn" type="button" onClick={copy}>Скопировать ссылку</button>
                </div>
                <p className="muted">Действует до {new Date(invitation.expiresAt).toLocaleString("ru-RU")}.
                    Новое приглашение для той же почты отменит прежнее.</p>
                <span role="status">{copied ? "Ссылка скопирована." : ""}</span>
            </div>}
            <p className="muted">Коллега получит роль наблюдателя. Роль можно изменить в списке пользователей.</p>
        </Panel>
    );
}
