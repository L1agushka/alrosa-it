import { useState } from "react";
import { apiFetch } from "./api";
import { Panel } from "./ui";

export default function InvitePanel() {
    const [email, setEmail] = useState("");
    const [invitation, setInvitation] = useState(null);
    const [pending, setPending] = useState(null);
    const [error, setError] = useState("");
    const [copied, setCopied] = useState(false);
    const [revoked, setRevoked] = useState(false);

    async function submit(event) {
        event.preventDefault();
        const revoke = event.nativeEvent.submitter?.value === "revoke";
        setPending(revoke ? "revoke" : "issue");
        setError("");
        setCopied(false);
        setRevoked(false);
        try {
            const response = await apiFetch(revoke ? "/api/v1/admin/invites/revoke" : "/api/v1/admin/invites", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email }),
            });
            if (!response.ok) {
                setError(response.status === 409 ? "Учётная запись с этой почтой уже существует."
                    : response.status === 422 ? "Проверьте рабочую почту."
                    : "Не удалось обновить приглашение. Попробуйте ещё раз.");
                return;
            }
            if (revoke) {
                setInvitation(null);
                setRevoked(true);
                return;
            }
            const data = await response.json();
            const link = new URL(window.location.pathname, window.location.origin);
            link.hash = new URLSearchParams({ invite: data.code }).toString();
            setInvitation({ link: link.href, expiresAt: data.expires_at });
        } catch {
            setError("Не удалось связаться с сервером. Проверьте подключение.");
        } finally {
            setPending(null);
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
            <form className="invite-fields invite-actions" onSubmit={submit} aria-busy={pending !== null}>
                <label className="login-field" htmlFor="invite-email">
                    Рабочая почта
                    <input className="search" id="invite-email" name="email" type="email" maxLength={255}
                        autoComplete="off" required value={email} onChange={event => {
                            setEmail(event.target.value);
                            setInvitation(null);
                            setCopied(false);
                            setRevoked(false);
                            setError("");
                        }} disabled={pending !== null} />
                </label>
                <div>
                    <button type="submit" value="issue" className="primary-btn" disabled={pending !== null}>
                        {pending === "issue" ? "Выпускаем…" : "Выпустить приглашение"}
                    </button>
                    <button type="submit" value="revoke" className="ghost-btn" disabled={pending !== null}>
                        {pending === "revoke" ? "Отзываем…" : "Отозвать приглашение"}
                    </button>
                </div>
            </form>
            {error && <p className="error" role="alert">{error}</p>}
            {revoked && <p className="admin-notice" role="status">Для этой почты больше нет действующего приглашения.</p>}
            {invitation && <div className="invite-result">
                <div className="invite-fields">
                    <label className="login-field" htmlFor="invite-link">
                        Одноразовая ссылка
                        <input className="search" id="invite-link" value={invitation.link} readOnly
                            onFocus={event => event.target.select()} />
                    </label>
                    <button className="ghost-btn" type="button" disabled={pending !== null} onClick={copy}>Скопировать ссылку</button>
                </div>
                <p className="muted">Действует до {new Date(invitation.expiresAt).toLocaleString("ru-RU")}.
                    Новое приглашение для той же почты отменит прежнее.</p>
                <span role="status">{copied ? "Ссылка скопирована." : ""}</span>
            </div>}
            <p className="muted">Коллега получит роль наблюдателя. Роль можно изменить в списке пользователей.</p>
        </Panel>
    );
}
