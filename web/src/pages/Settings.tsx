import { useEffect, useId, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { getAutoExplain, providerMessage, setAutoExplain, UNCONFIGURED_LLM } from "../model/llm";
import { go } from "../router";
import { ConfirmButton, NavBar, PageTitle, Section, Switch, useToast } from "../ui";
import { zh } from "../zh";

export function Settings() {
  const toast = useToast();
  const [settings, setSettings] = useState<S["LlmSettings"]>(UNCONFIGURED_LLM);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [clearKey, setClearKey] = useState(false);
  const [remember, setRemember] = useState(false);
  const [dirty, setDirty] = useState(false);

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string; provider?: string | null } | null>(null);
  const [autoExplain, setAutoExplainState] = useState(() => getAutoExplain());

  const rememberNoteId = useId();
  const autoExplainNoteId = useId();
  const apiKeyHintId = useId();

  function applyView(view: S["LlmSettings"]) {
    setSettings(view);
    setBaseUrl(view.base_url);
    setModel(view.model);
    setApiKey("");
    setClearKey(false);
    setRemember(view.remembered);
    setDirty(false);
  }

  useEffect(() => {
    let live = true;
    api.llmSettings().then(
      (view) => {
        if (!live) return;
        applyView(view);
        setLoaded(true);
      },
      (e: unknown) => {
        if (!live) return;
        setLoadError(failureText(e));
        setLoaded(true);
      },
    );
    return () => {
      live = false;
    };
  }, []);

  async function save() {
    setSaving(true);
    setSaveError(null);
    setTestResult(null);
    const keyPayload = clearKey ? "" : apiKey !== "" ? apiKey : settings.key_set ? null : "";
    setApiKey("");
    try {
      const updated = await api.saveLlmSettings({
        base_url: baseUrl,
        model,
        api_key: keyPayload,
        remember,
      });
      applyView(updated);
      toast(zh.settingsSaved);
    } catch (e) {
      setSaveError(failureText(e));
    } finally {
      setSaving(false);
    }
  }

  async function testConnection() {
    setTesting(true);
    setTestResult(null);
    try {
      await api.testLlm();
      setTestResult({ ok: true, message: zh.settingsTestOk });
    } catch (e) {
      const said = e instanceof ApiFailure ? providerMessage(e.error.issues) : null;
      setTestResult({ ok: false, message: failureText(e), provider: said });
    } finally {
      setTesting(false);
    }
  }

  async function forget() {
    setSaveError(null);
    setTestResult(null);
    try {
      await api.forgetLlmSettings();
      applyView(UNCONFIGURED_LLM);
      toast(zh.settingsForgotten);
    } catch (e) {
      setSaveError(failureText(e));
    }
  }

  const envManaged = settings.source === "env";
  const canForget =
    !envManaged && (settings.configured || settings.remembered || settings.source === "memory" || settings.problem !== null);

  return (
    <>
      <NavBar back={{ label: zh.home, onClick: () => go({ page: "home" }) }} />
      <main className="page fade-in">
        <PageTitle>{zh.settingsTitle}</PageTitle>
        <p className="lead">{zh.settingsIntro1}</p>
        <p className="lead">{zh.settingsIntro2}</p>
        <p className="lead">{zh.settingsIntro3}</p>

        {loadError && <div className="banner banner-red">{loadError}</div>}
        {loaded && settings.problem && (
          <div className="banner banner-orange" role="alert">
            {settings.problem}
          </div>
        )}
        {loaded && envManaged && (
          <div className="banner banner-neutral" role="status">
            {zh.settingsEnvNotice}
          </div>
        )}

        {loaded && (
          <>
            <Section title={zh.settingsSectionConn}>
              {envManaged ? (
                <div className="group">
                  <div className="row">
                    <span className="row-grow">{zh.settingsBaseUrl}</span>
                    <span className="row-secondary">{settings.base_url || "—"}</span>
                  </div>
                  <div className="row">
                    <span className="row-grow">{zh.settingsModel}</span>
                    <span className="row-secondary">{settings.model || "—"}</span>
                  </div>
                  <div className="row">
                    <span className="row-grow">{zh.settingsKeySet}</span>
                    <span className="row-secondary">
                      {settings.key_set ? zh.settingsKeyPresent : zh.settingsKeyAbsent}
                    </span>
                  </div>
                  <div className="row">
                    <span className="row-grow">{zh.settingsSourceLabel(settings.source)}</span>
                  </div>
                </div>
              ) : (
                <form
                  className="group"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!saving) void save();
                  }}
                >
                  <div className="row-block">
                    <label className="caption" htmlFor="llm-base-url">
                      {zh.settingsBaseUrl}
                    </label>
                    <input
                      id="llm-base-url"
                      type="url"
                      className="field field-boxed row-gap"
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={zh.settingsBaseUrlPlaceholder}
                      value={baseUrl}
                      onChange={(e) => {
                        setBaseUrl(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </div>

                  <div className="row-block">
                    <label className="caption" htmlFor="llm-model">
                      {zh.settingsModel}
                    </label>
                    <input
                      id="llm-model"
                      type="text"
                      className="field field-boxed row-gap"
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={zh.settingsModelPlaceholder}
                      value={model}
                      onChange={(e) => {
                        setModel(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </div>

                  <div className="row-block">
                    <label className="caption" htmlFor="llm-api-key">
                      {zh.settingsApiKey}
                    </label>
                    <input
                      id="llm-api-key"
                      type="password"
                      className="field field-boxed row-gap"
                      autoComplete="new-password"
                      aria-describedby={apiKeyHintId}
                      placeholder={
                        settings.key_set && !clearKey ? zh.settingsApiKeyKeepPlaceholder : zh.settingsApiKeyPlaceholder
                      }
                      value={apiKey}
                      disabled={clearKey}
                      onChange={(e) => {
                        setApiKey(e.target.value);
                        setDirty(true);
                      }}
                    />
                    <div id={apiKeyHintId} className="row-secondary row-gap">
                      {zh.settingsApiKeyHint}
                    </div>
                    {settings.key_set && (
                      <label className="row-gap" style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                        <input
                          type="checkbox"
                          checked={clearKey}
                          onChange={(e) => {
                            setClearKey(e.target.checked);
                            if (e.target.checked) setApiKey("");
                            setDirty(true);
                          }}
                        />
                        <span className="row-secondary">{zh.settingsClearKey}</span>
                      </label>
                    )}
                  </div>

                  <label className="row carry-over">
                    <span className="row-grow">
                      <span className="row-title">{zh.settingsRemember}</span>
                      <span className="carry-over-note" id={rememberNoteId}>
                        <span className="row-secondary">{zh.settingsRememberNote}</span>
                      </span>
                    </span>
                    <Switch
                      label={zh.settingsRemember}
                      describedBy={rememberNoteId}
                      checked={remember}
                      onChange={(on) => {
                        setRemember(on);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <button type="submit" hidden />
                </form>
              )}

              {saveError && (
                <div className="banner banner-red" role="alert">
                  {saveError}
                </div>
              )}

              <div className="btn-row section-actions section-actions-after">
                {!envManaged && (
                  <button type="button" className="btn" disabled={saving} onClick={() => void save()}>
                    {saving && <span className="spinner spinner-small" aria-hidden />}
                    {saving ? zh.settingsSaving : zh.settingsSave}
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-tinted"
                  disabled={!settings.configured || dirty || testing}
                  onClick={() => void testConnection()}
                >
                  {testing && <span className="spinner spinner-small" aria-hidden />}
                  {testing ? zh.settingsTesting : zh.settingsTest}
                </button>
                {canForget && (
                  <ConfirmButton label={zh.settingsForget} confirmLabel={zh.settingsForgetConfirm} onConfirm={forget} />
                )}
              </div>
              {dirty && settings.configured && !envManaged && (
                <div className="llm-inline-note">{zh.settingsSaveBeforeTest}</div>
              )}

              {testResult && (
                <div className={`banner ${testResult.ok ? "banner-neutral" : "banner-red"}`} role="status">
                  <div>
                    <div>{testResult.message}</div>
                    {testResult.provider && (
                      <details className="inline-details">
                        <summary>{zh.providerSaidTitle}</summary>
                        <pre className="provider-said">{testResult.provider}</pre>
                      </details>
                    )}
                  </div>
                </div>
              )}
            </Section>

            <Section title={zh.settingsSectionPrefs}>
              <div className="group">
                <label className="row carry-over">
                  <span className="row-grow">
                    <span className="row-title">{zh.settingsAutoExplain}</span>
                    <span className="carry-over-note" id={autoExplainNoteId}>
                      <span className="row-secondary">{zh.settingsAutoExplainNote}</span>
                    </span>
                  </span>
                  <Switch
                    label={zh.settingsAutoExplain}
                    describedBy={autoExplainNoteId}
                    checked={autoExplain}
                    onChange={(on) => {
                      setAutoExplainState(on);
                      setAutoExplain(on);
                    }}
                  />
                </label>
              </div>
            </Section>
          </>
        )}
      </main>
    </>
  );
}
