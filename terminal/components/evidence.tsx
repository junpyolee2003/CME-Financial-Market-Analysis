"use client";
import { ko, num, fields, fieldLabel } from "@/lib/presentation";
export function Badge({ value }: { value: unknown }) {
  return (
    <span className="badge" title={String(value ?? "")}>
      {ko(value)}
    </span>
  );
}
export function Evidence({ value }: { value: any }) {
  if (value === null || value === undefined)
    return <p className="muted">자료 미제공</p>;
  if (Array.isArray(value)) {
    if (!value.length) return <p>가용 기록 없음</p>;
    if (typeof value[0] !== "object") return <p>{value.map(ko).join(" · ")}</p>;
    const keys = Array.from(
      new Set(value.flatMap((x) => Object.keys(x))),
    ).filter(
      (k) => !value.some((x) => typeof x[k] === "object" && x[k] !== null),
    );
    return (
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {keys.map((k) => (
                <th title={k} key={k}>
                  {fieldLabel(k)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {value.map((r, i) => (
              <tr key={i}>
                {keys.map((k) => (
                  <td key={k} title={String(r[k] ?? "")}>
                    {num(r[k])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  if (typeof value === "object")
    return (
      <div className="evidence-grid">
        {Object.entries(value).map(([k, v]) => (
          <div key={k}>
            <strong title={k}>{fieldLabel(k)}</strong>
            {typeof v === "object" && v !== null ? (
              <Evidence value={v} />
            ) : (
              <p title={String(v ?? "")}>{num(v)}</p>
            )}
          </div>
        ))}
      </div>
    );
  return <p>{num(value)}</p>;
}
