import Icon from './Icon';

export default function Welcome({ onEnter, error, onRetry }) {
  return <section className="welcome mode-choice" aria-labelledby="choice-title">
    <div className="choice-brand"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 3 28 12 16 29 4 12Z M4 12h24 M11 12l5 17 5-17"/></svg>Migration Desk<span>Рабочее пространство миграции</span></div>
    <div className="choice-content"><h1 id="choice-title">Как будем готовить переход?</h1><p>Выберите удобный способ. Реестр и результаты будут доступны в обоих режимах.</p>
      {error && <div className="inline-error" role="alert"><p>{error}</p><button className="ghost-btn" onClick={onRetry}>Повторить загрузку</button></div>}
      <div className="mode-options">
        <button className="mode-option" onClick={() => onEnter('assistant')}><Icon name="chat"/><h2>С ассистентом</h2><p>Опишите задачу. Ассистент уточнит условия и поможет собрать план со схемой перехода.</p><span>Начать диалог<Icon name="arrow"/></span></button>
        <button className="mode-option" onClick={() => onEnter('dashboard')}><Icon name="overview"/><h2>Самостоятельный анализ</h2><p>Откройте реестр, настройте правила подразделений и разберите результаты проверки.</p><span>Открыть анализ<Icon name="arrow"/></span></button>
      </div><p className="choice-note">Способ работы можно изменить в любой момент. Правки реестра применяются после подтверждения. Исходный снимок сохраняется.</p>
    </div>
    <footer>Учебный проект · АВТ-551<span>Виктория Чуносова · Артур Бучинский · Алексей Старовойтов</span></footer>
  </section>;
}
