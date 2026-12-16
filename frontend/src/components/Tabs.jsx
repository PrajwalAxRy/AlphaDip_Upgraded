import { useState } from "react";

/**
 * Minimal tab navigation. Accepts an array of {key, label, render} objects and
 * renders the selected tab's content under the tab-strip. No library dependency.
 */
export default function Tabs({ tabs, defaultKey }) {
  const [active, setActive] = useState(defaultKey || (tabs[0] && tabs[0].key));
  const current = tabs.find((t) => t.key === active) || tabs[0];

  return (
    <>
      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={t.key === active}
            className={`tab-button${t.key === active ? " tab-active" : ""}`}
            onClick={() => setActive(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel">{current ? current.render() : null}</div>
    </>
  );
}
