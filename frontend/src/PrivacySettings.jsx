import {useEffect, useState} from "react";
import {apiFetch} from "./api.js";
import {Panel} from "./ui";

export default function PrivacySettings() {
  const [enabled, setEnabled] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch("/api/v1/assistant/status", {signal: controller.signal});
        if (!response.ok) throw new Error();
        const {privacy_mode} = await response.json();
        if (!controller.signal.aborted) setEnabled(privacy_mode);
      } catch {
        if (!controller.signal.aborted) setError("Не удалось загрузить настройку.");
      }
    }

    void load();
    return () => controller.abort();
  }, [reload]);

  async function save(next) {
    setPending(true);
    setError("");
    try {
      const response = await apiFetch("/api/v1/assistant/privacy", {
        method: "PUT",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({enabled: next}),
      });
      if (!response.ok) throw new Error();
      setEnabled((await response.json()).enabled);
    } catch {
      setError("Не удалось подтвердить изменение. Проверьте текущее состояние.");
      setReload(value => value + 1);
    } finally {
      setPending(false);
    }
  }

  return <Panel title="Данные и модели" hint="Настройка действует для вашей учётной записи во всех браузерах.">
    <label className="privacy-toggle">
      <input type="checkbox" role="switch" checked={enabled === true}
             disabled={enabled === null || pending} onChange={event => void save(event.target.checked)} />
      <strong>Режим конфиденциальности</strong>
    </label>
    <p className="context-note">При включении сервер блокирует внешнюю и локальную LLM для вашей учётной записи.
      Ручной анализ, поиск по справочнику и офлайн-ассистент доступны.</p>
    <p role="status" className="context-note">{pending ? "Применяем настройку. Если ответ модели уже формируется, ждём его завершения."
      : enabled === null ? "Загружаем настройку…" : enabled ? "Модели отключены." : "Модели доступны в пределах настроек стенда."}</p>
    {error && <p role="alert" className="error">{error}{" "}
      <button className="ghost-btn" type="button" onClick={() => { setError(""); setReload(value => value + 1); }}>Проверить состояние</button>
    </p>}
  </Panel>;
}
