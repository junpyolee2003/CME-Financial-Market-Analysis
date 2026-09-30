"use client";
import { useEffect, useRef, useState } from "react";
import { Bell, Check, Plus, Trash2, X } from "lucide-react";
import { ASSETS, CATEGORIES, type AlertRule, type Preferences } from "@/core/types";
export function SettingsPanel({
  value,
  onClose,
  onSave,
  demo,
}: {
  value: Preferences;
  onClose: () => void;
  onSave: (v: Preferences) => void;
  demo: boolean;
}) {
  const [draft, setDraft] = useState<Preferences>(structuredClone(value)),
    [keyword, setKeyword] = useState("");
  const [error, setError] = useState(""),
    [saving, setSaving] = useState(false);
  const heading = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  function updateRule(id: string, patch: Partial<AlertRule>) {
    setDraft((d) => ({ ...d, rules: d.rules.map((r) => (r.id === id ? { ...r, ...patch } : r)) }));
  }
  function addRule() {
    setDraft((d) => ({
      ...d,
      rules: [
        ...d.rules,
        {
          id: crypto.randomUUID(),
          name: "New rule",
          asset: "GOLD",
          minimumScore: 80,
          categories: [],
          keywords: [],
          channels: ["browser"],
          enabled: true,
        },
      ],
    }));
  }
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <section
        className="detail-drawer settings-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-header">
          <span className="micro-label" id="settings-title">
            ALERTS & WATCHLIST
          </span>
          <button ref={heading} className="icon-button" aria-label="Close settings" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <div className="detail-content">
          <h2>Make the signal yours.</h2>
          <p className="muted">자산·중요도·카테고리·키워드로 알림을 설정하세요.</p>
          <section>
            <h3>GLOBAL BROWSER ALERT THRESHOLD</h3>
            <div className="threshold-input">
              <input
                aria-label="Global alert threshold"
                type="range"
                min="0"
                max="100"
                value={draft.threshold}
                onChange={(e) => setDraft({ ...draft, threshold: +e.target.value })}
              />
              <input
                aria-label="Numeric alert threshold"
                type="number"
                min="0"
                max="100"
                value={draft.threshold}
                onChange={(e) => setDraft({ ...draft, threshold: +e.target.value })}
              />
            </div>
            <p className="tiny muted">
              90–100 Critical · 80–89 High priority · 65–79 Important. 임계값은 전체 브라우저 알림에 적용되며,
              아래 개별 규칙은 추가로 평가합니다.
            </p>
          </section>
          <section>
            <h3>KEYWORD WATCHLIST</h3>
            <div className="keyword-cloud editable">
              {draft.keywords.map((k) => (
                <button
                  key={k}
                  aria-label={`Remove ${k}`}
                  onClick={() => setDraft((d) => ({ ...d, keywords: d.keywords.filter((x) => x !== k) }))}
                >
                  {k}
                  <X size={11} />
                </button>
              ))}
            </div>
            <form
              className="keyword-form"
              onSubmit={(e) => {
                e.preventDefault();
                const k = keyword.trim();
                if (k && !draft.keywords.some((w) => w.toLowerCase() === k.toLowerCase()))
                  setDraft((d) => ({ ...d, keywords: [...d.keywords, k] }));
                setKeyword("");
              }}
            >
              <input
                aria-label="New watchlist keyword"
                placeholder="Add a keyword…"
                value={keyword}
                maxLength={80}
                onChange={(e) => setKeyword(e.target.value)}
              />
              <button className="button subtle" type="submit">
                <Plus size={15} />
                ADD
              </button>
            </form>
          </section>
          <section>
            <div className="rule-heading">
              <h3>CUSTOM ALERT RULES</h3>
              <button className="text-button" onClick={addRule}>
                <Plus size={13} />
                ADD RULE
              </button>
            </div>
            {!draft.rules.length && (
              <p className="muted tiny">예: GOLD / 80+ / FED, INFLATION 또는 NATGAS / 70+ / Freeport, LNG</p>
            )}
            {draft.rules.map((rule) => (
              <div className="rule-card" key={rule.id}>
                <div className="rule-name">
                  <input
                    aria-label="Rule name"
                    value={rule.name}
                    maxLength={80}
                    onChange={(e) => updateRule(rule.id, { name: e.target.value })}
                  />
                  <button
                    className="icon-button"
                    aria-label={`Delete ${rule.name}`}
                    onClick={() =>
                      setDraft((d) => ({ ...d, rules: d.rules.filter((r) => r.id !== rule.id) }))
                    }
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
                <div className="rule-fields">
                  <label>
                    Asset
                    <select
                      value={rule.asset ?? "ALL"}
                      onChange={(e) =>
                        updateRule(rule.id, {
                          asset: e.target.value === "ALL" ? null : (e.target.value as AlertRule["asset"]),
                        })
                      }
                    >
                      <option value="ALL">ALL</option>
                      {ASSETS.map((a) => (
                        <option key={a}>{a}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Minimum score
                    <input
                      type="number"
                      min="0"
                      max="100"
                      value={rule.minimumScore}
                      onChange={(e) => updateRule(rule.id, { minimumScore: +e.target.value })}
                    />
                  </label>
                </div>
                <label>
                  Categories <span className="muted">(any selected)</span>
                  <div className="category-options">
                    {CATEGORIES.map((c) => (
                      <button
                        key={c}
                        className={rule.categories.includes(c) ? "active" : ""}
                        onClick={() =>
                          updateRule(rule.id, {
                            categories: rule.categories.includes(c)
                              ? rule.categories.filter((x) => x !== c)
                              : [...rule.categories, c],
                          })
                        }
                      >
                        {c}
                      </button>
                    ))}
                  </div>
                </label>
                <label>
                  Keywords <span className="muted">(comma separated, any match)</span>
                  <input
                    value={rule.keywords.join(",")}
                    placeholder="Freeport,LNG,EIA Storage,Weather"
                    onChange={(e) => updateRule(rule.id, { keywords: e.target.value.split(",") })}
                  />
                </label>
                <div className="rule-channels">
                  {(["browser", "telegram"] as const).map((channel) => (
                    <label key={channel}>
                      <input
                        type="checkbox"
                        checked={rule.channels.includes(channel)}
                        onChange={(e) =>
                          updateRule(rule.id, {
                            channels: e.target.checked
                              ? [...rule.channels, channel]
                              : rule.channels.filter((c) => c !== channel),
                          })
                        }
                      />
                      {channel === "browser" ? "Browser" : "Telegram Bot"}
                    </label>
                  ))}
                  <label>
                    <input
                      type="checkbox"
                      checked={rule.enabled}
                      onChange={(e) => updateRule(rule.id, { enabled: e.target.checked })}
                    />
                    Enabled
                  </label>
                </div>
              </div>
            ))}
          </section>
          <div className="source-note">
            <Bell size={16} />
            <span>
              {demo
                ? "데모 설정은 서버 메모리에 저장되며 재시작하면 초기화됩니다. Telegram 발송은 live 모드에서만 실행합니다."
                : "설정은 이 개인 터미널에 공통 적용됩니다. Telegram 규칙은 서버의 Bot token과 Chat ID 설정이 필요합니다."}{" "}
              브라우저 알림은 페이지가 열려 있는 동안 동작합니다.
            </span>
          </div>
          {error && (
            <p className="down" role="alert">
              {error}
            </p>
          )}
          <button
            className="button primary save-button"
            disabled={saving}
            onClick={() => {
              const cleaned = {
                ...draft,
                rules: draft.rules.map((r) => ({
                  ...r,
                  keywords: r.keywords.map((k) => k.trim()).filter(Boolean),
                })),
              };
              setDraft(cleaned);
              void (async () => {
                setSaving(true);
                setError("");
                try {
                  const response = await fetch("/api/settings", {
                    method: "PUT",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(cleaned),
                  });
                  if (!response.ok) throw new Error((await response.json()).error);
                  onSave(await response.json());
                  onClose();
                } catch (e) {
                  setError(e instanceof Error ? e.message : "Save failed");
                } finally {
                  setSaving(false);
                }
              })();
            }}
          >
            <Check size={15} />
            {saving ? "SAVING…" : "SAVE PREFERENCES"}
          </button>
        </div>
      </section>
    </div>
  );
}
