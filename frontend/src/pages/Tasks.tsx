import { useState } from "react";
import { useAuth } from "../auth";
import { TaskList } from "../components/tasks";
import { useI18n } from "../i18n";

export default function TasksPage() {
  const { users } = useAuth();
  const { t } = useI18n();
  const [status, setStatus] = useState("open");
  const [who, setWho] = useState("mine");

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.tasks")}</h1>
          <div className="sub">{t("tasks.sub")}</div>
        </div>
        <select className="input" style={{ width: "auto" }} value={who} onChange={(e) => setWho(e.target.value)}>
          <option value="mine">{t("tasks.mine")}</option>
          <option value="">{t("tasks.allVisible")}</option>
          {users.map((u) => <option key={u.id} value={String(u.id)}>{u.full_name}</option>)}
        </select>
        <select className="input" style={{ width: "auto" }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">{t("tasks.open")}</option>
          <option value="done">{t("tasks.done")}</option>
          <option value="all">{t("common.all")}</option>
        </select>
      </div>
      <TaskList
        key={`${who}-${status}`}
        title={status === "open" ? t("tasks.openTitle") : t("nav.tasks")}
        mine={who === "mine"}
        responsibleId={who && who !== "mine" ? who : undefined}
        status={status}
      />
    </>
  );
}
