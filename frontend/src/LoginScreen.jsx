import { useEffect, useRef, useState } from "react";

const inviteCodePattern = /^[A-Za-z0-9_-]{43}$/;
const passwordBytes = new TextEncoder();
const showcaseLoginRequired = import.meta.env.VITE_SHOWCASE_LOGIN_REQUIRED === "true";

function inviteFromLocation() {
    return new URLSearchParams(window.location.hash.slice(1)).get("invite");
}

function parseInvitation(value) {
    const trimmed = value.trim();
    if (inviteCodePattern.test(trimmed)) return trimmed;
    const link = URL.canParse(trimmed) ? new URL(trimmed) : null;
    return new URLSearchParams(link?.hash.slice(1)).get("invite") ?? "";
}


function ShowcaseEntry({ onLogin }) {
    const [pending, setPending] = useState(false);
    const [error, setError] = useState("");
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");

    async function start(event) {
        event.preventDefault();
        if (pending) return;

        const credentials = `${username.trim()}:${password}`;
        if (showcaseLoginRequired && !/^[\x21-\x7e]+$/.test(credentials)) {
            setError("Проверьте логин и пароль со слайда.");
            return;
        }
        setPending(true);
        setError("");

        try {
            const response = await fetch("/api/v1/auth/showcase", {
                method: "POST",
                credentials: "include",
                headers: showcaseLoginRequired
                    ? { Authorization: `Basic ${btoa(credentials)}` }
                    : undefined,
            });

            if (response.status === 401 && showcaseLoginRequired) {
                setError("Проверьте логин и пароль со слайда.");
                return;
            }

            if (response.status === 429) {
                setError(
                    "Все гостевые места заняты. Обратитесь к команде у стенда."
                );
                return;
            }

            if (!response.ok) {
                setError(
                    "Не удалось открыть демонстрацию. Проверьте подключение и попробуйте ещё раз."
                );
                return;
            }

            const data = await response.json();

            if (data?.authenticated !== true) {
                setError("Сервер не подтвердил вход в демонстрацию.");
                return;
            }

            onLogin();
        } catch {
            setError(
                "Не удалось связаться с сервером. Проверьте подключение и попробуйте ещё раз."
            );
        } finally {
            setPending(false);
        }
    }

    return (
        <main className="login-page">
            <section className="login-content" aria-labelledby="showcase-title">
                <header className="login-heading">
                    <h1 id="showcase-title">
                        {showcaseLoginRequired ? "Вход в Migration Desk" : "Попробуйте Migration Desk"}
                    </h1>
                    <p>
                        Гостевое пространство доступно 7 дней. Затем его данные удаляются при очистке стенда. Проверьте готовность
                        рабочих мест или попросите ассистента предложить правку.
                    </p>
                </header>

                <form className="login-form" aria-busy={pending} onSubmit={start}>
                    {showcaseLoginRequired && (
                        <>
                            <label className="login-field">
                                Логин
                                <input className="search" name="username" autoComplete="username"
                                    value={username} onChange={event => setUsername(event.target.value)}
                                    maxLength={64} required />
                            </label>
                            <label className="login-field">
                                Пароль
                                <input className="search" name="password" type="password" autoComplete="current-password"
                                    value={password} onChange={event => setPassword(event.target.value)}
                                    maxLength={72} required />
                            </label>
                        </>
                    )}
                    {error && (
                        <p className="error" role="alert">
                            {error}
                        </p>
                    )}

                    <button
                        className="primary-btn"
                        type="submit"
                        disabled={pending}
                    >
                        {pending ? "Готовим реестр…" : showcaseLoginRequired ? "Войти" : "Открыть демонстрацию"}
                    </button>

                    <small>
                        {showcaseLoginRequired
                            ? "Введите логин и пароль со слайда. Ассистент сможет отправлять запросы и данные учебного реестра внешней модели. Режим конфиденциальности можно включить в чате. Используйте только учебные данные."
                            : "Почта и пароль не нужны. Используйте только учебные данные."}
                    </small>
                </form>
            </section>
        </main>
    );
}


export default function LoginScreen({ onLogin }) {
    const [showcase, setShowcase] = useState(false);
    const [linkCode] = useState(inviteFromLocation);
    const [registering, setRegistering] = useState(linkCode !== null);
    const [code, setCode] = useState(linkCode ?? "");
    const [email, setEmail] = useState("");
    const [fullName, setFullName] = useState("");
    const [password, setPassword] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [error, setError] = useState("");
    const [loading, setLoading] = useState(false);
    const heading = useRef(null);
    const switched = useRef(false);

    useEffect(() => {
        const controller = new AbortController();
        fetch("/api/v1/auth/showcase", { signal: controller.signal })
            .then(response => response.ok ? response.json() : null)
            .then(data => setShowcase(data?.enabled === true))
            .catch(() => {});
        return () => controller.abort();
    }, []);

    useEffect(() => {
        if (linkCode !== null) {
            window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
        }
    }, [linkCode]);

    useEffect(() => {
        if (switched.current) heading.current?.focus();
    }, [registering]);

    function switchMode() {
        switched.current = true;
        setError("");
        setPassword("");
        setShowPassword(false);
        setRegistering(!registering);
    }

    async function submit(event) {
        event.preventDefault();
        setError("");
        const invitation = parseInvitation(code);
        if (registering) {
            if (!inviteCodePattern.test(invitation)) {
                setError("Вставьте ссылку или код, который выдал администратор.");
                return;
            }
            if (!fullName.trim()) {
                setError("Укажите имя, под которым вас узнают коллеги.");
                return;
            }
            if ([...password].length < 12 || passwordBytes.encode(password).length > 72) {
                setError("Пароль должен содержать от 12 символов и занимать до 72 байт.");
                return;
            }
        }

        setLoading(true);
        const payload = registering
            ? { code: invitation, full_name: fullName.trim(), password }
            : new URLSearchParams({ username: email.trim(), password });
        try {
            const response = await fetch(registering ? "/api/v1/auth/register" : "/api/v1/auth/token", {
                method: "POST",
                headers: { "Content-Type": registering ? "application/json" : "application/x-www-form-urlencoded" },
                body: registering ? JSON.stringify(payload) : payload,
            });
            if (response.ok) {
                onLogin();
            } else if (registering && response.status === 400) {
                setError("Срок приглашения истёк или ссылка уже использована. Попросите администратора выдать новую.");
            } else if (registering && response.status === 422) {
                setError("Проверьте код, имя и пароль.");
            } else if (response.status === 401) {
                setError("Проверьте почту и пароль.");
            } else {
                setError("Сервис временно недоступен. Попробуйте ещё раз.");
            }
        } catch {
            setError("Не удалось связаться с сервером. Проверьте подключение.");
        } finally {
            setLoading(false);
        }
    }

    if (showcaseLoginRequired || showcase) return <ShowcaseEntry onLogin={onLogin} />;

    return (
        <main className="login-page">
            <section className="login-content" aria-labelledby="login-title">
                <header className="login-heading">
                    <h1 id="login-title" tabIndex={-1} ref={heading}>
                        {registering ? "Создайте учётную запись" : "Вход в Migration Desk"}
                    </h1>
                    <p>{registering
                        ? "Приглашение привязано к рабочей почте, которую указал администратор."
                        : "Откройте рабочее пространство для оценки готовности к переходу на отечественное ПО."}
                    </p>
                </header>

                <form key={registering ? "registration" : "login"} className="login-form" onSubmit={submit} aria-busy={loading}>
                    {registering ? <>
                        {!inviteCodePattern.test(linkCode ?? "") && <label className="login-field" htmlFor="invite-code">
                            Ссылка или код приглашения
                            <input id="invite-code" name="invite" autoComplete="off" autoCapitalize="none" spellCheck={false} required
                                value={code} onChange={event => setCode(event.target.value)} />
                        </label>}
                        <label className="login-field" htmlFor="login-name">
                            Имя и фамилия
                            <input id="login-name" name="name" autoComplete="name" maxLength={255} required
                                value={fullName} onChange={event => setFullName(event.target.value)} />
                        </label>
                    </> : <label className="login-field" htmlFor="login-email">
                        Рабочая почта
                        <input id="login-email" name="username" type="email" autoComplete="username" autoCapitalize="none"
                            spellCheck={false} required value={email} onChange={event => setEmail(event.target.value)} />
                    </label>}

                    <div className="login-field">
                        <label htmlFor="login-password">Пароль</label>
                        <div className="login-password">
                            <input id="login-password" name="password" type={showPassword ? "text" : "password"}
                                autoComplete={registering ? "new-password" : "current-password"} required
                                aria-describedby={registering ? "login-password-hint" : undefined}
                                value={password} onChange={event => setPassword(event.target.value)} />
                            <button type="button" className="login-link" aria-controls="login-password"
                                aria-label={showPassword ? "Скрыть пароль" : "Показать пароль"}
                                onClick={() => setShowPassword(!showPassword)}>
                                {showPassword ? "Скрыть" : "Показать"}
                            </button>
                        </div>
                        {registering && <small id="login-password-hint">От 12 символов. Можно использовать парольную фразу.</small>}
                    </div>
                    {error && <p role="alert" className="error">{error}</p>}
                    <button className="primary-btn" type="submit" disabled={loading}>
                        {registering ? (loading ? "Создаём…" : "Создать учётную запись") : (loading ? "Входим…" : "Войти")}
                    </button>
                </form>

                <div className="login-switch">
                    <span>{registering ? "Уже есть учётная запись?" : "Первый вход?"}</span>
                    <button className="login-link" type="button" disabled={loading} onClick={switchMode}>
                        {registering ? "Вернуться ко входу" : "Войти по приглашению"}
                    </button>
                </div>
            </section>
        </main>
    );
}
