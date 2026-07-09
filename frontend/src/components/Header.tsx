import { useTranslation } from "react-i18next";
import { NavLink } from "react-router-dom";

import FreshnessIndicator from "./FreshnessIndicator";

export default function Header() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language.startsWith("es") ? "es" : "en";

  const setLang = (l: "en" | "es") => i18n.changeLanguage(l);

  return (
    <header className="app-header">
      <div className="brand">
        <span className="brand-mark">{t("app.shortName")}</span>
        <span className="brand-name">{t("app.name")}</span>
      </div>

      <nav className="main-nav">
        <NavLink to="/" end className={({ isActive }) => (isActive ? "active" : "")}>
          {t("nav.pricing")}
        </NavLink>
        <NavLink to="/explorer" className={({ isActive }) => (isActive ? "active" : "")}>
          {t("nav.explorer")}
        </NavLink>
        <NavLink to="/analytics" className={({ isActive }) => (isActive ? "active" : "")}>
          {t("nav.analytics")}
        </NavLink>
        <NavLink to="/surfaces" className={({ isActive }) => (isActive ? "active" : "")}>
          {t("nav.surfaces")}
        </NavLink>
      </nav>

      <div className="header-right">
        <FreshnessIndicator />
        <NavLink to="/admin" className={({ isActive }) => "admin-link" + (isActive ? " active" : "")}
                 title={t("nav.admin")}>⚙</NavLink>
        <div className="lang-toggle" role="group" aria-label={t("lang.toggle")}>
          <button
            className={lang === "en" ? "active" : ""}
            onClick={() => setLang("en")}
            aria-pressed={lang === "en"}
          >
            {t("lang.en")}
          </button>
          <button
            className={lang === "es" ? "active" : ""}
            onClick={() => setLang("es")}
            aria-pressed={lang === "es"}
          >
            {t("lang.es")}
          </button>
        </div>
      </div>
    </header>
  );
}
