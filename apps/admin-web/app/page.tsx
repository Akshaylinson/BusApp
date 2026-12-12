"use client";
import { useEffect, useState } from "react";
import { api, Header, State, useLanguage } from "@transit/web-ui/client";
import { Network, Platform, School } from "./management";
import Schedule from "./schedule";
type User = { name: string; sector: string };
type Vehicle = {
  trip_id: string | null;
  id: string;
  label: string;
  status: string;
  route: string | null;
  public_ref: string | null;
  recorded_at: string | null;
};
type Subscription = {
  plan_name: string;
  period_start: string;
  period_end: string;
  reconciled_units: number;
  reconciled_cost_minor: number;
  budget_minor: number | null;
  over_budget: boolean | null;
};
type Usage = { channel: string; status: string; units: number };
function useDashboardData<T>(path: string, token: string, revision: number) {
  const [value, setValue] = useState<T>();
  const [failure, setFailure] = useState("");
  useEffect(() => {
    if (!token) {
      setValue(undefined);
      setFailure("");
      return;
    }
    let active = true;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const result = await api<T>(path, {
          headers: { Authorization: "Bearer " + token },
          signal: controller.signal,
        });
        if (active) {
          setValue(result);
          setFailure("");
        }
      } catch (err) {
        if (active) setFailure((err as Error).message);
      } finally {
        if (active) timer = setTimeout(load, 15000);
      }
    }
    load();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [path, token, revision]);
  return { value, failure };
}
export default function Fleet() {
  const { lang, t, toggle } = useLanguage();
  const [role, setRole] = useState(""),
    [refreshToken, setRefreshToken] = useState("");
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => setHydrated(true), []);
  const [key, setKey] = useState(""),
    [user, setUser] = useState<User | null>(null);
  const [login, setLogin] = useState(""),
    [password, setPassword] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [tick, refresh] = useState(0);
  const dashboardKey = role === "admin" ? key : "";
  const fleet = useDashboardData<Vehicle[]>(
    "/admin/fleet/live",
    dashboardKey,
    tick,
  );
  const activity = useDashboardData<Usage[]>(
    "/admin/billing/usage",
    dashboardKey,
    tick,
  );
  const plan = useDashboardData<Subscription | null>(
    "/admin/billing/subscription",
    dashboardKey,
    tick,
  );
  const vehicles = fleet.value ?? [],
    usage = activity.value ?? [],
    subscription = plan.value;
  useEffect(() => {
    if (!refreshToken) return;
    let active = true;
    const timer = setTimeout(
      async () => {
        try {
          const r = await api<{ access_token: string; refresh_token: string }>(
            "/auth/refresh",
            {
              method: "POST",
              body: JSON.stringify({ refresh_token: refreshToken }),
            },
          );
          if (active) {
            setKey(r.access_token);
            setRefreshToken(r.refresh_token);
          }
        } catch (e) {
          if (active) {
            setError((e as Error).message);
            setUser(null);
            setRole("");
            setKey("");
            setRefreshToken("");
          }
        }
      },
      25 * 60 * 1000,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [refreshToken]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api<{
        access_token: string;
        refresh_token: string;
        role: string;
        institution: User;
      }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ login, password }),
      });
      if (!["admin", "platform"].includes(r.role)) {
        await api("/auth/logout", {
          method: "POST",
          headers: { Authorization: "Bearer " + r.access_token },
        });
        throw Error(
          t("Administrator account required", "അഡ്മിൻ അക്കൗണ്ട് ആവശ്യമാണ്"),
        );
      }
      setUser(r.institution);
      setRole(r.role);
      setRefreshToken(r.refresh_token);
      setKey(r.access_token);
      setPassword("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function logout() {
    try {
      await api("/auth/logout", {
        method: "POST",
        headers: { Authorization: "Bearer " + key },
      });
      setRefreshToken("");
      setRole("");
      setKey("");
      setUser(null);

      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <>
      <Header admin lang={lang} toggle={toggle} />
      <main className="wrap">
        <section className="hero">
          <div>
            <div className="kicker">
              {user?.name ??
                t(
                  "Codeless Transit / Operations",
                  "കോഡ്‌ലെസ് ട്രാൻസിറ്റ് / പ്രവർത്തനങ്ങൾ",
                )}
            </div>
            <h1>{t("Fleet console", "ഫ്ലീറ്റ് കൺസോൾ")}</h1>
            <p>
              {user
                ? t(
                    "Vehicle activity and messaging usage for your fleet.",
                    "വാഹനങ്ങളുടെ നിലയും സന്ദേശ ഉപയോഗവും.",
                  )
                : t(
                    "Sign in with your school or operator account to view your fleet.",
                    "വാഹനങ്ങൾ കാണാൻ സ്കൂൾ അല്ലെങ്കിൽ ഓപ്പറേറ്റർ അക്കൗണ്ടിൽ പ്രവേശിക്കുക.",
                  )}
            </p>
          </div>
          {user && (
            <div className="metrics">
              <div>
                <strong>{vehicles.length}</strong>
                {t("Vehicles", "വാഹനങ്ങൾ")}
              </div>
              <div>
                <strong>
                  {vehicles.filter((v) => v.status !== "IDLE").length}
                </strong>
                {t("Active trips", "സജീവ യാത്രകൾ")}
              </div>
            </div>
          )}
        </section>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {!key ? (
          <form className="panel login" onSubmit={submit}>
            <h2>{t("Staff sign-in", "ജീവനക്കാരുടെ പ്രവേശനം")}</h2>
            <label className="field">
              {t("Login", "ലോഗിൻ")}
              <input
                required
                autoComplete="username"
                value={login}
                onChange={(e) => setLogin(e.target.value)}
              />
            </label>
            <label className="field">
              {t("Password", "പാസ്‌വേഡ്")}
              <input
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button disabled={!hydrated || busy} className="action">
              {t("Sign in", "പ്രവേശിക്കുക")}
            </button>
          </form>
        ) : role === "platform" ? (
          <>
            <div className="section-title">
              <h2>{t("Platform administration", "പ്ലാറ്റ്ഫോം നിയന്ത്രണം")}</h2>
              <button className="secondary" onClick={logout}>
                {t("Sign out", "പുറത്തുകടക്കുക")}
              </button>
            </div>
            <Platform token={key} lang={lang} />
          </>
        ) : (
          <>
            <div className="section-title">
              <h2>{t("Vehicle status", "വാഹനങ്ങളുടെ നില")}</h2>
              <div className="row">
                <button className="secondary" onClick={() => refresh(tick + 1)}>
                  {t("Refresh", "പുതുക്കുക")}
                </button>
                <button className="secondary" onClick={logout}>
                  {t("Sign out", "പുറത്തുകടക്കുക")}
                </button>
              </div>
            </div>
            <section className="panel">
              {fleet.failure && (
                <p role="alert">
                  {t("Fleet update failed", "വാഹന നില പുതുക്കാനായില്ല")} ·{" "}
                  {fleet.failure}
                </p>
              )}
              {vehicles.length ? (
                vehicles.map((v) => (
                  <div className="table-row" key={v.id}>
                    <div>
                      <b>{v.label}</b>
                      <p className="browse-meta">
                        {v.route ?? t("No active service", "സജീവ സർവീസില്ല")}
                      </p>
                    </div>
                    <State value={v.status} lang={lang} />
                    {v.trip_id && (
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={async () => {
                          if (
                            !window.confirm(
                              t(
                                "Cancel this active trip and end tracking?",
                                "സജീവ യാത്ര റദ്ദാക്കണോ?",
                              ),
                            )
                          )
                            return;
                          setBusy(true);
                          try {
                            await api("/admin/trips/" + v.trip_id + "/cancel", {
                              method: "POST",
                              headers: { Authorization: "Bearer " + key },
                            });
                            refresh((x) => x + 1);
                          } catch (e) {
                            setError((e as Error).message);
                          } finally {
                            setBusy(false);
                          }
                        }}
                      >
                        {t("Cancel trip", "യാത്ര റദ്ദാക്കുക")}
                      </button>
                    )}
                    {v.public_ref && (
                      <a className="textlink" href={"/b/" + v.public_ref}>
                        {t("View bus", "ബസ് കാണുക")} ↗
                      </a>
                    )}
                  </div>
                ))
              ) : (
                <p>
                  {fleet.value
                    ? t("No vehicles assigned.", "വാഹനങ്ങൾ അനുവദിച്ചിട്ടില്ല.")
                    : fleet.failure
                      ? null
                      : t("Loading fleet…", "ലോഡ് ചെയ്യുന്നു…")}
                </p>
              )}
            </section>
            {user && (
              <Network
                key={tick}
                token={key}
                lang={lang}
                school={user.sector === "SCHOOL"}
                onChange={() => refresh((v) => v + 1)}
              />
            )}
            {user?.sector === "SCHOOL" && <School token={key} lang={lang} />}
            <Schedule
              key={"schedule" + tick}
              token={key}
              lang={lang}
              onChange={() => refresh((v) => v + 1)}
            />
            <section className="panel">
              <h2>{t("Message activity", "സന്ദേശ നില")}</h2>
              {plan.failure && (
                <p role="alert">
                  {t("Subscription update failed", "പ്ലാൻ പുതുക്കാനായില്ല")} ·{" "}
                  {plan.failure}
                </p>
              )}
              {activity.failure && (
                <p role="alert">
                  {t(
                    "Message activity update failed",
                    "സന്ദേശ നില പുതുക്കാനായില്ല",
                  )}{" "}
                  · {activity.failure}
                </p>
              )}
              {subscription && (
                <div>
                  <h3>{subscription.plan_name}</h3>
                  <p>
                    {subscription.period_start} – {subscription.period_end}
                  </p>
                  <p>
                    {t("Reconciled messages", "കണക്കാക്കിയ സന്ദേശങ്ങൾ")} ·{" "}
                    {subscription.reconciled_units} · ₹
                    {(subscription.reconciled_cost_minor / 100).toFixed(2)}
                  </p>
                  {subscription.budget_minor !== null && (
                    <p>
                      {t("Messaging budget", "സന്ദേശ ബജറ്റ്")} · ₹
                      {(subscription.budget_minor / 100).toFixed(2)}{" "}
                      {subscription.over_budget &&
                        t(" · Over budget", " · ബജറ്റ് കവിഞ്ഞു")}
                    </p>
                  )}
                </div>
              )}
              {usage.length ? (
                usage.map((u) => (
                  <div key={u.channel + u.status} className="table-row">
                    <b>{u.channel.toUpperCase()}</b>
                    <span>{u.status.replace("_", " ")}</span>
                    <strong>{u.units}</strong>
                  </div>
                ))
              ) : activity.value ? (
                <p className="muted">
                  {t(
                    "No notification jobs recorded.",
                    "സന്ദേശ ജോലികൾ രേഖപ്പെടുത്തിയിട്ടില്ല.",
                  )}
                </p>
              ) : null}
            </section>
          </>
        )}
      </main>
    </>
  );
}
