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
import Workstations from "./Workstations";
import Welcome from "./Welcome";
import MLAnalytics from "./MLAnalytics";
import LoginScreen from "./LoginScreen.jsx";
import { defaultCriteria, download } from "./engine";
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


/* ─────────────────────────────────────────────
   Критерии: пороги (из ОС) + веса (из CriteriaWeight)
   ───────────────────────────────────────────── */
function Criteria({ c, set, osProfiles = [], targetOs, setTargetOs, canEdit, onSave }) {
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
                    <span>Целевая ОС<strong>{targetOs}</strong></span>
                    <select
                        className="search"
                        style={{
                            width: "100%", marginTop: 6, padding: "8px 10px", borderRadius: 8,
                            background: "var(--panel-2)", color: "var(--text)",
                            border: "1px solid var(--line)",
                        }}
                        value={targetOs}
                        onChange={(e) => {
                            const p = osProfiles.find((x) => x.name === e.target.value);
                            if (!p) return;
                            setTargetOs(p.name);
                            set({
                                ...c,
                                minRam: p.min_ram_gb,
                                minCores: p.min_cpu_cores,
                                minDisk: p.min_disk_gb,
                            });
                        }}
                    >
                        {osProfiles.map((p) => (
                            <option key={p.id} value={p.name}>{p.name}</option>
                        ))}
                    </select>
                </label>
            )}

            <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 8 }}>
                Пороги оборудования (из выбранной ОС)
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

            {onSave && (
                <button
                    className="ghost-btn"
                    style={{ marginTop: 8 }}
                    onClick={onSave}
                    disabled={!canEdit}
                >
                    Сохранить политику группы
                </button>
            )}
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
    const [group, setGroup] = useState("Общий");
    const [policyMessage, setPolicyMessage] = useState("");
    const [newGroup, setNewGroup] = useState("");

    const [c, setC] = useState(defaultCriteria);
    const [targetOs, setTargetOs] = useState("Astra Linux Special Edition 1.7");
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
        apiFetch("/api/v1/auth/me")
            .then((r) => (r.ok ? r.json() : null))
            .then((u) => setMe(u))
            .catch(() => {});

        // 4) ОС + последний аудит
        Promise.all([
            apiFetch("/api/v1/catalog/os").then((r) => (r.ok ? r.json() : [])),
            apiFetch("/api/v1/audit/latest").then((r) => { if (!r.ok) throw new Error("audit_unavailable"); return r.json(); }),
        ])
            .then(([profiles, latest]) => {
                setOsProfiles(profiles || []);

                const desired = latest?.target_os_name || profiles?.[0]?.name;
                const p =
                    (profiles || []).find((x) => x.name === desired) ||
                    (profiles || [])[0];

                if (p) {
                    setTargetOs(p.name);
                    setC((prev) => ({
                        ...prev,
                        minRam: p.min_ram_gb ?? prev.minRam,
                        minCores: p.min_cpu_cores ?? prev.minCores,
                        minDisk: p.min_disk_gb ?? prev.minDisk,
                    }));
                }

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

    const loadPolicies = async () => {
        const response = await apiFetch("/api/v1/criteria/groups");
        if (!response.ok) throw new Error("Не удалось загрузить политики групп");
        setPolicies(await response.json());
    };
    useEffect(() => {
        if (token) loadPolicies().catch(e => setError(e.message));
    }, [token, fleet]);

    useEffect(() => {
        const settings = policies.find(p => p.group_name === group)?.settings || {};
        const os = osProfiles.find(p => p.name === targetOs);
        setC({
            ...defaultCriteria, ...settings,
            minRam: Math.max(os?.min_ram_gb || 0, settings.minRam ?? os?.min_ram_gb ?? 4),
            minCores: Math.max(os?.min_cpu_cores || 0, settings.minCores ?? os?.min_cpu_cores ?? 2),
            minDisk: Math.max(os?.min_disk_gb || 0, settings.minDisk ?? os?.min_disk_gb ?? 30),
        });
    }, [group, policies, targetOs, osProfiles]);
    useEffect(() => setPolicyMessage(""), [group]);

    const canEdit = me?.role === "admin" || me?.role === "analyst";
    const groupSelector = (
        <div className="panel group-selector" style={{marginBottom: 20}}>
            <label>Группа рабочих мест
                <select className="search" value={group} onChange={e => setGroup(e.target.value)} style={{marginLeft: 16}}>
                    {policies.map(p => <option key={p.group_name}>{p.group_name}</option>)}
                </select>
            </label>
            {canEdit && <div style={{display:"flex", gap:12, marginTop:12}}>
                <input className="search" aria-label="Новая группа" placeholder="Название новой группы" value={newGroup} onChange={e => setNewGroup(e.target.value)} maxLength={255} />
                <button className="ghost-btn" onClick={async () => {
                    const name = newGroup.trim();
                    if (!name) return;
                    if (policies.some(p => p.group_name === name)) { setGroup(name); setNewGroup(""); return; }
                    try {
                        const res = await apiFetch("/api/v1/criteria/groups/" + encodeURIComponent(name), {
                            method:"PUT", headers:{"Content-Type":"application/json"},
                            body:JSON.stringify({...defaultCriteria, minRam:null, minCores:null, minDisk:null})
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
            formData.append("target_os", targetOs);

            const res = await apiFetch("/api/v1/audit/upload", {
                method: "POST",
                body: formData,
            });

            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                throw new Error(err.detail || "Ошибка при аудите на сервере");
            }

            const data = await res.json();
            uploadedId = data.id;
            await openAudit(data.id);
            setScanKey((k) => k + 1);

            await refreshAuditHistory();
        } catch (err) {
            setError(err.message);
        }
        setUploading(false);
        return uploadedId;
    };

    /* ─────────── сохранение весов на сервер ─────────── */
    const saveCriteria = async () => {
        try {
            setError("");
            const res = await apiFetch("/api/v1/criteria/groups/" + encodeURIComponent(group), {
                method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify(c)
            });
            if (!res.ok) throw new Error("Политика не сохранена: проверьте права и значения");
            await loadPolicies();
            setPolicyMessage("Политика группы сохранена. Чтобы применить её к реестру, повторите проверку в обзоре.");
        } catch(e) { setError(e.message); }
    };

    /* ─────────── экспорт / scan ─────────── */
    const exportReport = () =>
        download(
            "otchet-migracii.csv",
            "audit_id;rules_version;target_os;id;user;department;status;wave;blockers\n" +
            rows
                .map((r) =>
                    [
                        activeAudit?.id, activeAudit?.version, activeAudit?.target, r.id, r.user, r.department, r.status, r.wave,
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
                            setToken(null);
                            setMe(null); setFleet([]); setCurrentSessionId(null); setActiveAudit(null); setAuditSessions([]); setEntered(false);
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
                    <div className="topbar-actions">{page === "assistant" ? <button className="ghost-btn" onClick={() => setPage("dashboard")}>Самостоятельный анализ<Icon name="arrow"/></button> : <><button className="ghost-btn" onClick={() => setPage("assistant")}>Спросить ассистента<Icon name="chat"/></button>{canEdit && <label className="upload-action">{uploading ? "Загружаем…" : "Загрузить реестр"}<input type="file" aria-label="Загрузить реестр CSV или XLSX" accept=".csv,.xlsx" onChange={upload} disabled={uploading}/></label>}</>}</div>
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
                            error={error}
                            canEdit={canEdit}
                        />
                    )}

                    {page === "criteria" && (
                        <div>{groupSelector}<section className="content-grid">
                            <Panel
                                title={"Критерии: " + group}
                                hint="Предпросмотр текущей политики. История аудитов сохраняет результат на момент загрузки."
                            >
                                <Criteria
                                    c={c}
                                    set={setC}
                                    osProfiles={osProfiles}
                                    targetOs={targetOs}
                                    setTargetOs={setTargetOs}
                                    canEdit={canEdit}
                                    onSave={canEdit ? saveCriteria : null}
                                />
                            </Panel>
                            <Panel
                                title="Справочник совместимости ПО"
                                hint="Каталог решений и аналогов из базы данных"
                            >
                                <SoftwareCatalog compatibility={rawCompat} rules={policies.find(p => p.group_name === group)?.rules || []} targetOs={targetOs} group={group} />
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
                                hint={activeAudit ? `Сохранённая проверка №${activeAudit.id} · ${activeAudit.target}` : "Загрузите реестр, чтобы сформировать отчёт"}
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

                    {page === "builder" && <Builder criteria={c} />}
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
