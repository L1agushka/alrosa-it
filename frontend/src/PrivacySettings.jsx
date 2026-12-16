import {useEffect, useState} from "react";
import {apiFetch} from "./api.js";
import {Panel} from "./ui";

export default function PrivacySettings() {
  const [enabled, setEnabled] = useState(null);
  const [registry, setRegistry] = useState({available: false, access: false, external: false});
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch("/api/v1/assistant/status", {signal: controller.signal});
        if (!response.ok) throw new Error();
        const status = await response.json();
        if (controller.signal.aborted) return;
        setEnabled(status.privacy_mode);
        setRegistry({available: status.registry_model_available, access: status.registry_model_access,
          external: status.registry_model_external});
      } catch {
        if (!controller.signal.aborted) setError("Не удалось загрузить настройку.");
      }
    }

    void load();
    return () => controller.abort();
  }, [reload]);

  async function save(path, next) {
    setPending(true);
    setError("");
    try {
      const response = await apiFetch(`/api/v1/assistant/${path}`, {
        method: "PUT",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({enabled: next}),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => null);
        const message = data?.error?.message || (typeof data?.detail === "string" ? data.detail : "");
        throw new Error(message || "Не удалось сохранить настройку.");
      }
      const {enabled: saved} = await response.json();
      if (path === "privacy") {
        setEnabled(saved);
        if (saved) setRegistry(previous => ({...previous, access: false}));
      } else {
        setRegistry(previous => ({...previous, access: saved}));
      }
    } catch (failure) {
      setError(failure instanceof Error && failure.message !== "Failed to fetch"
        ? failure.message : "Нет связи с сервером. Проверьте текущее состояние.");
      setReload(value => value + 1);
    } finally {
      setPending(false);
    }
  }

  return <Panel className="privacy-settings" title="Данные и модели" hint="Настройка действует для вашей учётной записи во всех браузерах.">
    <label className="privacy-toggle">
      <input type="checkbox" role="switch" checked={enabled === true}
             disabled={enabled === null || pending} onChange={event => void save("privacy", event.target.checked)} />
      <strong>Режим конфиденциальности</strong>
    </label>
    <p className="context-note">При включении сервер блокирует внешнюю и локальную LLM для вашей учётной записи.
      Ручной анализ, поиск по справочнику и офлайн-ассистент доступны.</p>
    <label className="privacy-toggle">
      <input type="checkbox" role="switch" checked={registry.access === true}
             disabled={enabled !== false || pending || (!registry.available && !registry.access)}
             aria-describedby="registry-model-note" onChange={event => void save("registry-access", event.target.checked)} />
      <strong>Разрешить модели анализировать реестр</strong>
    </label>
    <p id="registry-model-note" className="context-note">
      {registry.external ? "В диалоге внешняя модель получит сообщения, данные подключённой проверки и релевантные фрагменты материалов. Используйте учебные или разрешённые к передаче данные. "
        : registry.available ? "Модель внутри контура сможет читать данные подключённой проверки и фрагменты материалов. "
          : "Генеративная модель сейчас недоступна. Правила, отчёты и поиск по материалам продолжают работать. "}
      ФИО из строк не передаются отдельным полем. Любые правки применяются после подтверждения.
      {enabled === true ? " Чтобы открыть доступ, отключите режим конфиденциальности." : !registry.available ? " Модель для анализа реестра недоступна на этом стенде." : ""}
    </p>
    <p role="status" className="context-note">{pending ? "Применяем настройку. Если ответ модели уже формируется, ждём его завершения."
      : enabled === null ? "Загружаем настройку…" : enabled ? "Режим конфиденциальности включён."
        : registry.access ? "Модели разрешено анализировать реестр." : "Доступ модели к реестру закрыт."}</p>
    {error && <p role="alert" className="error">{error}{" "}
      <button className="ghost-btn" type="button" onClick={() => { setError(""); setReload(value => value + 1); }}>Проверить состояние</button>
    </p>}
  </Panel>;
}
