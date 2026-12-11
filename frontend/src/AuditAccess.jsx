import { useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import { Panel } from "./ui";

export default function AuditAccess({ auditId }) {
    const [grants, setGrants] = useState(null);
    const [email, setEmail] = useState("");
    const [error, setError] = useState("");
    const [notice, setNotice] = useState("");
    const [busy, setBusy] = useState(false);
    const [retry, setRetry] = useState(0);
    const linkInput = useRef(null);
    const path = `/api/v1/audit/history/${auditId}/access`;
    const link = new URL(window.location.pathname, window.location.origin);
    link.searchParams.set("audit", auditId);

    useEffect(() => {
        if (grants !== null) return;
        const controller = new AbortController();
        let live = true;
        apiFetch(path, {signal: controller.signal}).then(async response => {
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (live) setGrants(data);
        }).catch(() => { if (live) setError("Не удалось загрузить список доступа."); });
        return () => { live = false; controller.abort(); };
    }, [path, grants, retry]);

    async function copyLink() {
        try {
            await navigator.clipboard.writeText(link.href);
            setNotice("Ссылка скопирована.");
        } catch {
            linkInput.current?.focus();
            setNotice("Ссылка выделена. Скопируйте её вручную.");
        }
    }

    async function grant(event) {
        event.preventDefault();
        setBusy(true);
        setError("");
        setNotice("");
        try {
            const response = await apiFetch(path, {
                method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({email}),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data?.error?.message || "Не удалось выдать доступ.");
            setGrants(previous => [...previous.filter(item => item.user_id !== data.user_id), data]);
            setEmail("");
            setNotice(`Доступ к просмотру открыт для ${data.email}.`);
        } catch (failure) { setError(failure.message); }
        finally { setBusy(false); }
    }

    async function revoke(user) {
        setBusy(true);
        setError("");
        setNotice("");
        try {
            const response = await apiFetch(`${path}/${user.user_id}`, {method: "DELETE"});
            if (!response.ok) throw new Error();
            setGrants(previous => previous.filter(item => item.user_id !== user.user_id));
            setNotice(`Доступ для ${user.email} отозван.`);
        } catch { setError("Не удалось отозвать доступ. Попробуйте ещё раз."); }
        finally { setBusy(false); }
    }

    return <Panel title="Доступ к проверке" className="audit-access-panel"
        hint="Получатель увидит весь снимок проверки, в том числе строки других отделов. Проверьте состав реестра перед выдачей доступа.">
        <form className="invite-fields" onSubmit={grant}>
            <label className="login-field">Рабочая почта получателя
                <input className="search" type="email" required maxLength={255} value={email}
                    onChange={event => setEmail(event.target.value)} />
            </label>
            <button className="primary-btn" disabled={busy || grants === null}>Открыть просмотр</button>
        </form>
        {error && <p role="alert" className="error">{error}</p>}
        {grants === null && error && <button type="button" className="ghost-btn" onClick={() => {setError(""); setRetry(value => value + 1);}}>Загрузить список снова</button>}
        {notice && <p role="status" className="admin-notice">{notice}</p>}
        {grants === null && !error && <p role="status">Загружаем список доступа…</p>}
        {grants?.length > 0 && <>
            <div className="invite-fields">
                <label className="login-field">Ссылка для получателя
                    <input className="search" ref={linkInput} value={link.href} readOnly onFocus={event => event.target.select()} />
                </label>
                <button type="button" className="ghost-btn" onClick={copyLink}>Скопировать ссылку</button>
            </div>
            <ul className="audit-grants">{grants.map(user => <li key={user.user_id}>
                <div><strong>{user.full_name}</strong><small>{user.email}{user.is_active ? "" : " · Учётная запись заблокирована"}</small></div>
                <button className="ghost-btn" disabled={busy} onClick={() => revoke(user)}>Отозвать доступ</button>
            </li>)}</ul>
        </>}
    </Panel>;
}
