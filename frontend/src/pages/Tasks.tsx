import { useState } from "react";
import { useAuth } from "../auth";
import { TaskList } from "../components/tasks";

export default function TasksPage() {
  const { users } = useAuth();
  const [status, setStatus] = useState("open");
  const [who, setWho] = useState("mine");

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>Vazifalar</h1>
          <div className="sub">Qo'ng'iroqlar, uchrashuvlar, eslatmalar</div>
        </div>
        <select className="input" style={{ width: "auto" }} value={who} onChange={(e) => setWho(e.target.value)}>
          <option value="mine">Mening vazifalarim</option>
          <option value="">Hammasi (huquqim doirasida)</option>
          {users.map((u) => <option key={u.id} value={String(u.id)}>{u.full_name}</option>)}
        </select>
        <select className="input" style={{ width: "auto" }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Ochiq</option>
          <option value="done">Bajarilgan</option>
          <option value="all">Hammasi</option>
        </select>
      </div>
      <TaskList
        key={`${who}-${status}`}
        title={status === "open" ? "Ochiq vazifalar" : "Vazifalar"}
        mine={who === "mine"}
        responsibleId={who && who !== "mine" ? who : undefined}
        status={status}
      />
    </>
  );
}
