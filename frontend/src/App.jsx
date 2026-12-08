import { clearClarificationDrafts } from "./assistant/clarificationDraft";
import { clearPlanDrafts } from "./assistant/planDraft";
import Assistant from "./assistant/Assistant";
import Overview from "./Overview";
import Icon from "./Icon";
import RulesAndNLPTab from "./RulesAndNLPTab";
import WorkstationModal from "./WorkstationModal";
import SoftwareCatalog from "./SoftwareCatalog";
import AdminPanel from "./AdminPanel"; // 🆕 Импорт панели администратора
import { useEffect, useMemo, useState } from "react";
import "./App.css";
import "./Design.css";
import { Count, Panel } from "./ui";
import Builder from "./Builder";
import DepartmentReport from "./DepartmentReport";
import { effectiveCriteria, policyValues } from "./groupCriteria";
import Workstations from "./Workstations";
import Welcome from "./Welcome";
import MLAnalytics from "./MLAnalytics";
import LoginScreen from "./LoginScreen.jsx";
import { download } from "./engine";
import { apiFetch } from "./api.js";

const navigation = [
 { id: "assistant", icon: "chat", title: "Ассистент миграции" },
 { id: "dashboard", icon: "overview", title: "Обзор готовности" },
 { id: "workstations", icon: "workstations", title: "Рабочие места" },
 { id: "criteria", icon: "criteria", title: "Критерии групп" },
 { id: "waves", icon: "waves", title: "Волны перехода" },
 { id: "report", icon: "report", title: "Отчёт" },
 { id: "nlp-rules", icon: "rules", title: "Правила ПО" },
 { id: "builder", icon: "builder", title: "Конфигуратор ПК" },
 { id: "ml", icon: "ml", title: "Исследование ML" },
 { id: "admin", icon: "admin", title: "Управление" },
];

function workspaceState(user) {
    try {
        const saved = JSON.parse(sessionStorage.getItem(`migration-desk:workspace:${user.id}`));
        if (navigation.some(item => item.id === saved?.page) && (saved.page !== "admin" || user.role === "admin")) return saved;
    } catch { /* A new tab starts with the mode picker. */ }
    return null;
}


/* ─────────────────────────────────────────────
   Критерии: пороги (из ОС) + веса (из CriteriaWeight)
   ───────────────────────────────────────────── */
function Criteria({ c, set, osProfiles = [], fallbackTarget, canEdit }) {
    const targetOs = c.target_os || fallbackTarget;
    const selectedOs = osProfiles.find(p => p.name === targetOs);
    const osMinimums = {minRam:selectedOs?.min_ram_gb, minCores:selectedOs?.min_cpu_cores, minDisk:selectedOs?.min_disk_gb};
    const thresholdRow = (key, label, min, max, step) => (
        <label className="slider" key={key}>
            <span>{label}<strong>{c[key]}</strong></span>
            <input
                type="range"
                min={Math.max(min, osMinimums[key] || 0)} max={Math.max(max, c[key])} step={step}
                value={c[key]}
                disabled={!canEdit}
                onChange={(e) => set({ ...c, [key]: +e.target.value })}
            />
        </label>
    );

    const weightRow = (code, label) => {
        const value = c.weights?.[code] ?? 0;
        return (
            <label className="slider" key={code}>
                <span>{label}<strong>{value}</strong></span>
                <input
                    type="range"
                    min={0} max={100} step={5}
                    value={value}
                    disabled={!canEdit}
                    onChange={(e) =>
                        set({ ...c, weights: { ...c.weights, [code]: +e.target.value } })
                    }
                />
            </label>
        );
    };

    return (
        <div className="sliders">
            {osProfiles.length > 0 && (
                <label className="slider">
                    <span>Целевая ОС группы</span>
                    <select className="search" value={c.target_os || ""} disabled={!canEdit}
                        onChange={event => set({ ...c, target_os: event.target.value || null })}>
                        <option value="">По умолчанию · {fallbackTarget}</option>
                        {osProfiles.map((p) => (
                            <option key={p.id} value={p.name}>{p.name}</option>
                        ))}
                    </select>
                </label>
            )}

            <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 8 }}>
                Минимумы оборудования для группы
            </div>
            {thresholdRow("minRam",   "Мин. ОЗУ (ГБ)",       2, 32, 2)}
            {thresholdRow("minCores", "Мин. ядер CPU",       2, 16, 2)}
            {thresholdRow("minDisk",  "Мин. диск (ГБ)",     10, 500, 10)}
            {thresholdRow("maxGap",   "Макс. % ПО без аналога", 0, 100, 5)}

            <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 8 }}>
                Веса критериев (0–100)
            </div>
            {weightRow("ram",              "Вес: мало ОЗУ")}
            {weightRow("cpu",              "Вес: слабый CPU")}
            {weightRow("disk",             "Вес: мало диска")}
            {weightRow("blocker_software", "Вес: блокер ПО")}
            {weightRow("unknown_software", "Вес: ПО без аналога")}

        </div>
    );
}

/* ─────────────────────────────────────────────
   Кнопка запуска анализа
   ───────────────────────────────────────────── */


/* ─────────────────────────────────────────────
   Маппинг серверных данных.
   ───────────────────────────────────────────── */
const mapServerWorkstations = (workstations) => {
    return (workstations || []).map((ws) => {
        const assess = ws.assessment || {};
        const status = {ready: "Готов", upgrade_required: "Частично", blocked: "Не готов"}[assess.status] || "Нет оценки";
        const blockers = (assess.hardware_issues || []).map(text => ({type: "Оборудование", text, fix: "Проверить требования к оборудованию"}));
        for (const issue of assess.blockers || []) {
            blockers.push({type: issue.severity === "software" ? "ПО" : "Ограничение", text: issue.message, fix: "Разобрать причины в карточках рабочих мест"});
        }
        const installed = Array.isArray(ws.installed_software)
            ? ws.installed_software
            : [];

        return {
            fromBackend: true,
            id: ws.workstation_ext_id || ws.workstation_id || `WS-${ws.id}`,
            user: ws.user_fullname || "—",
            department:
                typeof ws.department === "object"
                    ? (ws.department?.name || "—")
                    : (ws.department || "—"),
            os: ws.current_os || "",
            targetOs: assess.target_os_name || "",
            ram: Number(ws.ram_gb) || 0,
            cores: Number(ws.cpu_cores) || 0,
            disk: Number(ws.disk_gb) || 0,
            programs: installed.length,
            installed,
            status,
            wave: assess.wave ? `Волна ${assess.wave}` : "—",
            score: assess.score ?? null,
            blockers,
        };
    });
};

/* ─────────────────────────────────────────────
   Главный компонент
   ───────────────────────────────────────────── */
function App() {
    const [token, setToken] = useState(() => localStorage.getItem("alrosa_token"));
    const [me, setMe] = useState(null);

    const [page, setPage] = useState("dashboard");
    const [fleet, setFleet] = useState([]);
    const [auditSessions, setAuditSessions] = useState([]);
    const [currentSessionId, setCurrentSessionId] = useState(null);
    const [activeAudit, setActiveAudit] = useState(null);
    const [rechecking, setRechecking] = useState(false);

    // Стейт для кастомных правил
    const [policies, setPolicies] = useState([]);
    const [loadingPolicies, setLoadingPolicies] = useState(true);
    const [group, setGroup] = useState("Общий");
    const [policyMessage, setPolicyMessage] = useState("");
    const [newGroup, setNewGroup] = useState("");

    const [policyDrafts, setPolicyDrafts] = useState(() => new Map());
    const [savingPolicy, setSavingPolicy] = useState(false);
    const [osProfiles, setOsProfiles] = useState([]);
    const [rawCompat, setRawCompat] = useState([]);

    const [scanKey, setScanKey] = useState(0);
    const [selected, setSelected] = useState(null);
    const [error, setError] = useState("");
    const [entered, setEntered] = useState(false);
    const [navOpen, setNavOpen] = useState(false);
    const [dataLoading, setDataLoading] = useState(true);
    const [uploading, setUploading] = useState(false);
    const [stationFilter, setStationFilter] = useState({});

    /* ─────────── загрузка при старте ─────────── */
    useEffect(() => {
        if (!token) return;

        // 1) Пользователь
        const account = apiFetch("/api/v1/auth/me")
            .then((r) => (r.ok ? r.json() : null))
            .then(user => {
                const saved = user && workspaceState(user);
                if (saved) {
                    setPage(saved.page);
                    setEntered(true);
                    if (saved.group) setGroup(saved.group);
                }
                setMe(user);
                return saved;
            }).catch(() => null);

        // 4) ОС + последний аудит
        Promise.all([
            apiFetch("/api/v1/catalog/os").then((r) => (r.ok ? r.json() : [])),
            account.then(async saved => {
                if (Number.isInteger(saved?.auditId)) {
                    const response = await apiFetch(`/api/v1/audit/history/${saved.auditId}`);
                    if (response.ok) return response.json();
                }
                const response = await apiFetch("/api/v1/audit/latest");
                if (!response.ok) throw new Error("audit_unavailable");
                return response.json();
            }),
        ])
            .then(([profiles, latest]) => {
                setOsProfiles(profiles || []);

                if (latest?.workstations?.length) {
                    setFleet(mapServerWorkstations(latest.workstations));
                }
                if (latest?.id) setCurrentSessionId(latest.id);
                if (latest?.id) setActiveAudit({id: latest.id, target: latest.target_os_name, version: latest.rules_version, source: latest.source_audit_id, summary: latest.summary});
            })
            .catch(() => setError("Не удалось загрузить сохранённый аудит. Обновите страницу или загрузите реестр повторно."))
            .finally(() => setDataLoading(false));

        // 5) Справочники
        apiFetch("/api/v1/catalog/compatibility")
            .then((r) => (r.ok ? r.json() : []))
            .then(setRawCompat)
            .catch((err) => console.warn("compat:", err));

        apiFetch("/api/v1/audit/history")
            .then((r) => (r.ok ? r.json() : []))
            .then((s) => setAuditSessions(s || []))
            .catch((err) => console.warn("history:", err));


    }, [token]);

    useEffect(() => {
        if (!token || !me || !entered || dataLoading) return;
        try {
            sessionStorage.setItem(`migration-desk:workspace:${me.id}`, JSON.stringify({page, group, auditId: currentSessionId}));
        } catch { /* Session storage can be unavailable in private contexts. */ }
    }, [token, me, entered, dataLoading, page, group, currentSessionId]);

    const loadPolicies = async () => {
        const response = await apiFetch("/api/v1/criteria/groups");
        if (!response.ok) throw new Error("Не удалось загрузить политики групп");
        setPolicies(await response.json());
    };
    useEffect(() => {
        if (token) loadPolicies().catch(e => setError(e.message)).finally(() => setLoadingPolicies(false));
    }, [token]);

    useEffect(() => {
        if (!loadingPolicies && policies.length && !policies.some(policy => policy.group_name === group)) setGroup("Общий");
    }, [loadingPolicies, policies, group]);

    const fallbackTarget = activeAudit?.target || osProfiles[0]?.name || "Astra Linux Special Edition 1.7";
    const settings = policies.find(p => p.group_name === group)?.settings;
    const draft = policyDrafts.get(group) ?? policyValues(settings);
    const criteria = effectiveCriteria(draft, osProfiles, fallbackTarget);
    const setCriteria = values => {
        const changes = Object.fromEntries(Object.entries(values).filter(([key, value]) => criteria[key] !== value));
        setPolicyDrafts(previous => new Map(previous).set(group, {...draft, ...changes}));
        setPolicyMessage("");
    };
    useEffect(() => setPolicyMessage(""), [group]);

    const canEdit = me?.role === "admin" || me?.role === "analyst";
    const groupSelector = (
        <div className="panel group-selector" style={{marginBottom: 20}}>
            <label>Группа рабочих мест
                <select className="search" value={group} disabled={loadingPolicies} onChange={e => setGroup(e.target.value)} style={{marginLeft: 16}}>
                    {policies.map(p => <option key={p.group_name}>{p.group_name}</option>)}
                </select>
            </label>
            {canEdit && <div style={{display:"flex", gap:12, marginTop:12}}>
                <input className="search" aria-label="Новая группа" placeholder="Название новой группы" value={newGroup} onChange={e => setNewGroup(e.target.value)} maxLength={120} />
                <button className="ghost-btn" onClick={async () => {
                    const name = newGroup.trim();
                    if (!name) return;
                    if (policies.some(p => p.group_name === name)) { setGroup(name); setNewGroup(""); return; }
                    try {
                        const res = await apiFetch("/api/v1/criteria/groups", {
                            method:"POST", headers:{"Content-Type":"application/json"},
                            body:JSON.stringify({name})
                        });
                        if (!res.ok) throw new Error("Не удалось создать группу");
                        await loadPolicies(); setGroup(name); setNewGroup("");
                    } catch (e) { setError(e.message); }
                }}>Создать группу</button>
            </div>}
            <p>Политика применяется к рабочим местам этого подразделения в реестре. У каждой группы свои пороги, веса и правила ПО.</p>
            {policyMessage && <p role="status">{policyMessage}</p>}
        </div>
    );
    const rows = fleet;

    const n = (s) => rows.filter((r) => r.status === s).length;
    const ready = n("Готов");

    const blockers = useMemo(() => {
        const m = {};
        rows.forEach((r) => {
            const counted = new Set();
            r.blockers.forEach((b) => {
                if (counted.has(b.type)) return;
                counted.add(b.type);
                m[b.type] = m[b.type] || { count: 0, fix: b.fix };
                m[b.type].count++;
            });
        });
        return Object.entries(m).sort((a, b) => b[1].count - a[1].count);
    }, [rows]);

    const waves = ["Волна 1", "Волна 2", "Волна 3", "—"].map((w) => [
        w,
        rows.filter((r) => r.wave === w),
    ]);

    const openAudit = async id => {
        const response = await apiFetch(`/api/v1/audit/history/${id}`);
        if (!response.ok) throw new Error("Не удалось открыть сохранённую проверку");
        const audit = await response.json();
        setFleet(mapServerWorkstations(audit.workstations));
        setCurrentSessionId(audit.id);
        setActiveAudit({id: audit.id, target: audit.target_os_name, version: audit.rules_version, source: audit.source_audit_id, summary: audit.summary});
        setSelected(null);
    };

    const refreshAuditHistory = async () => {
        const history = await apiFetch("/api/v1/audit/history");
        if (history.ok) setAuditSessions(await history.json());
    };

    const selectAudit = async id => {
        setDataLoading(true); setError("");
        try { await openAudit(id); }
        catch (failure) { setError(failure.message); }
        finally { setDataLoading(false); }
    };

    const recheckAudit = async () => {
        if (!activeAudit || rechecking || uploading) return;
        setRechecking(true); setError("");
        try {
            const response = await apiFetch(`/api/v1/audit/history/${activeAudit.id}/recheck`, {
                method: "POST", headers: {"Content-Type":"application/json"}, body: "{}",
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.message || "Не удалось повторить проверку");
            await openAudit(data.id);
            await refreshAuditHistory();
        } catch (failure) { setError(failure.message); }
        finally { setRechecking(false); }
    };

    /* ─────────── загрузка аудита ─────────── */
    const upload = async (e) => {
        const f = e.target.files[0];
        e.target.value = "";
        return uploadFile(f);
    };

    const uploadFile = async f => {
        if (!f) return;
        setUploading(true);
        let uploadedId = null;
        try {
            setError("");
            const formData = new FormData();
            formData.append("file", f);
            formData.append("target_os", fallbackTarget);

            const res = await apiFetch("/api/v1/audit/upload", {
                method: "POST",
                body: formData,
            });

            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                throw new Error(typeof err.detail === "string" ? err.detail : err.error?.message || "Ошибка при аудите на сервере");
            }

            const data = await res.json();
            uploadedId = data.id;
            await openAudit(data.id);
            setScanKey((k) => k + 1);

            await refreshAuditHistory();
            await loadPolicies();
        } catch (err) {
            setError(err.message);
        }
        setUploading(false);
        return uploadedId;
    };

    /* ─────────── сохранение весов на сервер ─────────── */
    const saveCriteria = async () => {
        setSavingPolicy(true);
        setError("");
        try {
            const res = await apiFetch("/api/v1/criteria/groups?group=" + encodeURIComponent(group), {
                method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify(policyValues(draft))
            });
            const saved = await res.json();
            if (!res.ok) throw new Error(typeof saved.detail === "string" ? saved.detail : "Проверьте значения критериев группы");
            setPolicies(previous => previous.map(policy => policy.group_name === group ? saved : policy));
            setPolicyDrafts(previous => {
                const next = new Map(previous);
                if (next.get(group) === draft) next.delete(group);
                return next;
            });
            setPolicyMessage(`Политика «${group}» сохранена. Повторите проверку в обзоре, чтобы применить изменения.`);
        } catch(e) { setError(e.message); }
        finally { setSavingPolicy(false); }
    };

    /* ─────────── экспорт / scan ─────────── */
    const exportReport = () =>
        download(
            "otchet-migracii.csv",
            "audit_id;rules_version;target_os;id;user;department;status;wave;blockers\n" +
            rows
                .map((r) =>
                    [
                        activeAudit?.id, activeAudit?.version, r.targetOs || activeAudit?.target, r.id, r.user, r.department, r.status, r.wave,
                        r.blockers.map((b) => b.text).join(" | "),
                    ].map(value => {
                        let text = String(value ?? "");
                        if (/^[\s\uFEFF]*[=+@-]|^[\t\r\n]/.test(text)) text = "'" + text;
                        return '"' + text.replaceAll('"', '""') + '"';
                    }).join(";")
                )
                .join("\n")
        );


    /* ─────────── guard ─────────── */
    if (!token) {
        return (
            <LoginScreen
                onLogin={(t) => {
                    localStorage.setItem("alrosa_token", t);
                    setToken(t);
                }}
            />
        );
    }

    const isAdmin = me?.role === "admin"; // 🆕 Отдельный флаг для админа

    return (
        <div className={`app ${navOpen ? "nav-open" : ""}`}>
            <a className="skip-link" href="#main-content">К содержимому</a>
            {!entered && (
                <Welcome
                    onEnter={(mode) => {
                        setPage(mode);
                        setEntered(true);
                        setScanKey((k) => k + 1);
                    }}
                />
            )}

            <aside className="sidebar" inert={!entered ? true : undefined}>
                <div className="brand">
                    <svg viewBox="0 0 32 32" className="brand-logo">
                        <path d="M16 2 28 12 16 30 4 12Z" />
                        <path d="M4 12h24M11 12l5 18 5-18M11 12l5-10 5 10" />
                    </svg>
                    <div>
                        <div className="brand-title">Migration Desk</div>
                        <div className="brand-subtitle">Центр миграции</div>
                    </div>
                </div>
                <button className="mode-switch" onClick={() => { setEntered(false); setNavOpen(false); }}>Выбрать режим<Icon name="arrow"/></button>
                <nav className="navigation" aria-label="Разделы сервиса">
                    {navigation.filter(i => i.id !== "admin" || isAdmin).map((i) => (
                        <button
                            key={i.id}
                            aria-current={page === i.id ? "page" : undefined}
                            className={`nav-item ${page === i.id ? "active" : ""}`}
                            onClick={() => { if (i.id === "workstations") setStationFilter({}); setPage(i.id); setNavOpen(false); }}
                        >
                            <Icon name={i.icon} className="nav-icon"/>
                            <span>{i.title}</span>
                        </button>
                    ))}
                </nav>
                <div className="user-card">
                    <div className="avatar">{me?.full_name?.[0] || "?"}</div>
                    <div className="user-info">
                        <div style={{ fontWeight: 600, fontSize: 13 }}>
                            {me?.full_name || "Пользователь"}
                        </div>
                        <span>{me?.role || ""}</span>
                    </div>
                    <button
                        className="ghost-btn"
                        style={{ padding: "4px 8px", fontSize: 11 }}
                        onClick={() => {
                            localStorage.removeItem("alrosa_token");
                            if (me) sessionStorage.removeItem(`migration-desk:workspace:${me.id}`);
                            setToken(null);
                            setMe(null); setFleet([]); setCurrentSessionId(null); setActiveAudit(null); setAuditSessions([]); setEntered(false);
                            setGroup("Общий"); setPolicyDrafts(new Map()); setDataLoading(true); setLoadingPolicies(true);
                            clearClarificationDrafts();
                            clearPlanDrafts();
                        }}
                    >
                        Выйти
                    </button>
                </div>
            </aside>

            <main className={`main ${page === "assistant" ? "assistant-main" : ""}`} inert={!entered ? true : undefined} id="main-content" tabIndex={-1}>
                <header className="topbar"><button className="mobile-menu icon-button" aria-label={navOpen ? "Закрыть навигацию" : "Открыть навигацию"} aria-expanded={navOpen} onClick={() => setNavOpen(!navOpen)}><Icon name={navOpen ? "close" : "menu"}/></button>
                    <h1 key={page}>
                        {navigation.find((i) => i.id === page)?.title || "Панель"}
                    </h1>
                    <div className="topbar-actions">{page === "assistant" ? <button className="ghost-btn" onClick={() => setPage("dashboard")}>Самостоятельный анализ<Icon name="arrow"/></button> : <button className="ghost-btn" onClick={() => setPage("assistant")}>Спросить ассистента<Icon name="chat"/></button>}</div>
                </header>

                <div className="page" key={page}>
                    {error && <div className="error" role="alert">{error}</div>}
                    {page === "assistant" && me && <Assistant owner={me.id} showcase={me.showcase} onAuditChanged={async id => { await selectAudit(id); await refreshAuditHistory(); }} currentSessionId={currentSessionId} auditSessions={auditSessions} onUpload={uploadFile} uploading={uploading} canEdit={canEdit}/>}
                    {page === "dashboard" && <Overview rows={rows} blockers={blockers} audit={activeAudit} history={auditSessions} rechecking={rechecking} onRecheck={recheckAudit} onSelectAudit={selectAudit} loading={dataLoading} scanKey={scanKey} onPick={setSelected} canEdit={canEdit} onUpload={upload} onCriteria={() => setPage("criteria")} onReport={() => setPage("report")} onDepartment={department => { setStationFilter({department}); setPage("workstations"); }} onReason={reason => { setStationFilter({reason}); setPage("workstations"); }}/>}

                    {page === "workstations" && (
                        <Workstations
                            key={JSON.stringify(stationFilter)}
                            initialDepartment={stationFilter.department}
                            initialReason={stationFilter.reason}
                            rows={rows}
                            onPick={setSelected}
                            onUpload={upload}
                            uploading={uploading}
                            error={error}
                            canEdit={canEdit}
                        />
                    )}

                    {page === "criteria" && (
                        <div>{groupSelector}<section className="content-grid">
                            <Panel
                                title={"Критерии: " + group}
                                hint="Предпросмотр текущей политики. История аудитов сохраняет результат на момент загрузки."
                                className="group-criteria-panel"
                                action={canEdit && settings && <button type="button" className="primary-btn" onClick={saveCriteria}
                                    disabled={savingPolicy || dataLoading || !policyDrafts.has(group)}>
                                    {savingPolicy ? "Сохраняем…" : "Сохранить политику группы"}
                                </button>}
                            >
                                {loadingPolicies || dataLoading ? <p role="status">Загружаем политику группы…</p> : <Criteria
                                    c={criteria}
                                    set={setCriteria}
                                    osProfiles={osProfiles}
                                    fallbackTarget={fallbackTarget}
                                    canEdit={canEdit && Boolean(settings)}
                                />}
                            </Panel>
                            <Panel
                                title="Справочник совместимости ПО"
                                hint="Каталог решений и аналогов из базы данных"
                            >
                                <SoftwareCatalog compatibility={rawCompat} rules={policies.find(p => p.group_name === group)?.rules || []} targetOs={criteria.target_os || fallbackTarget} group={group} />
                            </Panel>
                        </section></div>
                    )}

                    {page === "waves" && (
                        <section className="wave-cols">
                            {waves.map(([w, list], i) => (
                                <div className="panel" key={w} style={{ "--i": i }}>
                                    <div className="panel-header">
                                        <div>
                                            <h3>{w === "—" ? "Не определено" : w}</h3>
                                            <p>{list.length} рабочих мест</p>
                                        </div>
                                    </div>
                                    <div className="chips">
                                        {list.slice(0, 36).map((r, k) => (
                                            <span
                                                key={r.id}
                                                className={`mini ${
                                                    r.status === "Готов"
                                                        ? "ok"
                                                        : r.status === "Частично"
                                                            ? "warn"
                                                            : "bad"
                                                }`}
                                                style={{ "--k": k }}
                                                onClick={() => setSelected(r)}
                                            >
                        {r.id.slice(4)}
                      </span>
                                        ))}
                                        {list.length > 36 && (
                                            <span className="more">+{list.length - 36}</span>
                                        )}
                                    </div>
                                </div>
                            ))}
                        </section>
                    )}

                    {page === "report" && (
                        <>
                            <Panel
                                title="Итоги и рекомендации"
                                className="report-summary"
                                hint={activeAudit ? `Сохранённая проверка №${activeAudit.id} · ОС по умолчанию: ${activeAudit.target}` : "Загрузите реестр, чтобы сформировать отчёт"}
                                action={
                                    <div className="tools">
                                        <button className="ghost-btn" disabled={!activeAudit} onClick={exportReport}>
                                            Скачать CSV
                                        </button>
                                        <button
                                            className="ghost-btn"
                                            onClick={() => window.print()}
                                        >
                                            Печать
                                        </button>
                                    </div>
                                }
                            >
                                <div className="stats-grid">
                                    {[
                                        ["Всего", rows.length, ""],
                                        ["Готовы", ready, "ok"],
                                        ["Частично", n("Частично"), "warn"],
                                        ["Не готовы", n("Не готов"), "bad"],
                                    ].map(([l, v, t], i) => (
                                        <div className={`stat-card ${t}`} key={l} style={{ "--i": i }}>
                                            <span>{l}</span>
                                            <strong><Count to={v} /></strong>
                                        </div>
                                    ))}
                                </div>
                            </Panel>
                            <DepartmentReport rows={rows} audit={activeAudit} />
                            <Panel title="Что сделать">
                                <ol className="recs">
                                    <li>
                                        <strong>Волна 1 ({waves[0][1].length} мест).</strong>{" "}
                                        По сохранённой проверке эти места входят в первую очередь. Подтвердите рабочие сценарии перед переходом.
                                    </li>
                                    {blockers.map(([t, v]) => (
                                        <li key={t}>
                                            <strong>{t}: {v.count} мест.</strong> {v.fix}.
                                        </li>
                                    ))}
                                    <li>
                                        <strong>Волна 3 ({waves[2][1].length} мест).</strong>{" "}
                                        Сначала согласовать замену ПО с пользователями.
                                    </li>
                                </ol>
                            </Panel>
                        </>
                    )}

                    {page === "builder" && <Builder policies={policies} initialGroup={group} osProfiles={osProfiles} fallbackTarget={fallbackTarget} />}
                    {page === "ml" && <MLAnalytics fleet={fleet} sessionId={currentSessionId} onPick={setSelected} />}

                    {page === "nlp-rules" && (
                        <div>{groupSelector}<RulesAndNLPTab key={group}
                            group={group}
                            canEdit={canEdit}
                            onRulesChanged={(rules) => setPolicies(prev => prev.map(p => p.group_name === group ? {...p, rules} : p))}
                        /></div>
                    )}

                    {/* 🆕 Вкладка управления пользователями (только для админа) */}
                    {page === "admin" && isAdmin && <AdminPanel currentUserId={me.id} />}
                </div>
            </main>

            {selected && (
                <WorkstationModal selected={selected} onClose={() => setSelected(null)} />
            )}
        </div>
    );
}

export default App;
