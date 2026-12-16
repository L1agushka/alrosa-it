import { mapServerWorkstations } from './preparation.mjs';
import { Waves, WaveActions, Scenarios, Preparation } from "./Planning";
import PrivacySettings from "./PrivacySettings.jsx";
import { clearClarificationDrafts } from "./assistant/clarificationDraft";
import { clearPlanDrafts } from "./assistant/planDraft";
import Assistant from "./assistant/Assistant";
import Overview from "./Overview";
import Icon from "./Icon";
import RulesAndNLPTab from "./RulesAndNLPTab";
import WorkstationModal from "./WorkstationModal";
import SoftwareCatalog from "./SoftwareCatalog";
import AdminPanel from "./AdminPanel"; // 🆕 Импорт панели администратора
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./App.css";
import "./Design.css";
import { Panel } from "./ui";
import { RegisterSearch } from './DecisionSummary';
import { lazy, Suspense } from "react";
const Builder = lazy(()=>import("./Builder"));
import DepartmentReport from "./DepartmentReport";
import AuditAccess from "./AuditAccess";
import { effectiveCriteria, policyValues, rebasePolicyDraft } from "./groupCriteria";
import { revisionHeader } from "./policyEdits";
import Workstations from "./Workstations";
import Welcome from "./Welcome";
import MLAnalytics from "./MLAnalytics";
import LoginScreen from "./LoginScreen.jsx";
import { download } from "./engine";
import { apiFetch, getToken, setSessionActive } from "./api.js";

const navigation = [
 { id: "assistant", icon: "chat", title: "Ассистент миграции" },
 { id: "dashboard", icon: "overview", title: "Обзор готовности" },
 { id: "workstations", icon: "workstations", title: "Рабочие места" },
 { id: "waves", icon: "waves", title: "Волны перехода" },
 { id: "scenario", icon: "ml", title: "Сценарии" },
 { id: "preparation", icon: "report", title: "План подготовки" },
 { id: "report", icon: "report", title: "Отчёт" },
 { id: "criteria", icon: "criteria", title: "Критерии групп" },
 { id: "nlp-rules", icon: "rules", title: "Правила ПО" },
 { id: "builder", icon: "builder", title: "Модернизация ПК" },
 { id: "ml", icon: "ml", title: "Прогноз рисков" },
 { id: "settings", icon: "criteria", title: "Настройки" },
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
   Главный компонент
   ───────────────────────────────────────────── */
async function readResponse(response, fallback) {
    let data;
    try { data = await response.json(); }
    catch { throw new Error(fallback); }
    if (!response.ok) throw new Error(data?.error?.message || fallback);
    return data;
}

function App() {
    const [token, setToken] = useState("checking");

    useEffect(() => {
        let cancelled = false;

        async function restoreSession() {
            try {
                const response = await apiFetch("/api/v1/auth/me");

                if (cancelled) return;

                if (response.ok) {
                    setSessionActive(true);
                    setToken("authenticated");
                } else {
                    setSessionActive(false);
                    setToken("");
                }
            } catch {
                if (!cancelled) {
                    setSessionActive(false);
                    setToken("");
                }
            }
        }

        restoreSession();

        return () => {
            cancelled = true;
        };
    }, []);

    if (token === "checking") {
        return <div className="loading">Проверяем сессию…</div>;
    }

    if (!token) {
        return (
            <LoginScreen
                onLogin={() => {
                    setSessionActive(true);
                    setToken("authenticated");
                }}
            />
        );
    }

    return (
        <Workspace
            key={token}
            token={token}
            onLogout={async () => {
                try {
                    await apiFetch("/api/v1/auth/logout", {
                        method: "POST",
                    });
                } finally {
                    setSessionActive(false);
                    clearClarificationDrafts();
                    clearPlanDrafts();
                    setToken("");
                }
            }}
        />
    );
}

const fieldLabels = {
    target_os: "Целевая ОС", minRam: "Минимум ОЗУ", minCores: "Минимум ядер", minDisk: "Минимум диска",
    maxGap: "Доля неизвестного ПО", ram: "Вес ОЗУ", cpu: "Вес процессора", disk: "Вес диска",
    blocker_software: "Вес блокера ПО", unknown_software: "Вес неизвестного ПО",
};

function restorePolicyDrafts(user) {
    try {
        const value = JSON.parse(sessionStorage.getItem(`migration-desk:policy-drafts:${user.id}`));
        if (Array.isArray(value)) return new Map(value);
    } catch { /* A fresh session can start with no drafts. */ }
    return new Map();
}

function Workspace({ token, onLogout }) {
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
    const [upgrade,setUpgrade]=useState(null);
    function modernize(options){
        setUpgrade(options);
        setSelected(null);
        setToolsOpen(true);
        setPage("builder");
    }
    const [selected, setSelected] = useState(null);
    const [error, setError] = useState("");
    const [startupError, setStartupError] = useState("");
    const [linkUnavailable, setLinkUnavailable] = useState(false);
    const [reloadWorkspace, setReloadWorkspace] = useState(0);
    const [historyError, setHistoryError] = useState("");
    const [catalogError, setCatalogError] = useState("");
    const [policyLoadError, setPolicyLoadError] = useState("");
    const [auditNotice, setAuditNotice] = useState(null);
    const [creatingGroup, setCreatingGroup] = useState(false);
    const selectingAudit = useRef(null);
    const auditIntent = useRef(0);
    const restoredMode = useRef(false);
    const historyRequest = useRef(0);
    const policyRequest = useRef(0);
    const writeInProgress = useRef(false);
    const [entered, setEntered] = useState(false);
    const [navOpen, setNavOpen] = useState(false);
    const [assistantNavCollapsed, setAssistantNavCollapsed] = useState(false);
    const [dataLoading, setDataLoading] = useState(true);
    const [uploading, setUploading] = useState(false);
    const [toolsOpen,setToolsOpen]=useState(null);
    const [handoff,setHandoff] = useState(null);
    function askAssistant(row) {
        const prompt = row ? `Почему у рабочего места «${row.id}» статус «${row.status}»? Что проверить перед переходом?` :
            ({waves:'Как увеличить первую волну? Какие ограничения стоит устранить в первую очередь?',
              report:'Подготовь краткую сводку по волнам и приоритетным действиям для руководителя.',
              dashboard:'Что сильнее всего задерживает переход и в каких подразделениях?',
              preparation:'Предложи план устранения блокировок по подразделениям.',
              criteria:'Какие требования мешают переходу по подразделениям?',
              ml:'Какие рабочие места требуют дополнительной проверки по данным аудита?'})[page] || '';
        setSelected(null);
        setHandoff({prompt, id:activeAudit?.shared ? null : currentSessionId, shared:activeAudit?.shared});
    }
    const [stationFilter, setStationFilter] = useState({});

    useEffect(() => () => selectingAudit.current?.abort(), []);

    const applyAudit = useCallback(audit => {
        setUpgrade(null);
        setFleet(mapServerWorkstations(audit?.workstations));
        setCurrentSessionId(audit?.id ?? null);
        setActiveAudit(audit ? {id: audit.id, shared: audit.is_shared, target: audit.target_os_name, version: audit.rules_version,
            source: audit.source_audit_id, summary: audit.summary} : null);
        setSelected(null);
    }, []);

    const refreshAuditHistory = useCallback(async signal => {
        const version = ++historyRequest.current;
        setHistoryError("");
        try {
            const response = await apiFetch("/api/v1/audit/history", { signal });
            const history = await readResponse(response, "Не удалось загрузить историю проверок");
            if (version === historyRequest.current && !signal?.aborted && getToken() === token) setAuditSessions(history);
        } catch (failure) {
            if (version === historyRequest.current && !signal?.aborted && getToken() === token) setHistoryError(failure.message);
        }
    }, [token]);

    const loadPolicies = useCallback(async signal => {
        const version = ++policyRequest.current;
        setLoadingPolicies(true);
        setPolicyLoadError("");
        try {
            const response = await apiFetch("/api/v1/criteria/groups", { signal });
            const list = await readResponse(response, "Не удалось загрузить политики групп");
            if (version === policyRequest.current && !signal?.aborted && getToken() === token) setPolicies(list);
        } catch (failure) {
            if (version === policyRequest.current && !signal?.aborted && getToken() === token) setPolicyLoadError(failure.message);
        } finally {
            if (version === policyRequest.current && !signal?.aborted && getToken() === token) setLoadingPolicies(false);
        }
    }, [token]);

    const refreshCatalog = useCallback(async signal => {
        setCatalogError("");
        const fetchList = async path => readResponse(await apiFetch(path, { signal }), "Справочник недоступен");
        const [systems, programs] = await Promise.allSettled([
            fetchList("/api/v1/catalog/os"), fetchList("/api/v1/catalog/compatibility"),
        ]);
        if (signal?.aborted || getToken() !== token) return;
        if (systems.status === "fulfilled") setOsProfiles(systems.value);
        if (programs.status === "fulfilled") setRawCompat(programs.value);
        if (systems.status === "rejected" || programs.status === "rejected") {
            setCatalogError("Не удалось обновить справочники ОС и ПО.");
        }
    }, [token]);

    useEffect(() => {
        const controller = new AbortController();
        const { signal } = controller;
        const live = () => !signal.aborted && getToken() === token;
        const intended = auditIntent.current;
        setStartupError("");
        setLinkUnavailable(false);
        setDataLoading(true);
        const get = path => apiFetch(path, { signal });

        async function restoreAudit() {
            try {
                const user = await readResponse(await get("/api/v1/auth/me"), "Не удалось проверить учётную запись");
                if (!live()) return;
                const saved = workspaceState(user);
                setMe(user);
                const requested = new URLSearchParams(window.location.search).get("audit");
                const linkedAudit = requested && /^\d{1,10}$/.test(requested) && Number(requested) <= 2147483647 ? Number(requested) : null;
                if (linkedAudit) {
                    setPage("report");
                    setEntered(true);
                } else if (saved && !restoredMode.current) {
                    setPage(saved.page);
                    setEntered(true);
                    if (saved.group) setGroup(saved.group);
                }
                if (!restoredMode.current) setPolicyDrafts(restorePolicyDrafts(user));
                restoredMode.current = true;

                let selected;
                if (linkedAudit) {
                    const response = await get(`/api/v1/audit/history/${linkedAudit}`);
                    if (response.status === 404 && live()) {
                        setLinkUnavailable(true);
                        setStartupError("Проверка по ссылке недоступна для вашей учётной записи.");
                        return;
                    }
                    selected = await readResponse(response, "Не удалось открыть проверку по ссылке");
                    if (live()) {
                        const clean = new URL(window.location.href);
                        clean.searchParams.delete("audit");
                        window.history.replaceState(window.history.state, "", clean);
                    }
                } else if (Number.isInteger(saved?.auditId)) {
                    const response = await get(`/api/v1/audit/history/${saved.auditId}`);
                    if (response.status !== 404) selected = await readResponse(response, "Не удалось открыть сохранённую проверку");
                }
                if (selected === undefined) selected = await readResponse(await get("/api/v1/audit/latest"), "Не удалось загрузить сохранённый аудит");
                if (live() && auditIntent.current === intended) applyAudit(selected);
            } catch (failure) {
                if (live()) setStartupError(failure.message);
            } finally {
                if (live() && auditIntent.current === intended) setDataLoading(false);
            }
        }

        void restoreAudit();
        void refreshCatalog(signal);
        void refreshAuditHistory(signal);
        void loadPolicies(signal);
        return () => controller.abort();
    }, [token, reloadWorkspace, applyAudit, refreshAuditHistory, refreshCatalog, loadPolicies]);

    useEffect(() => {
        if (!me || !entered || dataLoading || startupError) return;
        try {
            sessionStorage.setItem(`migration-desk:workspace:${me.id}`, JSON.stringify({page, group, auditId: currentSessionId}));
        } catch { /* Session storage can be unavailable in private contexts. */ }
    }, [me, entered, dataLoading, startupError, page, group, currentSessionId]);

    useEffect(() => {
        if (!me) return;
        try {
            sessionStorage.setItem(`migration-desk:policy-drafts:${me.id}`, JSON.stringify([...policyDrafts]));
        } catch { /* Editing remains available if browser storage is disabled. */ }
    }, [me, policyDrafts]);

    useEffect(() => {
        if (!loadingPolicies && policies.length && !policies.some(policy => policy.group_name === group)) setGroup("Общий");
    }, [loadingPolicies, policies, group]);

    const fallbackTarget = activeAudit?.target || osProfiles[0]?.name || "Astra Linux Special Edition 1.7";
    const savedPolicy = policies.find(p => p.group_name === group);
    const settings = savedPolicy?.settings;
    const draft = policyDrafts.get(group);
    const criteria = effectiveCriteria(draft?.values ?? settings, osProfiles, fallbackTarget);
    const revisedDraft = draft && savedPolicy && draft.revision !== savedPolicy.settings_revision
        ? rebasePolicyDraft(draft, savedPolicy) : null;
    const setCriteria = values => {
        const changes = Object.fromEntries(Object.entries(values).filter(([key, value]) => criteria[key] !== value));
        if (!Object.keys(changes).length) return;
        setPolicyDrafts(previous => {
            const base = policyValues(settings);
            const current = previous.get(group) ?? {base, values: base, revision: savedPolicy.settings_revision};
            return new Map(previous).set(group, {...current, values: {...current.values, ...changes}});
        });
        setPolicyMessage("");
    };
    useEffect(() => setPolicyMessage(""), [group]);

    const canShareAudits = me?.role === "admin" || me?.role === "analyst";
    const canEdit = canShareAudits || Boolean(me?.showcase);
    const groupSelector = (
        <div className="panel group-selector">
            <label>Группа рабочих мест
                <select className="search" value={group} disabled={loadingPolicies} onChange={e => setGroup(e.target.value)} style={{marginLeft: 16}}>
                    {!policies.length && <option value={group}>{loadingPolicies ? "Загружаем группы…" : "Группы недоступны"}</option>}
                    {policies.map(p => <option key={p.group_name}>{p.group_name}</option>)}
                </select>
            </label>
            {policyLoadError && <div className="inline-error" role="alert">
                <p>{policyLoadError}</p><button className="ghost-btn" onClick={() => loadPolicies()}>Повторить загрузку групп</button>
            </div>}
            {canEdit && <div className="new-group">
                <input className="search" aria-label="Новая группа" placeholder="Название новой группы" value={newGroup} onChange={e => setNewGroup(e.target.value)} maxLength={120} />
                <button className="ghost-btn" disabled={creatingGroup || loadingPolicies || !newGroup.trim()} onClick={async () => {
                    const name = newGroup.trim();
                    if (!name) return;
                    if (policies.some(p => p.group_name === name)) { setGroup(name); setNewGroup(""); return; }
                    setCreatingGroup(true);
                    setError("");
                    try {
                        const res = await apiFetch("/api/v1/criteria/groups", {
                            method:"POST", headers:{"Content-Type":"application/json"},
                            body:JSON.stringify({name})
                        });
                        const created = await readResponse(res, "Не удалось создать группу");
                        ++policyRequest.current;
                        setLoadingPolicies(false);
                        setPolicies(previous => previous.some(item => item.group_name === created.group_name)
                            ? previous : [...previous, created].sort((a, b) => a.group_name.localeCompare(b.group_name, "ru")));
                        setGroup(created.group_name);
                        setNewGroup("");
                    } catch (e) { setError(e.message); }
                    finally { setCreatingGroup(false); }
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

    const selectAudit = async id => {
        if (getToken() !== token) return false;
        ++auditIntent.current;
        selectingAudit.current?.abort();
        const controller = new AbortController();
        selectingAudit.current = controller;
        const live = () => !controller.signal.aborted && getToken() === token;
        setDataLoading(true);
        setError("");
        try {
            const response = await apiFetch(`/api/v1/audit/history/${id}`, { signal: controller.signal });
            const audit = await readResponse(response, "Не удалось открыть сохранённую проверку");
            if (!live()) return false;
            applyAudit(audit);
            setAuditNotice(previous => previous?.id === audit.id ? null : previous);
            return true;
        } catch (failure) {
            if (live()) setError(failure.message);
            return false;
        } finally {
            if (live()) setDataLoading(false);
        }
    };

    const openCreatedAudit = async (id, intended) => {
        if (getToken() !== token) return;
        const opened = auditIntent.current === intended && await selectAudit(id);
        if (!opened && getToken() === token) setAuditNotice({ id });
        await refreshAuditHistory();
    };

    const recheckAudit = async (action) => {
        if (!activeAudit || activeAudit.shared || writeInProgress.current) return;
        const intended = auditIntent.current;
        writeInProgress.current = true;
        setRechecking(true);
        setError("");
        try {
            const response = await apiFetch(action==="seed"?"/api/v1/auth/showcase/restore":`/api/v1/audit/history/${activeAudit.id}/${action==="restore"?"restore":"recheck"}`, {
                method: "POST", headers: {"Content-Type":"application/json"}, body: "{}",
            });
            const data = await readResponse(response, "Не удалось повторить проверку");
            await openCreatedAudit(data.id, intended);
        } catch (failure) { setError(failure.message); }
        finally {
            writeInProgress.current = false;
            setRechecking(false);
        }
    };

    const upload = async event => {
        const file = event.target.files[0];
        event.target.value = "";
        return uploadFile(file);
    };

    const saveWorkstation = async (id, updates) => {
        if (!activeAudit || activeAudit.shared || writeInProgress.current) throw new Error("Обновите проверку и повторите попытку.");
        const intended = auditIntent.current;
        writeInProgress.current = true;
        try {
            const response = await apiFetch(`/api/v1/audit/history/${activeAudit.id}/workstations/${encodeURIComponent(id)}`, {
                method:"PATCH", headers:{"Content-Type":"application/json"}, body:JSON.stringify(updates),
            });
            const data = await readResponse(response, "Не удалось сохранить рабочее место");
            await openCreatedAudit(data.id, intended);
            await loadPolicies();
            setSelected(null);
        } finally {
            writeInProgress.current = false;
        }
    };

    const uploadFile = async file => {
        if (!file || writeInProgress.current) return null;
        const intended = auditIntent.current;
        writeInProgress.current = true;
        setUploading(true);
        setError("");
        try {
            const body = new FormData();
            body.append("file", file);
            body.append("target_os", fallbackTarget);
            const response = await apiFetch("/api/v1/audit/upload", { method: "POST", body });
            const data = await readResponse(response, "Не удалось проверить реестр");
            if (getToken() !== token) return null;
            await openCreatedAudit(data.id, intended);
            setScanKey(value => value + 1);
            await loadPolicies();
            return getToken() === token ? data.id : null;
        } catch (failure) {
            setError(failure.message);
            return null;
        } finally {
            writeInProgress.current = false;
            setUploading(false);
        }
    };

    /* ─────────── сохранение весов на сервер ─────────── */
    const saveCriteria = async () => {
        if (!draft || revisedDraft || savingPolicy) return;
        setSavingPolicy(true);
        setError("");
        try {
            const res = await apiFetch("/api/v1/criteria/groups?group=" + encodeURIComponent(group), {
                method:"PUT", headers:{"Content-Type":"application/json", ...revisionHeader(draft.revision)},
                body:JSON.stringify(policyValues(draft.values))
            });
            if (res.status === 412) {
                setPolicyMessage("Политика изменилась, пока вы её редактировали. Ваш черновик сохранён.");
                await loadPolicies();
                return;
            }
            const saved = await readResponse(res, "Проверьте значения критериев группы");
            ++policyRequest.current;
            setLoadingPolicies(false);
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
    const exportReport = (items=rows, wave) =>
        download(
            wave ? "wave-"+wave+".csv" : "otchet-migracii.csv",
            "audit_id;rules_version;target_os;id;user;department;status;wave;blockers\n" +
            items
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


    const assistantView = me && <Assistant onBudget={canEdit&&rows.length&&!activeAudit?.shared ? budget=>modernize({scope:"budget",budget}):null} handoff={handoff} owner={me.id} showcase={me.showcase} onPrivacySettings={()=>{setHandoff(null);setPage("settings");}} onAuditChanged={async id => { await selectAudit(id); await refreshAuditHistory(); await loadPolicies(); }} currentSessionId={activeAudit?.shared ? null : currentSessionId} auditSessions={auditSessions.filter(item => !item.is_shared)} onUpload={uploadFile} uploading={uploading} canEdit={canEdit}/>;
    const isAdmin = me?.role === "admin"; // 🆕 Отдельный флаг для админа

    return (
        <div className={`app ${navOpen ? "nav-open" : ""} ${page === "assistant" && assistantNavCollapsed ? "assistant-nav-collapsed" : ""}`}>
            <a className="skip-link" href="#main-content">К содержимому</a>
            {!entered && (
                <Welcome
                    error={startupError}
                    onRetry={() => setReloadWorkspace(value => value + 1)}
                    onEnter={(mode) => {
                        setPage(mode);
                        setEntered(true);
                        setScanKey((k) => k + 1);
                    }}
                />
            )}

            <aside className="sidebar" id="workspace-navigation" inert={!entered ? true : undefined}>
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
                    {entered&&rows.length>0&&<RegisterSearch key={activeAudit?.id} rows={rows} enabled={!handoff&&!selected}
                      onPick={row=>{setNavOpen(false);setSelected(row);}}/>}
                    {navigation.filter(i => i.id !== "admin" || isAdmin).map((i) => (
                      <div key={i.id} className="nav-entry">
                        {i.id==="builder" && <button className="nav-item nav-start" aria-expanded={(toolsOpen??["builder","ml"].includes(page))}
                          onClick={()=>setToolsOpen(!(toolsOpen??["builder","ml"].includes(page)))}><Icon name="builder" className="nav-icon"/>Инструменты<Icon name="chevron" className="nav-icon"/></button>}
                        {(!["builder","ml"].includes(i.id)||(toolsOpen??["builder","ml"].includes(page)))&&
                        <button
                            aria-current={page === i.id ? "page" : undefined}
                            className={`nav-item ${["waves","criteria","settings"].includes(i.id)?"nav-start":""} ${page === i.id ? "active" : ""}`}
                            onClick={() => { setHandoff(null); if (i.id === "workstations") setStationFilter({}); setPage(i.id); setNavOpen(false); }}
                        >
                            <Icon name={i.icon} className="nav-icon"/>
                            <span>{i.title}</span>
                        </button>}
                      </div>
                    ))}
                </nav>
                <div className="user-card">
                    <div className="avatar">{me?.full_name?.[0] || "?"}</div>
                    <div className="user-info">
                        <div title={me?.full_name}>
                            {me?.showcase ? "Гость" : me?.full_name || "Пользователь"}
                        </div>
                        <span>{me?.showcase ? "Демодоступ" : ({viewer:"Просмотр",analyst:"Аналитик",admin:"Администратор"}[me?.role] || me?.role)}</span>
                    </div>
                    <button
                        className="ghost-btn"
                        style={{ padding: "4px 8px", fontSize: 11 }}
                        onClick={() => {
                            selectingAudit.current?.abort();
                            try {
                                if (me) {
                                    sessionStorage.removeItem(`migration-desk:workspace:${me.id}`);
                                    sessionStorage.removeItem(`migration-desk:policy-drafts:${me.id}`);
                                }
                            }
                            catch { /* Signing out still works without session storage. */ }
                            onLogout();
                        }}
                    >
                        Выйти
                    </button>
                </div>
            </aside>

            <main className={`main ${page === "assistant" ? "assistant-main" : ""}`} inert={!entered ? true : undefined} id="main-content" tabIndex={-1}>
                <header className="topbar"><button type="button" className="mobile-menu icon-button" aria-label={navOpen ? "Закрыть навигацию" : "Открыть навигацию"} aria-controls="workspace-navigation" aria-expanded={navOpen} onClick={() => setNavOpen(!navOpen)}><Icon name={navOpen ? "close" : "menu"}/></button>
                    {page === "assistant" && <button type="button" className="assistant-nav-toggle icon-button"
                        aria-controls="workspace-navigation" aria-expanded={!assistantNavCollapsed}
                        aria-label={assistantNavCollapsed ? "Показать боковое меню" : "Свернуть боковое меню"}
                        title={assistantNavCollapsed ? "Показать боковое меню" : "Свернуть боковое меню"}
                        onClick={() => setAssistantNavCollapsed(value => !value)}>
                        <Icon name="menu"/>
                    </button>}
                    <h1 key={page}>
                        {navigation.find((i) => i.id === page)?.title || "Панель"}
                    </h1>
                    <div className="topbar-actions">{page === "assistant" ? <button className="ghost-btn" onClick={() => setPage("dashboard")}>Самостоятельный анализ<Icon name="arrow"/></button> : <button className="ghost-btn ask-context" aria-label="Спросить ассистента" title="Спросить ассистента" onClick={() => askAssistant()}><span>Спросить ассистента</span><Icon name="chat"/></button>}</div>
                </header>

                <div className="page" key={page}>
                    {startupError && <div className="inline-error" role="alert">
                        <p>{startupError}</p>
                        <button className="ghost-btn" onClick={() => {
                            if (linkUnavailable) {
                                const clean = new URL(window.location.href);
                                clean.searchParams.delete("audit");
                                window.history.replaceState(window.history.state, "", clean);
                                setPage("dashboard");
                            }
                            setReloadWorkspace(value => value + 1);
                        }}>{linkUnavailable ? "Открыть мои проверки" : "Повторить загрузку"}</button>
                    </div>}
                    {historyError && (page === "dashboard" || page === "assistant") && <div className="inline-error" role="alert">
                        <p>{historyError}</p><button className="ghost-btn" onClick={() => refreshAuditHistory()}>Обновить историю</button>
                    </div>}
                    {catalogError && <div className="inline-error" role="alert">
                        <p>{catalogError}</p><button className="ghost-btn" onClick={() => refreshCatalog()}>Обновить справочники</button>
                    </div>}
                    {auditNotice && <div className="inline-error" role="status">
                        <p>Проверка №{auditNotice.id} сохранена.</p>
                        <button className="ghost-btn" onClick={() => selectAudit(auditNotice.id)}>Открыть проверку</button>
                    </div>}
                    {error && <div className="error" role="alert">{error}</div>}
                    {page === "assistant" && me && assistantView}
                    {page === "dashboard" && <Overview showcase={me?.showcase} onPlan={()=>setPage('preparation')} onUpgrade={()=>modernize({scope:'budget'})}
                      onAsk={prompt=>setHandoff({prompt,id:activeAudit.id})} rows={rows} blockers={blockers} audit={activeAudit} history={auditSessions} rechecking={rechecking} onRecheck={recheckAudit} onSelectAudit={selectAudit} loading={dataLoading} scanKey={scanKey} onPick={setSelected} canEdit={canEdit} onUpload={upload} onCriteria={() => setPage("criteria")} onReport={() => setPage("report")} onDepartment={(department,status) => { setStationFilter({department,status}); setPage("workstations"); }} onReason={reason => { setStationFilter({reason}); setPage("workstations"); }}/>}

                    {page === "workstations" && (
                        <Workstations
                            key={JSON.stringify(stationFilter)}
                            initialStatus={stationFilter.status} initialDepartment={stationFilter.department}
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
                                    disabled={savingPolicy || dataLoading || loadingPolicies || !osProfiles.length || !draft || Boolean(revisedDraft)}>
                                    {savingPolicy ? "Сохраняем…" : "Сохранить политику группы"}
                                </button>}
                            >
                                {revisedDraft && <div className="inline-error" role="alert">
                                    <p>Сохранённая политика изменилась. Перенесите в неё свои правки или откройте текущую версию.</p>
                                    {revisedDraft.conflicts.length > 0 && <p>С обеих сторон изменились: {revisedDraft.conflicts.map(field => fieldLabels[field]).join(", ")}.</p>}
                                    <div className="rules-file-actions">
                                        <button className="ghost-btn" onClick={() => setPolicyDrafts(previous => new Map(previous).set(group, revisedDraft))}>Перенести мои правки</button>
                                        <button className="ghost-btn" onClick={() => setPolicyDrafts(previous => {
                                            const next = new Map(previous);
                                            next.delete(group);
                                            return next;
                                        })}>Открыть сохранённую версию</button>
                                    </div>
                                </div>}
                                {loadingPolicies || dataLoading ? <p role="status">Загружаем политику группы…</p> : <Criteria
                                    c={criteria}
                                    set={setCriteria}
                                    osProfiles={osProfiles}
                                    fallbackTarget={fallbackTarget}
                                    canEdit={canEdit && Boolean(settings) && osProfiles.length > 0 && !revisedDraft && !savingPolicy}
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

                    {page === "waves" && <Waves key={currentSessionId} waves={waves} onPick={setSelected} exportReport={exportReport} onPlan={()=>setPage("preparation")}/>}
                    {["scenario","preparation"].includes(page) && (!activeAudit ?
                      <p>Выберите проверку в обзоре или загрузите реестр в рабочих местах.</p> :
                      page==="preparation" ? <Preparation onRecheck={canEdit&&!activeAudit.shared?recheckAudit:null} rechecking={rechecking} key={activeAudit.id} owner={me.id} audit={activeAudit} rows={rows}/> :
                      activeAudit.shared || !canEdit ? <p>Сценарии доступны для собственного реестра с правом изменения.</p> :
                      <Scenarios onUpgrade={modernize} key={activeAudit.id} audit={activeAudit} rows={rows} onPick={setSelected} onSaved={async id=>{
                        await refreshAuditHistory(); if(await selectAudit(id))setPage("dashboard");
                      }}/>)}
                    {page === "report" && (
                        <>
                            <Panel
                                title="Итоги и рекомендации"
                                className="report-summary"
                                hint={activeAudit ? `Сохранённая проверка №${activeAudit.id} · ОС по умолчанию: ${activeAudit.target}` : "Загрузите реестр, чтобы сформировать отчёт"}
                                action={
                                    <div className="tools">
                                        <button className="ghost-btn" disabled={!activeAudit} onClick={()=>exportReport()}>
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
                                        ...(n("Нет оценки") ? [["Нет оценки", n("Нет оценки"), ""]] : []),
                                    ].map(([l, v, t], i) => (
                                        <div className={`stat-card ${t}`} key={l} style={{ "--i": i }}>
                                            <span>{l}</span>
                                            <strong>{v}</strong>
                                        </div>
                                    ))}
                                </div>
                            </Panel>
                            <DepartmentReport rows={rows} audit={activeAudit} />
                            {activeAudit?.shared && <p className="muted">К этой проверке открыт доступ для просмотра.</p>}
                            {activeAudit && !activeAudit.shared && canShareAudits && <AuditAccess key={activeAudit.id} auditId={activeAudit.id} />}
                            <Panel title="Что сделать">
                                <WaveActions waves={waves}/>
                                {activeAudit && <button className="ghost-btn" onClick={()=>setPage("preparation")}>Открыть план подготовки</button>}
                            </Panel>
                        </>
                    )}

                    {page === "builder" && (!activeAudit || !rows.length ? <p>Выберите проверку в обзоре или загрузите реестр рабочих мест.</p> :
                      activeAudit.shared || !canEdit ? <p>Модернизация доступна владельцу реестра с правом изменения.</p> :
                      <Suspense fallback={<p role="status">Загружаем модернизацию…</p>}><Builder key={activeAudit.id} rows={rows} audit={activeAudit} initial={upgrade}
                        onAsk={prompt=>setHandoff({prompt,id:activeAudit.id})}
                        onCompare={()=>setPage("scenario")}
                        onSaved={async id=>{await refreshAuditHistory();if(await selectAudit(id))setPage("dashboard");}}/></Suspense>)}
                    {page === "ml" && <MLAnalytics fleet={fleet} sessionId={currentSessionId} onPick={setSelected} />}

                    {page === "nlp-rules" && (
                        <div>{groupSelector}<RulesAndNLPTab key={group}
                            group={group}
                            canEdit={canEdit}
                            onRulesChanged={(rules) => setPolicies(prev => prev.map(p => p.group_name === group ? {...p, rules} : p))}
                        /></div>
                    )}

                    {/* 🆕 Вкладка управления пользователями (только для админа) */}
                    {page === "settings" && me && <PrivacySettings key={me.id} />}
                    {page === "admin" && isAdmin && <AdminPanel currentUserId={me.id} />}
                </div>
            </main>

            {handoff && page!=="assistant" && <AssistantDrawer close={()=>setHandoff(null)}>{assistantView}</AssistantDrawer>}
            {selected && (
                <WorkstationModal onUpgrade={canEdit&&activeAudit&&!activeAudit.shared&&selected.fromBackend?()=>modernize({station:selected.id}):null} audit={activeAudit} onAsk={activeAudit?.shared ? null : askAssistant} key={selected?.id} selected={selected} onClose={() => setSelected(null)}
                    onSave={canEdit && activeAudit && !activeAudit.shared && selected?.fromBackend ? saveWorkstation : undefined} />
            )}
        </div>
    );
}

function AssistantDrawer({children,close}){
    const ref=useRef(null);
    useEffect(()=>{
        const dialog=ref.current;
        dialog.showModal();
        return ()=>dialog.close();
    },[]);
    return <dialog ref={ref} className="assistant-drawer assistant-main" aria-label="Ассистент миграции" onCancel={close}>
        <header><h2>Ассистент миграции</h2><button className="icon-button" aria-label="Вернуться к странице" onClick={close}><Icon name="close"/></button></header>
        {children}
    </dialog>;
}

export default App;
